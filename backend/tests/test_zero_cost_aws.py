"""Tests for zero-cost Always-Free AWS DynamoDB, Lambda Mangum handler, and pure-Python fallbacks."""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
from types import SimpleNamespace

from PIL import Image
import pytest

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import Settings, get_settings
from app.core.errors import LifeFormError
from app.main import create_app
from app.schemas.domain import BaselineRequest, MeasurementPoint
from app.services import analytics, dynamodb_backup_storage, dynamodb_repository, ocr


class _FakeDynamoTable:
    """Minimal in-memory DynamoDB Table mock supporting pk/sk and user_id/backup_id keys."""

    def __init__(self, key_fields: tuple[str, str], table_name: str):
        self.key_fields = key_fields
        self.items: dict[tuple[str, str], dict] = {}
        self.consistent_reads: list[str] = []

        class _ConditionalFailed(Exception):
            pass

        self._cond_err = _ConditionalFailed
        table_ref = self

        def _transact_write_items(TransactItems: list[dict]):  # noqa: N803
            from boto3.dynamodb.types import TypeDeserializer

            deser = TypeDeserializer()
            staged_puts: list[tuple[tuple[str, str], dict]] = []
            staged_deletes: list[tuple[str, str]] = []
            for entry in TransactItems:
                if "Delete" in entry:
                    d = entry["Delete"]
                    key = (
                        str(deser.deserialize(d["Key"][table_ref.key_fields[0]])),
                        str(deser.deserialize(d["Key"][table_ref.key_fields[1]])),
                    )
                    cur = table_ref.items.get(key)
                    if "ConditionExpression" in d:
                        expected = deser.deserialize(d["ExpressionAttributeValues"][":gen"])
                        if not cur or cur.get("active_generation") != expected:
                            raise _ConditionalFailed("TransactionCanceledException: ConditionalCheckFailed")
                    staged_deletes.append(key)
                elif "Put" in entry:
                    raw_item = {k: deser.deserialize(v) for k, v in entry["Put"]["Item"].items()}
                    staged_puts.append((table_ref._key_of(raw_item), raw_item))
            for k in staged_deletes:
                table_ref.items.pop(k, None)
            for k, v in staged_puts:
                table_ref.items[k] = v

        self.meta = SimpleNamespace(
            client=SimpleNamespace(
                exceptions=SimpleNamespace(ConditionalCheckFailedException=_ConditionalFailed),
                transact_write_items=_transact_write_items,
            )
        )

    def _key_of(self, d: dict) -> tuple[str, str]:
        return (str(d[self.key_fields[0]]), str(d[self.key_fields[1]]))

    def put_item(self, Item: dict, ConditionExpression: str | None = None):  # noqa: N803
        key = self._key_of(Item)
        if ConditionExpression and "attribute_not_exists" in ConditionExpression and key in self.items:
            raise self._cond_err("Already exists")
        self.items[key] = dict(Item)

    def get_item(self, Key: dict, ConsistentRead: bool = False):  # noqa: N803
        if ConsistentRead:
            self.consistent_reads.append(str(Key.get(self.key_fields[1], "")))
        key = self._key_of(Key)
        item = self.items.get(key)
        return {"Item": dict(item)} if item else {}

    def delete_item(self, Key: dict):  # noqa: N803
        self.items.pop(self._key_of(Key), None)

    def update_item(self, Key: dict, UpdateExpression: str, ExpressionAttributeValues: dict):  # noqa: N803
        key = self._key_of(Key)
        cur = dict(self.items.get(key, Key))
        mapping = {
            ":pl": "preferred_language",
            ":us": "unit_system",
            ":cla": "consent_local_analytics",
            ":cae": "consent_ai_explanations",
            ":cecb": "consent_encrypted_cloud_backup",
            ":dn": "display_name",
            ":dob": "date_of_birth",
            ":bsc": "biological_sex_context",
            ":h": "height_cm",
            ":w": "weight_kg",
            ":pg": "personal_goals",
            ":ua": "updated_at",
        }
        for expr_key, attr in mapping.items():
            if expr_key in ExpressionAttributeValues:
                cur[attr] = ExpressionAttributeValues[expr_key]
        self.items[key] = cur

    def query(self, **kwargs):
        from boto3.dynamodb.conditions import AttributeBase

        expr = kwargs.get("KeyConditionExpression")
        literals = []

        def _walk(node):
            vals = getattr(node, "_values", None)
            if not vals:
                return
            for v in vals:
                if hasattr(v, "_values"):
                    _walk(v)
                elif not isinstance(v, AttributeBase):
                    literals.append(str(v))

        _walk(expr)
        pk_target = literals[0] if literals else None
        sk_prefix = literals[1] if len(literals) > 1 else None
        matched = []
        for (pk_val, sk_val), item in self.items.items():
            if pk_target and pk_val != pk_target:
                continue
            if sk_prefix and not sk_val.startswith(sk_prefix):
                continue
            matched.append(dict(item))
        return {"Items": matched}

    def batch_writer(self):
        table = self

        class _Batch:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc_val, exc_tb):
                return False

            def put_item(self, Item: dict):  # noqa: N803
                table.put_item(Item=Item)

            def delete_item(self, Key: dict):  # noqa: N803
                table.delete_item(Key=Key)

        return _Batch()


