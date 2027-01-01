"""Unit & integration tests for AWS adapters (Cognito JWT, S3 encrypted backups list/delete/presign, Lambda audit, RDS CRUD/pool)."""

import base64
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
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

SAMPLE_CIPHERTEXT = b'{"format":"LIFEFORM_ENCRYPTED_BACKUP_V1","cipher":"AES-256-GCM"}'
SAMPLE_SHA256_B64 = base64.b64encode(hashlib.sha256(SAMPLE_CIPHERTEXT).digest()).decode("ascii")
SAMPLE_LEN = len(SAMPLE_CIPHERTEXT)


def _rsa_pair():
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return priv, priv.public_key()


def test_cognito_access_token_verification_and_rejections(monkeypatch):
    priv, pub = _rsa_pair()
    other_priv, _ = _rsa_pair()

    class StubJWK:
        def get_signing_key_from_jwt(self, _token):
            return SimpleNamespace(key=pub)

    monkeypatch.setattr(auth_module, "_jwks_client", lambda _url: StubJWK())

    settings = Settings(
        cognito_region="ap-south-1",
        cognito_user_pool_id="ap-south-1_TestPool123",
        cognito_app_client_id="client-abc-999",
        cognito_required_scopes="openid profile",
    )
    cognito_issuer = settings.resolved_cognito_issuer
    now = int(time.time())

    valid_access = jwt.encode(
        {
            "sub": "11111111-1111-4111-8111-111111111111",
            "token_use": "access",
            "client_id": "client-abc-999",
            "scope": "openid email profile",
            "iss": cognito_issuer,
            "iat": now,
            "exp": now + 300,
        },
        priv,
        algorithm="RS256",
    )
    id_token = jwt.encode(
        {
            "sub": "11111111-1111-4111-8111-111111111111",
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
    missing_scope = jwt.encode(
        {
            "sub": "11111111-1111-4111-8111-111111111111",
            "token_use": "access",
            "client_id": "client-abc-999",
            "scope": "openid",
            "iss": cognito_issuer,
            "iat": now,
            "exp": now + 300,
        },
        priv,
        algorithm="RS256",
    )
    wrong_client = jwt.encode(
        {
            "sub": "11111111-1111-4111-8111-111111111111",
            "token_use": "access",
            "client_id": "wrong-client",
            "scope": "openid profile",
            "iss": cognito_issuer,
            "iat": now,
            "exp": now + 300,
        },
        priv,
        algorithm="RS256",
    )
    wrong_issuer = jwt.encode(
        {
            "sub": "11111111-1111-4111-8111-111111111111",
            "token_use": "access",
            "client_id": "client-abc-999",
            "scope": "openid profile",
            "iss": "https://cognito-idp.us-east-1.amazonaws.com/wrong_pool",
            "iat": now,
            "exp": now + 300,
        },
        priv,
        algorithm="RS256",
    )
    tampered = jwt.encode(
        {
            "sub": "11111111-1111-4111-8111-111111111111",
            "token_use": "access",
            "client_id": "client-abc-999",
            "scope": "openid profile",
            "iss": cognito_issuer,
            "iat": now,
            "exp": now + 300,
        },
        other_priv,
        algorithm="RS256",
    )

    user_access = auth_module.verify_cognito_jwt(valid_access, settings)
    assert user_access.provider == "cognito"
    assert user_access.email is None
    assert "profile" in user_access.scopes

    # Negative: ID tokens, wrong client, wrong issuer, and tampered keys rejected 401
    for bad_token in (id_token, wrong_client, wrong_issuer, tampered):
        with pytest.raises(LifeFormError) as exc:
            auth_module.verify_cognito_jwt(bad_token, settings)
        assert exc.value.status_code == 401

    # Negative: access token missing required scope rejected 403
    with pytest.raises(LifeFormError) as scope_exc:
        auth_module.verify_cognito_jwt(missing_scope, settings)
    assert scope_exc.value.status_code == 403


def test_s3_backup_presign_list_delete_and_isolation():
    class FakeS3Client:
        def __init__(self):
            self.calls = []
            self.objects = {
                "backups/user-123/snap_20270101.lifeform-enc.json": 4096,
            }

        def generate_presigned_url(self, ClientMethod, Params, ExpiresIn):
            self.calls.append((ClientMethod, Params, ExpiresIn))
            return f"https://example-presigned.s3.ap-south-1.amazonaws.com/{Params['Key']}?sig=ok"

        def list_objects_v2(self, Bucket, Prefix, MaxKeys):
            self.calls.append(("list_objects_v2", {"Bucket": Bucket, "Prefix": Prefix}, MaxKeys))
            return {
                "Contents": [
                    {
                        "Key": k,
                        "Size": sz,
                        "LastModified": datetime(2027, 1, 1, tzinfo=timezone.utc),
                        "ETag": '"etag123"',
                    }
                    for k, sz in self.objects.items()
                    if k.startswith(Prefix)
                ]
            }

        def delete_object(self, Bucket, Key):
            self.calls.append(("delete_object", {"Bucket": Bucket, "Key": Key}, 0))
            self.objects.pop(Key, None)

    fake_s3 = FakeS3Client()
    settings = Settings(
        storage_provider="s3_encrypted_backup",
        s3_backup_bucket="lifeform-encrypted-backups-test",
        aws_region="ap-south-1",
    )

    with pytest.raises(LifeFormError) as err:
        aws_storage.create_encrypted_backup_upload_url(
            settings=settings,
            user_id="user-123",
            backup_id="backup-20270101",
            envelope_format="RAW_PLAINTEXT_JSON",
            cipher_algorithm="AES-256-GCM",
            kdf_algorithm="PBKDF2-SHA256-210000",
            content_length_bytes=SAMPLE_LEN,
            content_sha256_b64=SAMPLE_SHA256_B64,
            s3_client=fake_s3,
        )
    assert err.value.status_code == 400
    assert err.value.error_code == "ENCRYPTION_REQUIRED"

    for bad_size in (0, aws_storage.MAX_ENCRYPTED_BACKUP_BYTES + 1):
        with pytest.raises(LifeFormError):
            aws_storage.create_encrypted_backup_upload_url(
                settings=settings,
                user_id="user-123",
                backup_id="backup-20270101",
                envelope_format="LIFEFORM_ENCRYPTED_BACKUP_V1",
                cipher_algorithm="AES-256-GCM",
                kdf_algorithm="PBKDF2-SHA256-210000",
                content_length_bytes=bad_size,
                content_sha256_b64=SAMPLE_SHA256_B64,
                s3_client=fake_s3,
            )

    res = aws_storage.create_encrypted_backup_upload_url(
        settings=settings,
        user_id="user-123",
        backup_id="backup_2027_01_01",
        envelope_format="LIFEFORM_ENCRYPTED_BACKUP_V1",
        cipher_algorithm="AES-256-GCM",
        kdf_algorithm="PBKDF2-SHA256-210000",
        content_length_bytes=SAMPLE_LEN,
        content_sha256_b64=SAMPLE_SHA256_B64,
        s3_client=fake_s3,
    )
    assert res.object_key == "backups/user-123/backup_2027_01_01.lifeform-enc.json"
    assert res.required_headers["x-amz-checksum-sha256"] == SAMPLE_SHA256_B64

    items = aws_storage.list_user_encrypted_backups(settings=settings, user_id="user-123", s3_client=fake_s3)
    assert len(items) == 1
    assert items[0]["backup_id"] == "snap_20270101"

    other_items = aws_storage.list_user_encrypted_backups(settings=settings, user_id="other-user", s3_client=fake_s3)
    assert other_items == []

    deleted = aws_storage.delete_user_encrypted_backup(
        settings=settings, user_id="user-123", backup_id="snap_20270101", s3_client=fake_s3
    )
    assert deleted["deleted"] is True
    assert aws_storage.list_user_encrypted_backups(settings=settings, user_id="user-123", s3_client=fake_s3) == []


def test_cloud_status_diagnostics_and_backup_endpoints(monkeypatch):
    app.dependency_overrides.clear()

    def _fail_if_called(*_args, **_kwargs):
        raise AssertionError("Unauthenticated /cloud/status must not probe DB.")

    monkeypatch.setattr("app.api.v1.cloud.check_database_health", _fail_if_called)

    with TestClient(app) as client:
        status_res = client.get("/api/v1/cloud/status")
        assert status_res.status_code == 200
        body = status_res.json()
        assert body["auth_provider"] == "cognito"
        assert "database" not in body
        assert body["database_configured"] is False
        assert client.get("/api/v1/cloud/diagnostics").status_code == 401
        assert client.get("/api/v1/cloud/backups").status_code == 401

    class FakeS3:
        def generate_presigned_url(self, ClientMethod, Params, ExpiresIn):
            return f"https://mock-s3.local/{Params['Key']}"

        def list_objects_v2(self, Bucket, Prefix, MaxKeys):
            return {"Contents": [{"Key": f"{Prefix}vault_001.lifeform-enc.json", "Size": 1024, "ETag": '"abc"'}]}

        def delete_object(self, Bucket, Key):
            return {}

    monkeypatch.setattr(aws_storage, "_get_s3_client", lambda _region: FakeS3())
    monkeypatch.setattr(
        "app.api.v1.cloud.check_database_health",
        lambda _s: SimpleNamespace(configured=True, reachable=True, dialect="postgresql", detail="OK"),
    )
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        user_id="11111111-1111-4111-8111-111111111111", email="test@example.test", role="authenticated"
    )
    app.dependency_overrides[get_settings] = lambda: Settings(
        storage_provider="s3_encrypted_backup",
        s3_backup_bucket="lifeform-test-bucket",
        cloudfront_anatomy_domain="d111111abcdef8.cloudfront.net",
    )

    try:
        with TestClient(app) as client:
            diag = client.get("/api/v1/cloud/diagnostics")
            assert diag.status_code == 200
            assert diag.json()["database"]["reachable"] is True

            listed = client.get("/api/v1/cloud/backups")
            assert listed.status_code == 200
            assert listed.json()["items"][0]["backup_id"] == "vault_001"

            deleted = client.delete("/api/v1/cloud/backups/vault_001")
            assert deleted.status_code == 200
            assert deleted.json()["deleted"] is True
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
