"""Always-Free Amazon DynamoDB encrypted vault backup storage adapter.

Why DynamoDB alongside S3?
- Amazon S3 includes only a 12-month introductory free tier (5 GB), after which charges apply.
- Amazon DynamoDB provides 25 GB storage + 25 WCU / 25 RCU permanently Always Free (₹0/month).
- Identical client-side security boundary applies: plaintext medical payloads are rejected;
  only `LIFEFORM_ENCRYPTED_BACKUP_V1` (PBKDF2-SHA256 + AES-256-GCM) ciphertext verified by
  SHA-256 digest is stored strictly partitioned by authenticated Cognito `user_id`.
"""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import json
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from botocore.config import Config

from app.core.config import Settings
from app.core.errors import LifeFormError
from app.services.aws_storage import (
    SAFE_BACKUP_ID_RE,
    sanitize_user_prefix,
    validate_sha256_b64,
    verify_encrypted_envelope_declaration,
)

MAX_DYNAMODB_ENCRYPTED_BACKUP_BYTES = 350 * 1024  # Safe single-item cap under 400 KiB limit


def _get_table(settings: Settings):
    table_name = settings.dynamodb_backup_table.strip()
    if not table_name:
        raise LifeFormError(
            503,
            "STORAGE_NOT_CONFIGURED",
            "Always-Free DynamoDB backup table is not configured in this environment.",
        )
    ddb = boto3.resource(
        "dynamodb",
        region_name=settings.aws_region,
        config=Config(connect_timeout=4, read_timeout=8, retries={"max_attempts": 3, "mode": "standard"}),
    )
    return ddb.Table(table_name), table_name


def _validate_backup_id(backup_id: str) -> str:
    cleaned = backup_id.strip()
    if not SAFE_BACKUP_ID_RE.match(cleaned):
        raise LifeFormError(
            400,
            "VALIDATION_ERROR",
            "backup_id must be 8-64 alphanumeric, underscore, or hyphen characters.",
        )
    return cleaned


def _emit_redacted_audit(
    settings: Settings,
    event_name: str,
    user_id: str,
    backup_id: str,
    size_bytes: int,
    sha256_b64: str,
) -> None:
    fn_name = settings.backup_audit_lambda_name.strip()
    if not fn_name:
        return
    try:
        client = boto3.client(
            "lambda",
            region_name=settings.aws_region,
            config=Config(connect_timeout=2, read_timeout=3, retries={"max_attempts": 1}),
        )
        payload = {
            "Records": [
                {
                    "eventSource": "aws:s3",
                    "eventName": event_name,
                    "eventTime": datetime.now(timezone.utc).isoformat(),
                    "s3": {
                        "bucket": {"name": settings.dynamodb_backup_table.strip()},
                        "object": {
                            "key": f"backups/{sanitize_user_prefix(user_id)}/{backup_id}.lifeform-enc.json",
                            "size": size_bytes,
                            "eTag": hashlib.sha256(sha256_b64.encode("utf-8")).hexdigest()[:16],
                        },
                    },
                }
            ]
        }
        client.invoke(FunctionName=fn_name, InvocationType="Event", Payload=json.dumps(payload).encode("utf-8"))
    except Exception:
        # Audit event failure must never break client backup operations or leak payload info
        pass


def validate_dynamodb_presign_request(
    settings: Settings,
    user_id: str,
    backup_id: str,
    envelope_format: str,
    cipher_algorithm: str,
    kdf_algorithm: str,
    content_length_bytes: int,
    content_sha256_b64: str,
) -> dict[str, Any]:
    safe_user = sanitize_user_prefix(user_id)
    safe_backup = _validate_backup_id(backup_id)
    verify_encrypted_envelope_declaration(envelope_format, cipher_algorithm, kdf_algorithm)
    sha256_norm = validate_sha256_b64(content_sha256_b64)

    if content_length_bytes < 1 or content_length_bytes > MAX_DYNAMODB_ENCRYPTED_BACKUP_BYTES:
        raise LifeFormError(
            400,
            "VALIDATION_ERROR",
            f"Encrypted backup bundle must be between 1 and {MAX_DYNAMODB_ENCRYPTED_BACKUP_BYTES} bytes.",
        )

    _, table_name = _get_table(settings)
    return {
        "bucket": table_name,
        "object_key": f"backups/{safe_user}/{safe_backup}.lifeform-enc.json",
        "sha256_b64": sha256_norm,
        "signed_content_length_bytes": content_length_bytes,
    }