def test_dynamodb_repository_crud_isolation_and_conflicts(monkeypatch):
    fake_table = _FakeDynamoTable(("pk", "sk"), "lifeform-account-data")
    monkeypatch.setattr(dynamodb_repository, "_get_table", lambda _s: fake_table)
    settings = Settings(require_auth=True, db_backend="dynamodb", dynamodb_account_table="lifeform-account-data")

    u1 = "11111111-1111-1111-1111-111111111111"
    u2 = "22222222-2222-2222-2222-222222222222"

    profile = dynamodb_repository.upsert_profile_and_preferences(
        settings,
        u1,
        {
            "preferred_language": "en",
            "unit_system": "metric",
            "consent_local_analytics": True,
            "consent_ai_explanations": True,
            "consent_encrypted_cloud_backup": True,
            "display_name": "Vinit",
            "date_of_birth": "2000-01-01",
            "biological_sex_context": "male",
            "height_cm": 175.0,
            "weight_kg": 70.0,
            "personal_goals": "Consistent sleep",
        },
    )
    assert profile["display_name"] == "Vinit"
    assert profile["height_cm"] == 175.0

    rec1 = dynamodb_repository.create_record_metadata(
        settings,
        u1,
        {
            "client_entry_id": "doc-sync-1",
            "category": "lab_report",
            "document_sha256": "a" * 64,
            "page_count": 2,
            "source_type": "pdf_upload",
            "recorded_at": datetime.now(timezone.utc),
        },
    )
    rec1_dup = dynamodb_repository.create_record_metadata(
        settings,
        u1,
        {
            "client_entry_id": "doc-sync-1",
            "category": "lab_report",
            "document_sha256": "a" * 64,
            "page_count": 2,
            "source_type": "pdf_upload",
            "recorded_at": datetime.now(timezone.utc),
        },
    )
    assert rec1["id"] == rec1_dup["id"]

    # Cross-user record reference rejected
    with pytest.raises(LifeFormError) as exc_info:
        dynamodb_repository.create_observation(
            settings,
            u2,
            {
                "record_metadata_id": rec1["id"],
                "metric_name": "Weight",
                "numeric_value": 70.0,
                "unit": "kg",
                "verification_status": "manual_entry",
                "observed_at": datetime.now(timezone.utc),
            },
        )
    assert exc_info.value.status_code == 403

    tl = dynamodb_repository.create_timeline_entry(
        settings,
        u1,
        {
            "client_entry_id": "tl-1",
            "record_metadata_id": rec1["id"],
            "entry_category": "lab_report",
            "source_label": "CBC",
            "verification_status": "unverified_ocr",
            "occurred_at": datetime.now(timezone.utc),
        },
    )
    updated_tl = dynamodb_repository.update_timeline_entry(
        settings,
        u1,
        tl["id"],
        {"verification_status": "user_verified", "expected_version": 1},
    )
    assert updated_tl["sync_version"] == 2
    assert updated_tl["verification_status"] == "user_verified"

    with pytest.raises(LifeFormError) as conflict:
        dynamodb_repository.update_timeline_entry(
            settings,
            u1,
            tl["id"],
            {"verification_status": "user_verified", "expected_version": 1},
        )
    assert conflict.value.status_code == 409

    wiped = dynamodb_repository.delete_account_and_metadata(settings, u1)
    assert wiped["deleted"] is True
    assert dynamodb_repository.list_record_metadata(settings, u1) == []


