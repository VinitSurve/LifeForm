"""Always-Free Amazon DynamoDB encrypted vault backup storage adapter.

Supports both compact single-item encrypted envelopes (<= 280 KiB) and atomic
generation-scoped multi-item chunked envelopes (up to 5 MiB) inside the permanent
25 GB Always-Free DynamoDB tier:
- New multi-chunk uploads write to `{backup_id}#CHUNK#{generation_id}#{idx:04d}` before
  updating the manifest item `{backup_id}`, so partial/interrupted uploads never corrupt
  an existing backup.
- Plaintext medical payloads are strictly rejected; only `LIFEFORM_ENCRYPTED_BACKUP_V1`
  (PBKDF2-SHA256 + AES-256-GCM) ciphertext verified by SHA-256 digest is persisted.
"""

from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import json
from typing import Any
from uuid import uuid4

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

MAX_DYNAMODB_ENCRYPTED_BACKUP_BYTES = 5 * 1024 * 1024  # 5 MiB cap (chunked into <=280 KiB DynamoDB items)
CHUNK_SIZE_BYTES = 280 * 1024
# Keep compatibility alias for callers/tests inspecting threshold
CHUNK_SIZE_CHARS = CHUNK_SIZE_BYTES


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


def _chunk_sk(backup_id: str, generation_id: str | None, idx: int) -> str:
    if generation_id:
        return f"{backup_id}#CHUNK#{generation_id}#{idx:04d}"
    return f"{backup_id}#CHUNK#{idx:04d}"


def _state_sk(backup_id: str) -> str:
    return f"{backup_id}#STATE"


def _chunk_utf8_bytes(raw_bytes: bytes, max_bytes: int) -> list[str]:
    """Split valid UTF-8 bytes into strings each strictly <= max_bytes on codepoint boundaries."""
    chunks: list[str] = []
    pos = 0
    total = len(raw_bytes)
    while pos < total:
        end = min(pos + max_bytes, total)
        if end < total:
            # Back up over any UTF-8 continuation bytes (10xxxxxx) so split falls on a char start
            while end > pos and (raw_bytes[end] & 0xC0) == 0x80:
                end -= 1
            if end == pos:
                raise LifeFormError(400, "ENCRYPTION_REQUIRED", "Backup body contains invalid UTF-8 sequence.")
        chunks.append(raw_bytes[pos:end].decode("utf-8"))
        pos = end
    return chunks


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