def put_encrypted_backup_blob(
    settings: Settings,
    user_id: str,
    backup_id: str,
    raw_bytes: bytes,
    expected_sha256_b64: str | None = None,
) -> dict[str, Any]:
    safe_user = sanitize_user_prefix(user_id)
    safe_backup = _validate_backup_id(backup_id)
    if not raw_bytes or len(raw_bytes) > MAX_DYNAMODB_ENCRYPTED_BACKUP_BYTES:
        raise LifeFormError(
            400,
            "VALIDATION_ERROR",
            f"Encrypted backup payload must be between 1 and {MAX_DYNAMODB_ENCRYPTED_BACKUP_BYTES} bytes.",
        )

    actual_sha_b64 = base64.b64encode(hashlib.sha256(raw_bytes).digest()).decode("ascii")
    if expected_sha256_b64:
        expected_norm = validate_sha256_b64(expected_sha256_b64)
        if expected_norm != actual_sha_b64:
            raise LifeFormError(400, "CHECKSUM_MISMATCH", "Uploaded encrypted backup SHA-256 checksum mismatch.")

    try:
        raw_text = raw_bytes.decode("utf-8")
        parsed = json.loads(raw_text)
    except Exception as exc:
        raise LifeFormError(400, "ENCRYPTION_REQUIRED", "Backup body must be valid UTF-8 encrypted envelope JSON.") from exc

    if not isinstance(parsed, dict):
        raise LifeFormError(400, "ENCRYPTION_REQUIRED", "Backup body must be an encrypted envelope object.")
    verify_encrypted_envelope_declaration(
        str(parsed.get("format", "")),
        str(parsed.get("cipher", "")),
        str(parsed.get("kdf", "")),
    )
    if not isinstance(parsed.get("ciphertext"), list) or not isinstance(parsed.get("salt"), list) or not isinstance(parsed.get("iv"), list):
        raise LifeFormError(400, "ENCRYPTION_REQUIRED", "Backup envelope missing encrypted ciphertext/salt/iv fields.")

    table, table_name = _get_table(settings)
    now = datetime.now(timezone.utc).isoformat()
    object_key = f"backups/{safe_user}/{safe_backup}.lifeform-enc.json"
    table.put_item(
        Item={
            "user_id": safe_user,
            "backup_id": safe_backup,
            "object_key": object_key,
            "envelope_json": raw_text,
            "size_bytes": len(raw_bytes),
            "sha256_b64": actual_sha_b64,
            "updated_at": now,
        }
    )
    _emit_redacted_audit(settings, "ObjectCreated:Put", safe_user, safe_backup, len(raw_bytes), actual_sha_b64)
    return {
        "bucket": table_name,
        "object_key": object_key,
        "backup_id": safe_backup,
        "size_bytes": len(raw_bytes),
        "sha256_b64": actual_sha_b64,
    }


def get_encrypted_backup_blob(settings: Settings, user_id: str, backup_id: str) -> str:
    safe_user = sanitize_user_prefix(user_id)
    safe_backup = _validate_backup_id(backup_id)
    table, _ = _get_table(settings)
    res = table.get_item(Key={"user_id": safe_user, "backup_id": safe_backup})
    item = res.get("Item")
    if not item or not item.get("envelope_json"):
        raise LifeFormError(404, "NOT_FOUND", "Encrypted backup not found for authenticated user.")
    return str(item["envelope_json"])


def list_dynamodb_encrypted_backups(settings: Settings, user_id: str) -> list[dict[str, Any]]:
    safe_user = sanitize_user_prefix(user_id)
    table, _ = _get_table(settings)
    res = table.query(
        KeyConditionExpression=Key("user_id").eq(safe_user),
        ProjectionExpression="backup_id, object_key, size_bytes, updated_at, sha256_b64",
    )
    items = sorted(res.get("Items", []), key=lambda i: str(i.get("updated_at", "")), reverse=True)
    return [
        {
            "backup_id": str(item["backup_id"]),
            "object_key": str(item["object_key"]),
            "size_bytes": int(item.get("size_bytes", 0)),
            "last_modified": str(item.get("updated_at", "")),
            "etag": str(item.get("sha256_b64", "")),
        }
        for item in items
    ]


def delete_dynamodb_encrypted_backup(settings: Settings, user_id: str, backup_id: str) -> dict[str, Any]:
    safe_user = sanitize_user_prefix(user_id)
    safe_backup = _validate_backup_id(backup_id)
    table, table_name = _get_table(settings)
    existing = table.get_item(Key={"user_id": safe_user, "backup_id": safe_backup}).get("Item")
    table.delete_item(Key={"user_id": safe_user, "backup_id": safe_backup})
    if existing:
        _emit_redacted_audit(
            settings,
            "ObjectRemoved:Delete",
            safe_user,
            safe_backup,
            int(existing.get("size_bytes", 0)),
            str(existing.get("sha256_b64", "")),
        )
    return {
        "deleted": True,
        "backup_id": safe_backup,
        "object_key": f"backups/{safe_user}/{safe_backup}.lifeform-enc.json",
        "bucket": table_name,
    }