def test_dynamodb_backup_storage_rejects_plaintext_and_roundtrips(monkeypatch):
    fake_table = _FakeDynamoTable(("user_id", "backup_id"), "lifeform-encrypted-backups")
    monkeypatch.setattr(dynamodb_backup_storage, "_get_table", lambda _s: (fake_table, "lifeform-encrypted-backups"))
    settings = Settings(
        storage_provider="dynamodb_encrypted_backup",
        dynamodb_backup_table="lifeform-encrypted-backups",
    )

    uid = "11111111-1111-1111-1111-111111111111"
    other = "22222222-2222-2222-2222-222222222222"

    # Reject plaintext
    with pytest.raises(LifeFormError) as err:
        dynamodb_backup_storage.put_encrypted_backup_blob(
            settings, uid, "vault_20270101", b'{"notes": "plaintext"}'
        )
    assert err.value.error_code == "ENCRYPTION_REQUIRED"

    envelope = json.dumps(
        {
            "format": "LIFEFORM_ENCRYPTED_BACKUP_V1",
            "cipher": "AES-256-GCM",
            "kdf": "PBKDF2-SHA256-250000",
            "salt": [1, 2, 3],
            "iv": [4, 5, 6],
            "ciphertext": [7, 8, 9],
        }
    ).encode("utf-8")
    digest_b64 = base64.b64encode(hashlib.sha256(envelope).digest()).decode("ascii")

    saved = dynamodb_backup_storage.put_encrypted_backup_blob(
        settings, uid, "vault_20270101", envelope, expected_sha256_b64=digest_b64
    )
    assert saved["size_bytes"] == len(envelope)
    assert len(dynamodb_backup_storage.list_dynamodb_encrypted_backups(settings, uid)) == 1
    assert dynamodb_backup_storage.list_dynamodb_encrypted_backups(settings, other) == []
    assert dynamodb_backup_storage.get_encrypted_backup_blob(settings, uid, "vault_20270101") == envelope.decode("utf-8")

    with pytest.raises(LifeFormError) as not_found:
        dynamodb_backup_storage.get_encrypted_backup_blob(settings, other, "vault_20270101")
    assert not_found.value.status_code == 404


def test_analytics_pure_python_fallback_matches_scipy(monkeypatch):
    t0 = datetime(2027, 1, 1, tzinfo=timezone.utc)
    req = BaselineRequest(
        height_cm=175,
        weight_kg=72,
        measurements=[
            MeasurementPoint(metric_type="weight_kg", value=74.0, unit="kg", recorded_at=t0, source="manual"),
            MeasurementPoint(metric_type="weight_kg", value=73.0, unit="kg", recorded_at=t0 + timedelta(days=5), source="manual"),
            MeasurementPoint(metric_type="weight_kg", value=72.0, unit="kg", recorded_at=t0 + timedelta(days=10), source="manual"),
        ],
    )
    res_scipy = analytics.compute_baselines_and_trends(req)
    monkeypatch.setattr(analytics, "_HAS_SCIPY_STACK", False)
    res_py = analytics.compute_baselines_and_trends(req)
    assert res_scipy.summaries[0].trend_slope_per_day == res_py.summaries[0].trend_slope_per_day
    assert res_scipy.summaries[0].baseline_mean == res_py.summaries[0].baseline_mean


