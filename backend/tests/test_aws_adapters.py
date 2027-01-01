"""Unit & integration tests for AWS adapters (Cognito JWT, S3 encrypted backups, Lambda audit, RDS status).

All tests run cleanly offline using ephemeral RSA test keys and fake S3 clients without touching AWS.
"""

import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.core import auth as auth_module
from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import Settings, get_settings
from app.core.database import check_database_health
from app.core.errors import LifeFormError
from app.main import app
from app.services import aws_storage

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from lambdas.backup_audit_handler import lambda_handler  # noqa: E402


def _rsa_pair():
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return priv, priv.public_key()


def test_cognito_and_dual_auth_verification(monkeypatch):
    priv, pub = _rsa_pair()
    other_priv, _ = _rsa_pair()

    class StubJWK:
        def get_signing_key_from_jwt(self, _token):
            return SimpleNamespace(key=pub)

    monkeypatch.setattr(auth_module, "_jwks_client", lambda _url: StubJWK())

    settings = Settings(
        auth_provider="dual",
        cognito_region="ap-south-1",
        cognito_user_pool_id="ap-south-1_TestPool123",
        cognito_app_client_id="client-abc-999",
    )
    cognito_issuer = settings.resolved_cognito_issuer
    now = int(time.time())

    valid_id = jwt.encode(
        {
            "sub": "cog-user-001",
            "email": "user@example.test",
            "token_use": "id",
            "aud": "client-abc-999",
            "iss": cognito_issuer,
            "iat": now,
            "exp": now + 300,
        },
        priv,
        algorithm="RS256",
    )
    valid_access = jwt.encode(
        {
            "sub": "cog-user-001",
            "token_use": "access",
            "client_id": "client-abc-999",
            "iss": cognito_issuer,
            "iat": now,
            "exp": now + 300,
        },
        priv,
        algorithm="RS256",
    )
    wrong_client = jwt.encode(
        {
            "sub": "cog-user-001",
            "token_use": "access",
            "client_id": "wrong-client",
            "iss": cognito_issuer,
            "iat": now,
            "exp": now + 300,
        },
        priv,
        algorithm="RS256",
    )
    tampered = jwt.encode(
        {
            "sub": "cog-user-001",
            "token_use": "id",
            "aud": "client-abc-999",
            "iss": cognito_issuer,
            "iat": now,
            "exp": now + 300,
        },
        other_priv,
        algorithm="RS256",
    )

    user_id = auth_module.verify_access_jwt(valid_id, settings)
    assert user_id.provider == "cognito"
    assert user_id.user_id == "cog-user-001"

    user_access = auth_module.verify_access_jwt(valid_access, settings)
    assert user_access.provider == "cognito"

    with pytest.raises(LifeFormError) as exc1:
        auth_module.verify_access_jwt(wrong_client, settings)
    assert exc1.value.status_code == 401

    with pytest.raises(LifeFormError) as exc2:
        auth_module.verify_access_jwt(tampered, settings)
    assert exc2.value.status_code == 401


def test_s3_backup_adapter_blocks_plaintext_and_scopes_user_keys():
    class FakeS3Client:
        def __init__(self):
            self.calls = []

        def generate_presigned_url(self, ClientMethod, Params, ExpiresIn):
            self.calls.append((ClientMethod, Params, ExpiresIn))
            return f"https://example-presigned.s3.ap-south-1.amazonaws.com/{Params['Key']}?sig=ok"

    fake_s3 = FakeS3Client()
    settings = Settings(
        storage_provider="s3_encrypted_backup",
        s3_backup_bucket="lifeform-encrypted-backups-test",
        aws_region="ap-south-1",
    )

    # Reject non-encrypted / plaintext format
    with pytest.raises(LifeFormError) as err:
        aws_storage.create_encrypted_backup_upload_url(
            settings=settings,
            user_id="user-123",
            backup_id="backup-20270101",
            envelope_format="RAW_PLAINTEXT_JSON",
            cipher_algorithm="AES-256-GCM",
            kdf_algorithm="PBKDF2-SHA256-210000",
            s3_client=fake_s3,
        )
    assert err.value.status_code == 400
    assert err.value.error_code == "ENCRYPTION_REQUIRED"

    # Reject path traversal in user_id or backup_id
    with pytest.raises(LifeFormError):
        aws_storage.build_user_backup_key("../other-user", "backup-20270101")

    with pytest.raises(LifeFormError):
        aws_storage.build_user_backup_key("user-123", "bad/id")

    # Valid encrypted envelope succeeds with SSE-S3 AES256 and user-scoped key
    res = aws_storage.create_encrypted_backup_upload_url(
        settings=settings,
        user_id="user-123",
        backup_id="backup_2027_01_01",
        envelope_format="LIFEFORM_ENCRYPTED_BACKUP_V1",
        cipher_algorithm="AES-256-GCM",
        kdf_algorithm="PBKDF2-SHA256-210000",
        s3_client=fake_s3,
    )
    assert res.object_key == "backups/user-123/backup_2027_01_01.lifeform-enc.json"
    assert res.required_headers["x-amz-server-side-encryption"] == "AES256"
    assert len(fake_s3.calls) == 1