def _delete_backup_chunks(
    table,
    safe_user: str,
    safe_backup: str,
    chunk_count: int,
    generation_id: str | None = None,
) -> None:
    if chunk_count <= 0:
        return
    with table.batch_writer() as batch:
        for idx in range(chunk_count):
            batch.delete_item(Key={"user_id": safe_user, "backup_id": _chunk_sk(safe_backup, generation_id, idx)})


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

    prev_item = table.get_item(
        Key={"user_id": safe_user, "backup_id": safe_backup},
        ConsistentRead=True,
    ).get("Item")
    prev_chunks = int(prev_item.get("chunk_count", 0)) if prev_item else 0
    prev_gen = str(prev_item.get("chunk_generation") or "") if prev_item else ""

    if len(raw_bytes) <= CHUNK_SIZE_BYTES:
        # Invalidate any concurrent chunked writer claim before publishing single-item manifest
        table.delete_item(Key={"user_id": safe_user, "backup_id": _state_sk(safe_backup)})
        table.put_item(
            Item={
                "user_id": safe_user,
                "backup_id": safe_backup,
                "object_key": object_key,
                "envelope_json": raw_text,
                "chunk_count": 0,
                "chunk_generation": "",
                "size_bytes": len(raw_bytes),
                "sha256_b64": actual_sha_b64,
                "updated_at": now,
            }
        )
        if prev_chunks > 0:
            _delete_backup_chunks(table, safe_user, safe_backup, prev_chunks, prev_gen or None)
        chunk_count = 0
    else:
        generation_id = uuid4().hex[:12]
        chunks = _chunk_utf8_bytes(raw_bytes, CHUNK_SIZE_BYTES)
        # Claim active writer token BEFORE uploading chunks so concurrent DELETE fences publication
        table.put_item(
            Item={
                "user_id": safe_user,
                "backup_id": _state_sk(safe_backup),
                "chunk_of": safe_backup,
                "active_generation": generation_id,
            }
        )
        with table.batch_writer() as batch:
            for idx, chunk_str in enumerate(chunks):
                batch.put_item(
                    Item={
                        "user_id": safe_user,
                        "backup_id": _chunk_sk(safe_backup, generation_id, idx),
                        "chunk_of": safe_backup,
                        "chunk_generation": generation_id,
                        "chunk_index": idx,
                        "chunk_data": chunk_str,
                    }
                )
        manifest_item = {
            "user_id": safe_user,
            "backup_id": safe_backup,
            "object_key": object_key,
            "chunk_count": len(chunks),
            "chunk_generation": generation_id,
            "size_bytes": len(raw_bytes),
            "sha256_b64": actual_sha_b64,
            "updated_at": now,
        }
        client = getattr(getattr(table, "meta", None), "client", None)
        if client is not None and hasattr(client, "transact_write_items"):
            from boto3.dynamodb.types import TypeSerializer

            ser = TypeSerializer()
            try:
                client.transact_write_items(
                    TransactItems=[
                        {
                            "Delete": {
                                "TableName": table_name,
                                "Key": {
                                    "user_id": ser.serialize(safe_user),
                                    "backup_id": ser.serialize(_state_sk(safe_backup)),
                                },
                                "ConditionExpression": "active_generation = :gen",
                                "ExpressionAttributeValues": {":gen": ser.serialize(generation_id)},
                            }
                        },
                        {
                            "Put": {
                                "TableName": table_name,
                                "Item": {k: ser.serialize(v) for k, v in manifest_item.items()},
                            }
                        },
                    ]
                )
            except Exception as exc:
                _delete_backup_chunks(table, safe_user, safe_backup, len(chunks), generation_id)
                raise LifeFormError(
                    409,
                    "CONFLICT",
                    "Backup upload was superseded by a concurrent update or deletion; please retry.",
                ) from exc
        else:
            state_item = table.get_item(
                Key={"user_id": safe_user, "backup_id": _state_sk(safe_backup)},
                ConsistentRead=True,
            ).get("Item")
            if not state_item or state_item.get("active_generation") != generation_id:
                _delete_backup_chunks(table, safe_user, safe_backup, len(chunks), generation_id)
                raise LifeFormError(
                    409,
                    "CONFLICT",
                    "Backup upload was superseded by a concurrent update or deletion; please retry.",
                )
            table.delete_item(Key={"user_id": safe_user, "backup_id": _state_sk(safe_backup)})
            table.put_item(Item=manifest_item)
        if prev_chunks > 0:
            _delete_backup_chunks(table, safe_user, safe_backup, prev_chunks, prev_gen or None)
        chunk_count = len(chunks)

    _emit_redacted_audit(settings, "ObjectCreated:Put", safe_user, safe_backup, len(raw_bytes), actual_sha_b64)
    return {
        "bucket": table_name,
        "object_key": object_key,
        "backup_id": safe_backup,
        "size_bytes": len(raw_bytes),
        "sha256_b64": actual_sha_b64,
        "chunk_count": chunk_count,
    }