def test_ocr_graceful_fallback_without_tesseract(monkeypatch):
    monkeypatch.setattr(ocr, "pytesseract", None)
    buf = io.BytesIO()
    Image.new("RGB", (60, 40), color="white").save(buf, format="PNG")
    out = ocr.extract_medical_document("scan.png", buf.getvalue())
    assert out.ocr_engine == "tesseract_unavailable"
    assert out.extracted_values == []


def test_lambda_mangum_handler_health_and_cloud_status():
    from app.lambda_handler import handler

    event = {
        "version": "2.0",
        "routeKey": "$default",
        "rawPath": "/api/v1/health",
        "rawQueryString": "",
        "headers": {"host": "example.lambda-url.ap-south-1.on.aws"},
        "requestContext": {
            "http": {"method": "GET", "path": "/api/v1/health", "sourceIp": "127.0.0.1"}
        },
        "isBase64Encoded": False,
    }
    resp = handler(event, SimpleNamespace(aws_request_id="req-1"))
    assert resp["statusCode"] == 200
    assert json.loads(resp["body"])["status"] == "ok"


def test_cloud_backup_direct_endpoints_with_auth_override(monkeypatch):
    fake_table = _FakeDynamoTable(("user_id", "backup_id"), "lifeform-encrypted-backups")
    monkeypatch.setattr(dynamodb_backup_storage, "_get_table", lambda _s: (fake_table, "lifeform-encrypted-backups"))
    app = create_app()
    test_settings = Settings(
        require_auth=True,
        storage_provider="dynamodb_encrypted_backup",
        dynamodb_backup_table="lifeform-encrypted-backups",
        db_backend="dynamodb",
        dynamodb_account_table="lifeform-account-data",
    )
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        user_id="11111111-1111-1111-1111-111111111111", email="test@example.com", role="authenticated"
    )
    from fastapi.testclient import TestClient

    client = TestClient(app)
    status = client.get("/api/v1/cloud/status").json()
    assert status["storage_provider"] == "dynamodb_encrypted_backup"
    assert status["database_backend"] == "dynamodb"
    assert status["backup_configured"] is True

    envelope = json.dumps(
        {
            "format": "LIFEFORM_ENCRYPTED_BACKUP_V1",
            "cipher": "AES-256-GCM",
            "kdf": "PBKDF2-SHA256-250000",
            "salt": [1, 2],
            "iv": [3, 4],
            "ciphertext": [5, 6],
        }
    ).encode("utf-8")
    digest_b64 = base64.b64encode(hashlib.sha256(envelope).digest()).decode("ascii")

    presign = client.post(
        "/api/v1/cloud/backup/presign-upload",
        json={
            "backup_id": "vault_2027010112",
            "envelope_format": "LIFEFORM_ENCRYPTED_BACKUP_V1",
            "cipher_algorithm": "AES-256-GCM",
            "kdf_algorithm": "PBKDF2-SHA256-250000",
            "content_length_bytes": len(envelope),
            "content_sha256_b64": digest_b64,
        },
    )
    assert presign.status_code == 200
    assert presign.json()["direct_upload"] is True

    put_res = client.put(
        "/api/v1/cloud/backup/object/vault_2027010112",
        content=envelope,
        headers={"Content-Type": "application/json", "X-LifeForm-Content-SHA256": digest_b64},
    )
    assert put_res.status_code == 200

    get_res = client.get("/api/v1/cloud/backup/object/vault_2027010112")
    assert get_res.status_code == 200
    assert get_res.content == envelope