def test_cloud_status_and_presign_endpoint_protection(monkeypatch):
    app.dependency_overrides.clear()

    # Unauthenticated presign must fail with 401
    with TestClient(app) as client:
        unauth = client.post(
            "/api/v1/cloud/backup/presign-upload",
            json={
                "backup_id": "backup_12345678",
                "envelope_format": "LIFEFORM_ENCRYPTED_BACKUP_V1",
                "cipher_algorithm": "AES-256-GCM",
                "kdf_algorithm": "PBKDF2-SHA256-210000",
            },
        )
        assert unauth.status_code == 401

        status_res = client.get("/api/v1/cloud/status")
        assert status_res.status_code == 200
        body = status_res.json()
        assert body["auth_provider"] == "supabase"
        assert body["database"]["configured"] is False
        assert body["anatomy_delivery"]["delivery_mode"] == "local_bundled"

    # Authenticated presign with mocked S3 adapter & settings
    class FakeS3:
        def generate_presigned_url(self, ClientMethod, Params, ExpiresIn):
            return f"https://mock-s3.local/{Params['Key']}"

    monkeypatch.setattr(aws_storage, "_get_s3_client", lambda _region: FakeS3())
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        user_id="user-uuid-555", email="test@example.test", role="authenticated"
    )
    app.dependency_overrides[get_settings] = lambda: Settings(
        storage_provider="s3_encrypted_backup",
        s3_backup_bucket="lifeform-test-bucket",
        cloudfront_anatomy_domain="d111111abcdef8.cloudfront.net",
    )

    try:
        with TestClient(app) as client:
            ok = client.post(
                "/api/v1/cloud/backup/presign-upload",
                json={
                    "backup_id": "backup_12345678",
                    "envelope_format": "LIFEFORM_ENCRYPTED_BACKUP_V1",
                    "cipher_algorithm": "AES-256-GCM",
                    "kdf_algorithm": "PBKDF2-SHA256-210000",
                },
            )
            assert ok.status_code == 200
            assert ok.json()["object_key"] == "backups/user-uuid-555/backup_12345678.lifeform-enc.json"

            cf_status = client.get("/api/v1/cloud/status").json()
            assert cf_status["anatomy_delivery"]["delivery_mode"] == "cloudfront_oac"
            assert cf_status["anatomy_delivery"]["base_url"] == "https://d111111abcdef8.cloudfront.net"
    finally:
        app.dependency_overrides.clear()


def test_database_health_unconfigured_is_graceful():
    status = check_database_health(Settings(database_url=""))
    assert status.configured is False
    assert status.reachable is False


def test_lambda_backup_audit_handler_hashes_identifiers_without_plaintext():
    hc = lambda_handler({"action": "health_check"})
    assert hc["statusCode"] == 200
    assert json.loads(hc["body"])["status"] == "ok"

    s3_event = {
        "Records": [
            {
                "eventSource": "aws:s3",
                "eventName": "ObjectCreated:Put",
                "eventTime": "2027-01-01T10:00:00Z",
                "s3": {
                    "bucket": {"name": "lifeform-encrypted-backups-test"},
                    "object": {
                        "key": "backups/user-secret-id-999/snap_01.lifeform-enc.json",
                        "size": 4096,
                        "eTag": "abc123",
                    },
                },
            },
            {
                "eventSource": "aws:s3",
                "eventName": "ObjectCreated:Put",
                "s3": {
                    "bucket": {"name": "lifeform-encrypted-backups-test"},
                    "object": {
                        "key": "rogue-plaintext.pdf",
                        "size": 100,
                        "eTag": "def456",
                    },
                },
            },
        ]
    }
    res = lambda_handler(s3_event)
    assert res["statusCode"] == 200
    assert res["processed_count"] == 2
    assert res["unexpected_prefix_count"] == 1
    assert "user-secret-id-999" not in json.dumps(res)
    assert res["audit_entries"][0]["valid_encrypted_prefix"] is True
    assert res["audit_entries"][1]["valid_encrypted_prefix"] is False
