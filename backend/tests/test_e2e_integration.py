"""End-to-end backend integration tests: real RS256 JWT verification, OCR -> Analytics -> WhatIf -> AI flow."""

import io
import time
from types import SimpleNamespace

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from app.core import auth as auth_module
from app.core.config import Settings, get_settings
from app.main import app


def _generate_rsa_pair():
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub = priv.public_key()
    return priv, pub


def _make_synthetic_png() -> bytes:
    img = Image.new("RGB", (900, 260), color="white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=24)
    draw.text((20, 30), "Fasting Blood Glucose: 98 mg/dL Ref: 70-99", fill="black", font=font)
    draw.text((20, 110), "Blood Pressure: 122/78 mmHg", fill="black", font=font)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_real_rs256_jwt_verification_and_rejection(monkeypatch):
    app.dependency_overrides.clear()
    priv, pub = _generate_rsa_pair()
    other_priv, _ = _generate_rsa_pair()

    class StubJWKClient:
        def get_signing_key_from_jwt(self, _token):
            return SimpleNamespace(key=pub)

    monkeypatch.setattr(auth_module, "_jwks_client", lambda _url: StubJWKClient())

    test_settings = Settings(
        cognito_region="ap-south-1",
        cognito_user_pool_id="ap-south-1_E2ETestPool",
        cognito_app_client_id="e2e-app-client-01",
    )
    app.dependency_overrides[get_settings] = lambda: test_settings
    issuer = test_settings.resolved_cognito_issuer
    now = int(time.time())

    valid_token = jwt.encode(
        {
            "sub": "11111111-1111-4111-8111-111111111111",
            "token_use": "access",
            "client_id": "e2e-app-client-01",
            "scope": "openid email profile",
            "iss": issuer,
            "iat": now,
            "exp": now + 300,
        },
        priv,
        algorithm="RS256",
    )
    id_token_rejected = jwt.encode(
        {
            "sub": "11111111-1111-4111-8111-111111111111",
            "email": "synthetic@example.test",
            "token_use": "id",
            "aud": "e2e-app-client-01",
            "iss": issuer,
            "iat": now,
            "exp": now + 300,
        },
        priv,
        algorithm="RS256",
    )
    expired_token = jwt.encode(
        {
            "sub": "11111111-1111-4111-8111-111111111111",
            "token_use": "access",
            "client_id": "e2e-app-client-01",
            "scope": "openid",
            "iss": issuer,
            "iat": now - 600,
            "exp": now - 10,
        },
        priv,
        algorithm="RS256",
    )
    wrong_client_token = jwt.encode(
        {
            "sub": "11111111-1111-4111-8111-111111111111",
            "token_use": "access",
            "client_id": "wrong-client",
            "scope": "openid",
            "iss": issuer,
            "iat": now,
            "exp": now + 300,
        },
        priv,
        algorithm="RS256",
    )
    bad_sig_token = jwt.encode(
        {
            "sub": "11111111-1111-4111-8111-111111111111",
            "token_use": "access",
            "client_id": "e2e-app-client-01",
            "scope": "openid",
            "iss": issuer,
            "iat": now,
            "exp": now + 300,
        },
        other_priv,
        algorithm="RS256",
    )

    try:
        with TestClient(app) as client:
            # 1. Valid Cognito access token succeeds
            ok = client.post(
                "/api/v1/analytics/baselines",
                headers={"Authorization": f"Bearer {valid_token}"},
                json={"height_cm": 175, "weight_kg": 70, "measurements": []},
            )
            assert ok.status_code == 200
            assert ok.json()["bmi_context"]["bmi"] == 22.86

            # 2. Cognito ID token rejected at API boundary
            id_res = client.post(
                "/api/v1/analytics/baselines",
                headers={"Authorization": f"Bearer {id_token_rejected}"},
                json={"measurements": []},
            )
            assert id_res.status_code == 401

            # 3. Expired JWT rejected
            exp_res = client.post(
                "/api/v1/analytics/baselines",
                headers={"Authorization": f"Bearer {expired_token}"},
                json={"measurements": []},
            )
            assert exp_res.status_code == 401
            assert "expired" in exp_res.json()["message"].lower()

            # 4. Wrong client_id rejected
            aud_res = client.post(
                "/api/v1/analytics/baselines",
                headers={"Authorization": f"Bearer {wrong_client_token}"},
                json={"measurements": []},
            )
            assert aud_res.status_code == 401

            # 4. Tampered signature rejected
            sig_res = client.post(
                "/api/v1/analytics/baselines",
                headers={"Authorization": f"Bearer {bad_sig_token}"},
                json={"measurements": []},
            )
            assert sig_res.status_code == 401
    finally:
        app.dependency_overrides.clear()


def test_full_e2e_ocr_to_correction_to_analytics_to_what_if_to_ai(auth_client):
    # Step 1: OCR extraction
    ocr_res = auth_client.post(
        "/api/v1/records/extract-ocr",
        files={"file": ("e2e_synthetic.png", _make_synthetic_png(), "image/png")},
    )
    assert ocr_res.status_code == 200
    extracted = ocr_res.json()["extracted_values"]
    assert len(extracted) >= 1
    assert all(x["verification_status"] == "unverified_ocr" for x in extracted)

    # Step 2: Simulate user confirming/correcting extracted glucose + prior readings
    confirmed_points = [
        {"metric_type": "fasting_glucose_mg_dl", "value": 90, "unit": "mg/dL", "recorded_at": "2027-01-01T08:00:00Z", "source": "Lab 1", "verification_status": "user_verified"},
        {"metric_type": "fasting_glucose_mg_dl", "value": 94, "unit": "mg/dL", "recorded_at": "2027-01-10T08:00:00Z", "source": "Lab 2", "verification_status": "user_verified"},
        {"metric_type": "fasting_glucose_mg_dl", "value": 98, "unit": "mg/dL", "recorded_at": "2027-01-20T08:00:00Z", "source": "e2e_synthetic.png (p.1)", "verification_status": "user_verified"},
    ]
    analytics_res = auth_client.post(
        "/api/v1/analytics/baselines",
        json={"height_cm": 172, "weight_kg": 68, "measurements": confirmed_points},
    )
    assert analytics_res.status_code == 200
    assert analytics_res.json()["summaries"][0]["trend_direction"] == "increasing"

    # Step 3: Run What If? with historical context
    sim_res = auth_client.post(
        "/api/v1/simulator/what-if",
        json={
            "scenario_type": "sugar_intake",
            "mode": "evidence_based",
            "duration_days": 30,
            "daily_added_sugar_g": 45,
            "historical_points": confirmed_points,
        },
    )
    assert sim_res.status_code == 200
    assert "3 historical measurement point(s)" in sim_res.json()["historical_context"]

    # Step 4: Grounded AI explain
    ai_res = auth_client.post(
        "/api/v1/ai/explain",
        json={
            "question": "Explain my fasting glucose trend.",
            "topic": "historical_trend",
            "context_metrics": confirmed_points,
        },
    )
    assert ai_res.status_code == 200
    assert len(ai_res.json()["user_provided_facts"]) == 3
    assert len(ai_res.json()["extracted_unverified_values"]) == 0


def test_anatomy_catalog_endpoint_returns_eight_systems(auth_client):
    res = auth_client.get("/api/v1/anatomy/catalog")
    assert res.status_code == 200
    assets = res.json()["assets"]
    assert len(assets) == 8
    repro = next(a for a in assets if a["body_system"] == "reproductive")
    assert len(repro["organs"]) == 1
    assert repro["organs"][0]["name"] == "Prostate"