def test_cognito_scope_supports_pkce_openid_and_srp_admin(monkeypatch):
    import time as _time
    import jwt as _jwt
    from cryptography.hazmat.primitives.asymmetric import rsa
    from app.core import auth as _auth

    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(_auth, "_jwks_client", lambda _u: SimpleNamespace(get_signing_key_from_jwt=lambda _t: SimpleNamespace(key=priv.public_key())))
    settings = Settings(cognito_region="ap-south-1", cognito_user_pool_id="ap-south-1_TestPool1", cognito_app_client_id="client1")
    now = int(_time.time())
    for scope_val in ("openid email profile", "aws.cognito.signin.user.admin"):
        tok = _jwt.encode(
            {"sub": "11111111-1111-1111-1111-111111111111", "token_use": "access", "client_id": "client1", "scope": scope_val, "iss": settings.resolved_cognito_issuer, "iat": now, "exp": now + 300},
            priv,
            algorithm="RS256",
        )
        assert _auth.verify_cognito_jwt(tok, settings).user_id == "11111111-1111-1111-1111-111111111111"

    bad_tok = _jwt.encode(
        {"sub": "11111111-1111-1111-1111-111111111111", "token_use": "access", "client_id": "client1", "scope": "unrecognized", "iss": settings.resolved_cognito_issuer, "iat": now, "exp": now + 300},
        priv,
        algorithm="RS256",
    )
    with pytest.raises(LifeFormError) as exc:
        _auth.verify_cognito_jwt(bad_tok, settings)
    assert exc.value.status_code == 403


def test_dynamodb_backup_chunked_large_bundle_roundtrips_and_deletes(monkeypatch):
    fake_table = _FakeDynamoTable(("user_id", "backup_id"), "lifeform-encrypted-backups")
    monkeypatch.setattr(dynamodb_backup_storage, "_get_table", lambda _s: (fake_table, "lifeform-encrypted-backups"))
    settings = Settings(
        storage_provider="dynamodb_encrypted_backup",
        dynamodb_backup_table="lifeform-encrypted-backups",
    )
    uid = "11111111-1111-1111-1111-111111111111"
    # Exceed 280 KiB chunk threshold -> forces 3 chunks (~600 KiB JSON)
    large_cipher = [42] * 210_000
    envelope = json.dumps(
        {
            "format": "LIFEFORM_ENCRYPTED_BACKUP_V1",
            "cipher": "AES-256-GCM",
            "kdf": "PBKDF2-SHA256-250000",
            "salt": [1, 2, 3],
            "iv": [4, 5, 6],
            "ciphertext": large_cipher,
        }
    ).encode("utf-8")
    assert len(envelope) > dynamodb_backup_storage.CHUNK_SIZE_CHARS
    digest_b64 = base64.b64encode(hashlib.sha256(envelope).digest()).decode("ascii")

    saved = dynamodb_backup_storage.put_encrypted_backup_blob(
        settings, uid, "large_vault_2027", envelope, expected_sha256_b64=digest_b64
    )
    assert saved["chunk_count"] >= 2

    # Listing returns only manifest entry, never internal chunk rows
    listed = dynamodb_backup_storage.list_dynamodb_encrypted_backups(settings, uid)
    assert [i["backup_id"] for i in listed] == ["large_vault_2027"]

    # Download reassembles chunks and validates SHA-256 digest
    restored = dynamodb_backup_storage.get_encrypted_backup_blob(settings, uid, "large_vault_2027")
    assert restored.encode("utf-8") == envelope

    # Delete removes manifest and every chunk item cleanly
    dynamodb_backup_storage.delete_dynamodb_encrypted_backup(settings, uid, "large_vault_2027")
    assert fake_table.items == {}