def get_encrypted_backup_blob(settings: Settings, user_id: str, backup_id: str) -> str:
    safe_user = sanitize_user_prefix(user_id)
    safe_backup = _validate_backup_id(backup_id)
    table, _ = _get_table(settings)

    for _attempt in range(3):
        item = table.get_item(
            Key={"user_id": safe_user, "backup_id": safe_backup},
            ConsistentRead=True,
        ).get("Item")
        if not item:
            raise LifeFormError(404, "NOT_FOUND", "Encrypted backup not found for authenticated user.")

        chunk_count = int(item.get("chunk_count", 0))
        if chunk_count == 0:
            if not item.get("envelope_json"):
                raise LifeFormError(404, "NOT_FOUND", "Encrypted backup not found for authenticated user.")
            return str(item["envelope_json"])

        gen = str(item.get("chunk_generation") or "") or None
        parts: list[str] = []
        missing_chunk = False
        for idx in range(chunk_count):
            c_item = table.get_item(
                Key={"user_id": safe_user, "backup_id": _chunk_sk(safe_backup, gen, idx)},
                ConsistentRead=True,
            ).get("Item")
            if not c_item or "chunk_data" not in c_item:
                missing_chunk = True
                break
            parts.append(str(c_item["chunk_data"]))

        if missing_chunk:
            # If an overwrite published a newer generation and cleaned up the one we started reading,
            # restart once against the current manifest rather than failing spuriously.
            latest = table.get_item(
                Key={"user_id": safe_user, "backup_id": safe_backup},
                ConsistentRead=True,
            ).get("Item")
            if not latest:
                raise LifeFormError(404, "NOT_FOUND", "Encrypted backup not found for authenticated user.")
            latest_gen = str(latest.get("chunk_generation") or "") or None
            if latest_gen != gen or int(latest.get("chunk_count", 0)) != chunk_count:
                continue
            raise LifeFormError(422, "BACKUP_INCOMPLETE", "Encrypted backup chunks are incomplete or damaged.")

        assembled = "".join(parts)
        actual_sha = base64.b64encode(hashlib.sha256(assembled.encode("utf-8")).digest()).decode("ascii")
        if item.get("sha256_b64") and actual_sha != str(item["sha256_b64"]):
            raise LifeFormError(422, "BACKUP_CORRUPTED", "Encrypted backup digest verification failed.")
        return assembled

    raise LifeFormError(422, "BACKUP_INCOMPLETE", "Encrypted backup chunks are incomplete or damaged.")


def list_dynamodb_encrypted_backups(settings: Settings, user_id: str) -> list[dict[str, Any]]:
    safe_user = sanitize_user_prefix(user_id)
    table, _ = _get_table(settings)
    all_items: list[dict[str, Any]] = []
    query_kwargs: dict[str, Any] = {
        "KeyConditionExpression": Key("user_id").eq(safe_user),
        "ProjectionExpression": "backup_id, object_key, size_bytes, updated_at, sha256_b64, chunk_of",
        "ConsistentRead": True,
    }
    while True:
        res = table.query(**query_kwargs)
        all_items.extend(res.get("Items", []))
        last_key = res.get("LastEvaluatedKey")
        if not last_key:
            break
        query_kwargs["ExclusiveStartKey"] = last_key

    manifests = [
        item for item in all_items
        if not item.get("chunk_of") and "#" not in str(item.get("backup_id", ""))
    ]
    items = sorted(manifests, key=lambda i: str(i.get("updated_at", "")), reverse=True)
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
    # Fence any concurrent chunked PUT before deleting manifest or chunks
    table.delete_item(Key={"user_id": safe_user, "backup_id": _state_sk(safe_backup)})
    existing = table.get_item(
        Key={"user_id": safe_user, "backup_id": safe_backup},
        ConsistentRead=True,
    ).get("Item")

    # Query with ConsistentRead=True and delete ALL chunk records belonging to any generation of backup_id
    chunk_prefix = f"{safe_backup}#CHUNK#"
    chunk_keys: list[dict[str, str]] = []
    query_kwargs: dict[str, Any] = {
        "KeyConditionExpression": Key("user_id").eq(safe_user) & Key("backup_id").begins_with(chunk_prefix),
        "ProjectionExpression": "user_id, backup_id",
        "ConsistentRead": True,
    }
    while True:
        res = table.query(**query_kwargs)
        for item in res.get("Items", []):
            chunk_keys.append({"user_id": str(item["user_id"]), "backup_id": str(item["backup_id"])})
        last_key = res.get("LastEvaluatedKey")
        if not last_key:
            break
        query_kwargs["ExclusiveStartKey"] = last_key

    if chunk_keys:
        with table.batch_writer() as batch:
            for k in chunk_keys:
                batch.delete_item(Key=k)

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
