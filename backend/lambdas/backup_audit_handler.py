"""AWS Lambda lightweight handler for S3 encrypted backup metadata & audit events.

Designed strictly to process S3 ObjectCreated / ObjectRemoved notifications on the
private encrypted backup bucket WITHOUT reading object bodies, decrypting blobs,
or logging sensitive user information.
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone
from typing import Any
from urllib.parse import unquote_plus

logger = logging.getLogger("lifeform.backup_audit_lambda")
logger.setLevel(logging.INFO)


def _hash_identifier(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]


def parse_s3_audit_records(event: dict[str, Any]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for record in event.get("Records", []):
        if record.get("eventSource") != "aws:s3":
            continue
        event_name = str(record.get("eventName", "unknown"))
        s3_info = record.get("s3", {})
        bucket_name = str(s3_info.get("bucket", {}).get("name", ""))
        raw_key = unquote_plus(str(s3_info.get("object", {}).get("key", "")))
        size_bytes = int(s3_info.get("object", {}).get("size", 0) or 0)
        etag = str(s3_info.get("object", {}).get("eTag", ""))

        # Extract structural prefix backups/{user_id}/{backup_file} safely without echoing raw user IDs in logs
        parts = [p for p in raw_key.split("/") if p]
        valid_backup_prefix = len(parts) == 3 and parts[0] == "backups" and parts[2].endswith(".lifeform-enc.json")
        user_hash = _hash_identifier(parts[1]) if valid_backup_prefix else "invalid"

        records.append(
            {
                "event_name": event_name,
                "event_time": record.get("eventTime") or datetime.now(timezone.utc).isoformat(),
                "bucket": bucket_name,
                "valid_encrypted_prefix": valid_backup_prefix,
                "user_ref_hash": user_hash,
                "object_key_hash": _hash_identifier(raw_key),
                "size_bytes": size_bytes,
                "etag": etag,
            }
        )
    return records


def lambda_handler(event: dict[str, Any], _context: Any = None) -> dict[str, Any]:
    """Process S3 backup audit events or health-check invocation."""
    if event.get("action") == "health_check":
        return {
            "statusCode": 200,
            "body": json.dumps({"status": "ok", "handler": "lifeform-backup-audit"}),
        }

    audit_entries = parse_s3_audit_records(event)
    non_compliant = [entry for entry in audit_entries if not entry["valid_encrypted_prefix"]]

    # Log only hashed metadata counts; never raw object keys, user IDs, or file contents
    logger.info(
        json.dumps(
            {
                "processed_count": len(audit_entries),
                "unexpected_prefix_count": len(non_compliant),
                "events": audit_entries,
            }
        )
    )

    return {
        "statusCode": 200,
        "processed_count": len(audit_entries),
        "unexpected_prefix_count": len(non_compliant),
        "audit_entries": audit_entries,
    }