def test_dynamodb_partial_chunk_upload_preserves_prior_backup_and_cleans_orphans(monkeypatch):
    fake_table = _FakeDynamoTable(("user_id", "backup_id"), "lifeform-encrypted-backups")
    monkeypatch.setattr(dynamodb_backup_storage, "_get_table", lambda _s: (fake_table, "lifeform-encrypted-backups"))
    settings = Settings(
        storage_provider="dynamodb_encrypted_backup",
        dynamodb_backup_table="lifeform-encrypted-backups",
    )
    uid = "11111111-1111-1111-1111-111111111111"

    v1_envelope = json.dumps(
        {
            "format": "LIFEFORM_ENCRYPTED_BACKUP_V1",
            "cipher": "AES-256-GCM",
            "kdf": "PBKDF2-SHA256-250000",
            "salt": [1, 2, 3],
            "iv": [4, 5, 6],
            "ciphertext": [10] * 120_000,
        }
    ).encode("utf-8")
    dynamodb_backup_storage.put_encrypted_backup_blob(settings, uid, "resilient_vault1", v1_envelope)

    # Simulate interrupted generation-2 chunk write where 1 chunk lands before batch crash
    fake_table.put_item(
        Item={
            "user_id": uid,
            "backup_id": "resilient_vault1#CHUNK#deadbeef1234#0000",
            "chunk_of": "resilient_vault1",
            "chunk_generation": "deadbeef1234",
            "chunk_index": 0,
            "chunk_data": "{incomplete",
        }
    )

    # Existing valid generation-1 backup still restores uncorrupted & listing still excludes orphan chunk
    assert dynamodb_backup_storage.get_encrypted_backup_blob(settings, uid, "resilient_vault1").encode("utf-8") == v1_envelope
    listed = dynamodb_backup_storage.list_dynamodb_encrypted_backups(settings, uid)
    assert [i["backup_id"] for i in listed] == ["resilient_vault1"]

    # Deleting backup removes manifest, v1 chunks, AND orphaned generation chunks
    dynamodb_backup_storage.delete_dynamodb_encrypted_backup(settings, uid, "resilient_vault1")
    assert fake_table.items == {}


