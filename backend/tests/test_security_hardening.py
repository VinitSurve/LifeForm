"""Security regression tests: JWT/auth, upload hardening, headers, CORS, and AWS IAM least privilege."""

from __future__ import annotations

import json
from pathlib import Path
import time
from types import SimpleNamespace

from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
import jwt
import pytest

from app.core import auth as auth_module
from app.core.config import Settings
from app.core.errors import LifeFormError
from app.main import create_app


def test_security_headers_and_sensitive_route_no_store(anon_client):
    res_health = anon_client.get("/api/v1/health")
    assert res_health.status_code == 200
    assert res_health.headers["x-content-type-options"] == "nosniff"
    assert res_health.headers["x-frame-options"] == "DENY"
    assert res_health.headers["referrer-policy"] == "no-referrer"
    assert "cache-control" not in res_health.headers

    res_acct = anon_client.get("/api/v1/account/profile")
    assert res_acct.status_code == 401
    assert "no-store" in res_acct.headers["cache-control"]
    assert res_acct.headers["pragma"] == "no-cache"


def test_cors_allows_configured_origin_and_blocks_untrusted():
    app = create_app()
    client = TestClient(app)
    ok_preflight = client.options(
        "/api/v1/account/profile",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert ok_preflight.headers.get("access-control-allow-origin") == "http://localhost:5173"

    blocked_preflight = client.options(
        "/api/v1/account/profile",
        headers={
            "Origin": "https://evil-attacker.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert "access-control-allow-origin" not in blocked_preflight.headers


def test_jwt_expired_signature_rejected(monkeypatch):
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(
        auth_module,
        "_jwks_client",
        lambda _url: SimpleNamespace(get_signing_key_from_jwt=lambda _t: SimpleNamespace(key=priv.public_key())),
    )
    settings = Settings(
        cognito_region="ap-south-1",
        cognito_user_pool_id="ap-south-1_TestPool1",
        cognito_app_client_id="client-1",
    )
    past = int(time.time()) - 3600
    expired_tok = jwt.encode(
        {
            "sub": "11111111-1111-1111-1111-111111111111",
            "token_use": "access",
            "client_id": "client-1",
            "scope": "openid",
            "iss": settings.resolved_cognito_issuer,
            "iat": past - 300,
            "exp": past,
        },
        priv,
        algorithm="RS256",
    )
    with pytest.raises(LifeFormError) as exc:
        auth_module.verify_cognito_jwt(expired_tok, settings)
    assert exc.value.status_code == 401
    assert "expired" in exc.value.message.lower()


def test_ocr_upload_sanitizes_path_traversal_and_enforces_size_cap(auth_client, monkeypatch):
    res = auth_client.post(
        "/api/v1/records/extract-ocr",
        files={"file": ("../../etc/passwd.png", b"not-an-image", "image/png")},
    )
    assert res.status_code == 400

    # Simulate oversized upload (> MAX_UPLOAD_BYTES) without allocating 16 MB
    from app.api.v1 import ocr as ocr_api

    monkeypatch.setattr(ocr_api, "MAX_UPLOAD_BYTES", 32)
    big_res = auth_client.post(
        "/api/v1/records/extract-ocr",
        files={"file": ("lab.png", b"x" * 64, "image/png")},
    )
    assert big_res.status_code == 400
    assert "maximum" in big_res.json()["message"].lower()


def test_aws_iam_policy_templates_enforce_least_privilege():
    repo_root = Path(__file__).resolve().parents[2]
    iam_dir = repo_root / "infra" / "aws" / "iam"
    policy_files = sorted(iam_dir.glob("*.json"))
    assert len(policy_files) >= 5

    for pfile in policy_files:
        doc = json.loads(pfile.read_text(encoding="utf-8"))
        for stmt in doc.get("Statement", []):
            actions = stmt.get("Action", [])
            if isinstance(actions, str):
                actions = [actions]
            assert "*" not in actions, f"Wildcard Action forbidden in {pfile.name}"
            if stmt.get("Effect") == "Allow":
                resources = stmt.get("Resource", [])
                if isinstance(resources, str):
                    resources = [resources]
                assert "*" not in resources, f"Wildcard Resource in Allow forbidden in {pfile.name}"

    trust = json.loads((iam_dir / "github-oidc-trust-policy.json").read_text(encoding="utf-8"))
    cond = trust["Statement"][0]["Condition"]
    assert cond["StringEquals"]["token.actions.githubusercontent.com:aud"] == "sts.amazonaws.com"
    assert "VinitSurve/LifeForm" in str(cond["StringLike"]["token.actions.githubusercontent.com:sub"])


def test_sliding_window_rate_limiter_enforces_429_and_retry_after():
    from app.core.rate_limit import rate_limiter

    rate_limiter.reset()
    try:
        app = create_app()
        settings = Settings(rate_limit_enabled=True, rate_limit_default_rpm=2, rate_limit_sensitive_rpm=2)
        from app.core.config import get_settings

        app.dependency_overrides[get_settings] = lambda: settings
        # Re-create with overridden rate settings cleanly on SlidingWindowRateLimiter
        allowed1, _ = rate_limiter.check_and_record("sensitive:test_caller", limit=2, now=100.0)
        allowed2, _ = rate_limiter.check_and_record("sensitive:test_caller", limit=2, now=101.0)
        blocked, retry_after = rate_limiter.check_and_record("sensitive:test_caller", limit=2, now=102.0)
        assert allowed1 is True
        assert allowed2 is True
        assert blocked is False
        assert retry_after >= 50

        # Window expiration restores quota
        after_window, _ = rate_limiter.check_and_record("sensitive:test_caller", limit=2, now=165.0)
        assert after_window is True
    finally:
        rate_limiter.reset()


def test_rate_limit_ignores_spoofed_xff_and_forged_auth_rotation(monkeypatch, caplog):
    from app import main as main_mod
    from app.core.rate_limit import rate_limiter

    rate_limiter.reset()
    test_settings = Settings(
        require_auth=True,
        rate_limit_enabled=True,
        rate_limit_default_rpm=2,
        rate_limit_sensitive_rpm=2,
    )
    monkeypatch.setattr(main_mod, "get_settings", lambda: test_settings)

    caplog.set_level("INFO", logger="lifeform.http")
    client = TestClient(create_app())
    try:
        # Rotate forged Bearer tokens & spoofed X-Forwarded-For on every request from same socket IP
        r1 = client.get(
            "/api/v1/account/profile",
            headers={"Authorization": "Bearer fake-token-1", "X-Forwarded-For": "1.1.1.1"},
        )
        r2 = client.get(
            "/api/v1/account/profile",
            headers={"Authorization": "Bearer fake-token-2", "X-Forwarded-For": "2.2.2.2"},
        )
        r3 = client.get(
            "/api/v1/account/profile",
            headers={"Authorization": "Bearer fake-token-3", "X-Forwarded-For": "3.3.3.3"},
        )
        assert r1.status_code == 401
        assert r2.status_code == 401
        assert r3.status_code == 429
        assert r3.json()["error_code"] == "RATE_LIMITED"
        assert int(r3.headers["retry-after"]) >= 1

        # Structured log must use route template cleanly and never echo Authorization tokens
        joined_logs = "\n".join(caplog.messages)
        assert "fake-token-" not in joined_logs
        assert "/account/profile" in joined_logs
    finally:
        rate_limiter.reset()


def test_rate_limiter_preserves_active_quota_under_key_saturation():
    from app.core.rate_limit import SlidingWindowRateLimiter

    limiter = SlidingWindowRateLimiter(window_seconds=60, max_Tracked_keys=64)
    for idx in range(3):
        allowed, _ = limiter.check_and_record("sensitive:caller-a", limit=3, now=100.0 + idx * 0.1)
        assert allowed is True
    blocked, _ = limiter.check_and_record("sensitive:caller-a", limit=3, now=100.5)
    assert blocked is False

    # Flood up to max_tracked_keys distinct keys within the active window
    for n in range(100):
        limiter.check_and_record(f"sensitive:flood-{n}", limit=3, now=101.0)

    # Original caller's unexpired quota must still be enforced (not evicted)
    still_blocked, _ = limiter.check_and_record("sensitive:caller-a", limit=3, now=102.0)
    assert still_blocked is False
    # Quota restores once the window actually expires
    after_window, _ = limiter.check_and_record("sensitive:caller-a", limit=3, now=165.0)
    assert after_window is True


def test_cors_headers_present_on_rate_limited_429_response(monkeypatch):
    from app import main as main_mod
    from app.core.rate_limit import rate_limiter

    rate_limiter.reset()
    test_settings = Settings(
        require_auth=True,
        rate_limit_enabled=True,
        rate_limit_default_rpm=1,
        rate_limit_sensitive_rpm=1,
    )
    monkeypatch.setattr(main_mod, "get_settings", lambda: test_settings)
    client = TestClient(create_app())
    origin = "http://localhost:5173"
    try:
        r1 = client.get("/api/v1/account/profile", headers={"Origin": origin})
        assert r1.status_code == 401
        assert r1.headers.get("access-control-allow-origin") == origin

        r2 = client.get("/api/v1/account/profile", headers={"Origin": origin})
        assert r2.status_code == 429
        assert r2.headers.get("access-control-allow-origin") == origin
    finally:
        rate_limiter.reset()


def test_ocr_rejects_over_25_megapixel_image():
    import io
    from PIL import Image
    from app.services import ocr

    # 5100 x 5100 = 26,010,000 pixels (> 25 MP), tiny PNG bytes on wire
    buf = io.BytesIO()
    Image.new("L", (5100, 5100), color=255).save(buf, format="PNG")
    with pytest.raises(LifeFormError) as exc:
        ocr.extract_medical_document("oversized_scan.png", buf.getvalue())
    assert exc.value.status_code == 400
    assert exc.value.error_code == "VALIDATION_ERROR"


def test_rate_limiter_thread_safety_under_concurrent_requests():
    from concurrent.futures import ThreadPoolExecutor
    from app.core.rate_limit import SlidingWindowRateLimiter

    limiter = SlidingWindowRateLimiter(window_seconds=60, max_Tracked_keys=64)

    def _hit(_idx: int) -> bool:
        allowed, _ = limiter.check_and_record("sensitive:concurrent-ip", limit=5, now=200.0)
        return allowed

    with ThreadPoolExecutor(max_workers=16) as pool:
        outcomes = list(pool.map(_hit, range(16)))
    assert outcomes.count(True) == 5
    assert outcomes.count(False) == 11