def test_dynamodb_backup_utf8_byte_chunking_and_consistent_reads(monkeypatch):
    fake_table = _FakeDynamoTable(("user_id", "backup_id"), "lifeform-encrypted-backups")
    monkeypatch.setattr(dynamodb_backup_storage, "_get_table", lambda _s: (fake_table, "lifeform-encrypted-backups"))
    settings = Settings(
        storage_provider="dynamodb_encrypted_backup",
        dynamodb_backup_table="lifeform-encrypted-backups",
    )
    uid = "11111111-1111-1111-1111-111111111111"

    # 110,000 4-byte emoji chars -> < 280K characters, but ~440 KB UTF-8 bytes (> single DDB item)
    raw_bytes = json.dumps(
        {
            "format": "LIFEFORM_ENCRYPTED_BACKUP_V1",
            "cipher": "AES-256-GCM",
            "kdf": "PBKDF2-SHA256-250000",
            "salt": [1, 2, 3],
            "iv": [4, 5, 6],
            "ciphertext": [9, 8, 7],
            "note": "\U0001f9ec" * 110_000,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    assert len(raw_bytes.decode("utf-8")) < dynamodb_backup_storage.CHUNK_SIZE_BYTES
    assert len(raw_bytes) > dynamodb_backup_storage.CHUNK_SIZE_BYTES

    saved = dynamodb_backup_storage.put_encrypted_backup_blob(settings, uid, "emoji_vault_2027", raw_bytes)
    assert saved["chunk_count"] >= 2

    for (_pk, sk), row in fake_table.items.items():
        if "#CHUNK#" in sk:
            assert len(str(row["chunk_data"]).encode("utf-8")) <= dynamodb_backup_storage.CHUNK_SIZE_BYTES

    restored = dynamodb_backup_storage.get_encrypted_backup_blob(settings, uid, "emoji_vault_2027")
    assert restored.encode("utf-8") == raw_bytes
    assert "emoji_vault_2027" in fake_table.consistent_reads


def test_dynamodb_backup_get_restarts_cleanly_on_concurrent_overwrite(monkeypatch):
    fake_table = _FakeDynamoTable(("user_id", "backup_id"), "lifeform-encrypted-backups")
    monkeypatch.setattr(dynamodb_backup_storage, "_get_table", lambda _s: (fake_table, "lifeform-encrypted-backups"))
    settings = Settings(
        storage_provider="dynamodb_encrypted_backup",
        dynamodb_backup_table="lifeform-encrypted-backups",
    )
    uid = "11111111-1111-1111-1111-111111111111"

    v1 = json.dumps(
        {
            "format": "LIFEFORM_ENCRYPTED_BACKUP_V1",
            "cipher": "AES-256-GCM",
            "kdf": "PBKDF2-SHA256-250000",
            "salt": [1, 2],
            "iv": [3, 4],
            "ciphertext": [1] * 120_000,
        }
    ).encode("utf-8")
    v2 = json.dumps(
        {
            "format": "LIFEFORM_ENCRYPTED_BACKUP_V1",
            "cipher": "AES-256-GCM",
            "kdf": "PBKDF2-SHA256-250000",
            "salt": [1, 2],
            "iv": [3, 4],
            "ciphertext": [2] * 125_000,
        }
    ).encode("utf-8")
    dynamodb_backup_storage.put_encrypted_backup_blob(settings, uid, "race_vault_2027", v1)

    orig_get_item = fake_table.get_item
    triggered = {"done": False}

    def _raced_get_item(Key: dict, ConsistentRead: bool = False):  # noqa: N803
        res = orig_get_item(Key=Key, ConsistentRead=ConsistentRead)
        if not triggered["done"] and "#CHUNK#" in str(Key.get("backup_id", "")):
            # Simulate concurrent overwrite deleting gen1 chunks right before GET reads them
            triggered["done"] = True
            fake_table.get_item = orig_get_item
            dynamodb_backup_storage.put_encrypted_backup_blob(settings, uid, "race_vault_2027", v2)
            return orig_get_item(Key=Key, ConsistentRead=ConsistentRead)
        return res

    fake_table.get_item = _raced_get_item
    restored = dynamodb_backup_storage.get_encrypted_backup_blob(settings, uid, "race_vault_2027")
    assert restored.encode("utf-8") == v2


def test_dynamodb_concurrent_delete_aborts_chunked_put_with_conflict(monkeypatch):
    fake_table = _FakeDynamoTable(("user_id", "backup_id"), "lifeform-encrypted-backups")
    monkeypatch.setattr(dynamodb_backup_storage, "_get_table", lambda _s: (fake_table, "lifeform-encrypted-backups"))
    settings = Settings(
        storage_provider="dynamodb_encrypted_backup",
        dynamodb_backup_table="lifeform-encrypted-backups",
    )
    uid = "11111111-1111-1111-1111-111111111111"

    large_env = json.dumps(
        {
            "format": "LIFEFORM_ENCRYPTED_BACKUP_V1",
            "cipher": "AES-256-GCM",
            "kdf": "PBKDF2-SHA256-250000",
            "salt": [1, 2],
            "iv": [3, 4],
            "ciphertext": [7] * 120_000,
        }
    ).encode("utf-8")

    orig_tx = fake_table.meta.client.transact_write_items

    def _delete_before_commit(TransactItems: list[dict]):  # noqa: N803
        # Simulate DELETE racing in after chunks were uploaded and right before manifest commit
        fake_table.meta.client.transact_write_items = orig_tx
        dynamodb_backup_storage.delete_dynamodb_encrypted_backup(settings, uid, "conflict_vault1")
        return orig_tx(TransactItems=TransactItems)

    fake_table.meta.client.transact_write_items = _delete_before_commit
    with pytest.raises(LifeFormError) as err:
        dynamodb_backup_storage.put_encrypted_backup_blob(settings, uid, "conflict_vault1", large_env)
    assert err.value.status_code == 409
    assert err.value.error_code == "CONFLICT"
    assert fake_table.items == {}
