"""Always-Free Amazon DynamoDB account & health-metadata repository.

Mirrors the PostgreSQL repository contracts (`db_repository.py`) with strict Cognito
`user_id` partition scoping (`pk = USER#<uid>`), `client_entry_id` deduplication,
optimistic concurrency (`expected_version`), and zero plaintext medical file storage.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import hashlib
from typing import Any
from uuid import UUID, uuid4

import boto3
from boto3.dynamodb.conditions import Key
from botocore.config import Config

from app.core.config import Settings
from app.core.errors import LifeFormError


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _to_iso(value: Any) -> str:
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return dt.isoformat()
    return str(value)


def _to_ddb(value: Any) -> Any:
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, datetime):
        return _to_iso(value)
    if isinstance(value, dict):
        return {k: _to_ddb(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_to_ddb(v) for v in value]
    return value


def _from_num(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return float(value)
    return float(value)


def _require_valid_uuid(raw_id: str, label: str = "identifier") -> str:
    try:
        return str(UUID(str(raw_id)))
    except (ValueError, TypeError) as exc:
        raise LifeFormError(400, "VALIDATION_ERROR", f"Invalid UUID for {label}.") from exc


def _hash_ref(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]


def _get_table(settings: Settings):
    table_name = settings.dynamodb_account_table.strip()
    if not table_name:
        raise LifeFormError(503, "DATABASE_NOT_CONFIGURED", "DynamoDB account table is not configured.")
    ddb = boto3.resource(
        "dynamodb",
        region_name=settings.aws_region,
        config=Config(connect_timeout=4, read_timeout=8, retries={"max_attempts": 3, "mode": "standard"}),
    )
    return ddb.Table(table_name)


def ensure_account_preferences(settings: Settings, user_id: str) -> None:
    uid = _require_valid_uuid(user_id, "user_id")
    table = _get_table(settings)
    pk = f"USER#{uid}"
    now = _now_iso()
    try:
        table.put_item(
            Item={
                "pk": pk,
                "sk": "PROFILE#PREFS",
                "user_id": uid,
                "auth_provider": "cognito",
                "preferred_language": "en",
                "unit_system": "metric",
                "consent_local_analytics": True,
                "consent_ai_explanations": True,
                "consent_encrypted_cloud_backup": False,
                "deletion_requested_at": None,
                "display_name": "",
                "date_of_birth": "",
                "biological_sex_context": "unspecified",
                "height_cm": None,
                "weight_kg": None,
                "personal_goals": "",
                "created_at": now,
                "updated_at": now,
            },
            ConditionExpression="attribute_not_exists(pk) AND attribute_not_exists(sk)",
        )
    except table.meta.client.exceptions.ConditionalCheckFailedException:
        pass


def record_audit_event(
    settings: Settings,
    user_id: str | None,
    actor_type: str,
    event_type: str,
    resource_type: str,
    resource_id: str | None = None,
    request_id: str | None = None,
) -> None:
    if not user_id:
        return
    uid = _require_valid_uuid(user_id, "user_id")
    table = _get_table(settings)
    now = _now_iso()
    table.put_item(
        Item={
            "pk": f"USER#{uid}",
            "sk": f"AUDIT#{now}#{uuid4()}",
            "actor_type": actor_type,
            "event_type": event_type,
            "resource_type": resource_type,
            "resource_ref_hash": _hash_ref(resource_id) if resource_id else None,
            "request_id": request_id,
            "created_at": now,
        }
    )


def get_profile_and_preferences(settings: Settings, user_id: str) -> dict:
    ensure_account_preferences(settings, user_id)
    uid = _require_valid_uuid(user_id, "user_id")
    table = _get_table(settings)
    res = table.get_item(Key={"pk": f"USER#{uid}", "sk": "PROFILE#PREFS"})
    item = res.get("Item")
    if not item:
        raise LifeFormError(404, "NOT_FOUND", "User profile not found.")
    return {
        "user_id": str(item["user_id"]),
        "preferred_language": item.get("preferred_language", "en"),
        "unit_system": item.get("unit_system", "metric"),
        "consent_local_analytics": bool(item.get("consent_local_analytics", True)),
        "consent_ai_explanations": bool(item.get("consent_ai_explanations", True)),
        "consent_encrypted_cloud_backup": bool(item.get("consent_encrypted_cloud_backup", False)),
        "deletion_requested_at": item.get("deletion_requested_at"),
        "display_name": item.get("display_name", ""),
        "date_of_birth": item.get("date_of_birth", ""),
        "biological_sex_context": item.get("biological_sex_context", "unspecified"),
        "height_cm": _from_num(item.get("height_cm")),
        "weight_kg": _from_num(item.get("weight_kg")),
        "personal_goals": item.get("personal_goals", ""),
        "updated_at": item.get("updated_at"),
    }


def upsert_profile_and_preferences(settings: Settings, user_id: str, payload: dict) -> dict:
    ensure_account_preferences(settings, user_id)
    uid = _require_valid_uuid(user_id, "user_id")
    table = _get_table(settings)
    now = _now_iso()
    table.update_item(
        Key={"pk": f"USER#{uid}", "sk": "PROFILE#PREFS"},
        UpdateExpression=(
            "SET preferred_language = :pl, unit_system = :us, consent_local_analytics = :cla, "
            "consent_ai_explanations = :cae, consent_encrypted_cloud_backup = :cecb, "
            "display_name = :dn, date_of_birth = :dob, biological_sex_context = :bsc, "
            "height_cm = :h, weight_kg = :w, personal_goals = :pg, updated_at = :ua"
        ),
        ExpressionAttributeValues=_to_ddb({
            ":pl": payload["preferred_language"],
            ":us": payload["unit_system"],
            ":cla": bool(payload["consent_local_analytics"]),
            ":cae": bool(payload["consent_ai_explanations"]),
            ":cecb": bool(payload["consent_encrypted_cloud_backup"]),
            ":dn": payload["display_name"],
            ":dob": payload["date_of_birth"],
            ":bsc": payload["biological_sex_context"],
            ":h": payload.get("height_cm"),
            ":w": payload.get("weight_kg"),
            ":pg": payload["personal_goals"],
            ":ua": now,
        }),
    )
    record_audit_event(settings, uid, "user", "profile.updated", "user_profiles", uid)
    return get_profile_and_preferences(settings, uid)


def _find_by_client_entry_id(table, uid: str, prefix: str, client_entry_id: str) -> dict | None:
    res = table.query(
        KeyConditionExpression=Key("pk").eq(f"USER#{uid}") & Key("sk").begins_with(prefix),
    )
    for item in res.get("Items", []):
        if item.get("client_entry_id") == client_entry_id:
            return item
    return None


def create_record_metadata(settings: Settings, user_id: str, payload: dict) -> dict:
    ensure_account_preferences(settings, user_id)
    uid = _require_valid_uuid(user_id, "user_id")
    table = _get_table(settings)
    pk = f"USER#{uid}"
    client_entry_id = (payload.get("client_entry_id") or "").strip() or None
    now = _now_iso()

    existing = _find_by_client_entry_id(table, uid, "RECORD#", client_entry_id) if client_entry_id else None
    record_id = existing["id"] if existing else str(uuid4())
    sync_version = int(existing.get("sync_version", 1)) if existing else 1
    created_at = existing.get("created_at", now) if existing else now
    recorded_at = _to_iso(payload["recorded_at"])
    item = _to_ddb({
        "pk": pk,
        "sk": f"RECORD#{record_id}",
        "id": record_id,
        "client_entry_id": client_entry_id,
        "category": payload["category"],
        "document_sha256": payload["document_sha256"],
        "page_count": int(payload["page_count"]),
        "source_type": payload["source_type"],
        "encrypted_s3_key": payload.get("encrypted_s3_key") or (existing.get("encrypted_s3_key") if existing else None),
        "encryption_format": payload.get("encryption_format", "LOCAL_DEVICE_ONLY"),
        "sync_version": sync_version,
        "recorded_at": recorded_at,
        "created_at": created_at,
        "updated_at": now,
    })
    table.put_item(Item=item)
    record_audit_event(settings, uid, "user", "record_metadata.upserted", "medical_record_metadata", record_id)
    return {
        "id": record_id,
        "client_entry_id": client_entry_id,
        "category": payload["category"],
        "document_sha256": payload["document_sha256"],
        "page_count": int(payload["page_count"]),
        "source_type": payload["source_type"],
        "encryption_format": payload.get("encryption_format", "LOCAL_DEVICE_ONLY"),
        "sync_version": sync_version,
        "recorded_at": recorded_at,
        "created_at": created_at,
    }


def list_record_metadata(settings: Settings, user_id: str) -> list[dict]:
    uid = _require_valid_uuid(user_id, "user_id")
    table = _get_table(settings)
    res = table.query(KeyConditionExpression=Key("pk").eq(f"USER#{uid}") & Key("sk").begins_with("RECORD#"))
    items = sorted(res.get("Items", []), key=lambda i: i.get("recorded_at", ""), reverse=True)[:200]
    return [
        {
            "id": r["id"],
            "client_entry_id": r.get("client_entry_id"),
            "category": r["category"],
            "document_sha256": r["document_sha256"],
            "page_count": int(r["page_count"]),
            "source_type": r["source_type"],
            "encrypted_s3_key": r.get("encrypted_s3_key"),
            "encryption_format": r.get("encryption_format", "LOCAL_DEVICE_ONLY"),
            "sync_version": int(r.get("sync_version", 1)),
            "recorded_at": r["recorded_at"],
            "created_at": r["created_at"],
        }
        for r in items
    ]


def delete_record_metadata(settings: Settings, user_id: str, record_id: str) -> None:
    uid = _require_valid_uuid(user_id, "user_id")
    rid = _require_valid_uuid(record_id, "record_id")
    table = _get_table(settings)
    key = {"pk": f"USER#{uid}", "sk": f"RECORD#{rid}"}
    if not table.get_item(Key=key).get("Item"):
        raise LifeFormError(404, "NOT_FOUND", "Medical record metadata not found for authenticated user.")
    table.delete_item(Key=key)
    record_audit_event(settings, uid, "user", "record_metadata.deleted", "medical_record_metadata", rid)


def create_timeline_entry(settings: Settings, user_id: str, payload: dict) -> dict:
    ensure_account_preferences(settings, user_id)
    uid = _require_valid_uuid(user_id, "user_id")
    table = _get_table(settings)
    pk = f"USER#{uid}"
    rec_id = _require_valid_uuid(payload["record_metadata_id"], "record_metadata_id") if payload.get("record_metadata_id") else None
    if rec_id and not table.get_item(Key={"pk": pk, "sk": f"RECORD#{rec_id}"}).get("Item"):
        raise LifeFormError(403, "FORBIDDEN", "Referenced record does not belong to authenticated user.")

    client_entry_id = (payload.get("client_entry_id") or "").strip() or None
    existing = _find_by_client_entry_id(table, uid, "TIMELINE#", client_entry_id) if client_entry_id else None
    entry_id = existing["id"] if existing else str(uuid4())
    sync_version = int(existing.get("sync_version", 1)) if existing else 1
    now = _now_iso()
    created_at = existing.get("created_at", now) if existing else now
    occurred_at = _to_iso(payload["occurred_at"])
    item = _to_ddb({
        "pk": pk,
        "sk": f"TIMELINE#{entry_id}",
        "id": entry_id,
        "record_metadata_id": rec_id,
        "client_entry_id": client_entry_id,
        "entry_category": payload["entry_category"],
        "source_label": payload["source_label"],
        "verification_status": payload["verification_status"],
        "sync_version": sync_version,
        "occurred_at": occurred_at,
        "created_at": created_at,
        "updated_at": now,
    })
    table.put_item(Item=item)
    return {
        "id": entry_id,
        "client_entry_id": client_entry_id,
        "record_metadata_id": rec_id,
        "entry_category": payload["entry_category"],
        "source_label": payload["source_label"],
        "verification_status": payload["verification_status"],
        "sync_version": sync_version,
        "occurred_at": occurred_at,
        "created_at": created_at,
        "updated_at": now,
    }


def update_timeline_entry(settings: Settings, user_id: str, entry_id: str, payload: dict) -> dict:
    uid = _require_valid_uuid(user_id, "user_id")
    eid = _require_valid_uuid(entry_id, "entry_id")
    table = _get_table(settings)
    key = {"pk": f"USER#{uid}", "sk": f"TIMELINE#{eid}"}
    existing = table.get_item(Key=key).get("Item")
    if not existing:
        raise LifeFormError(404, "NOT_FOUND", "Timeline entry not found for authenticated user.")
    server_version = int(existing.get("sync_version", 1))
    expected_version = payload.get("expected_version")
    if expected_version is not None and server_version != expected_version:
        raise LifeFormError(
            409,
            "CONFLICT",
            f"Timeline version conflict (server version {server_version}, expected {expected_version}).",
        )
    now = _now_iso()
    updated_item = {
        **existing,
        "source_label": payload.get("source_label") or existing["source_label"],
        "verification_status": payload.get("verification_status") or existing["verification_status"],
        "occurred_at": _to_iso(payload["occurred_at"]) if payload.get("occurred_at") else existing["occurred_at"],
        "sync_version": server_version + 1,
        "updated_at": now,
    }
    table.put_item(Item=_to_ddb(updated_item))
    return {
        "id": eid,
        "record_metadata_id": updated_item.get("record_metadata_id"),
        "client_entry_id": updated_item.get("client_entry_id"),
        "entry_category": updated_item["entry_category"],
        "source_label": updated_item["source_label"],
        "verification_status": updated_item["verification_status"],
        "sync_version": int(updated_item["sync_version"]),
        "occurred_at": updated_item["occurred_at"],
        "updated_at": now,
    }


def delete_timeline_entry(settings: Settings, user_id: str, entry_id: str) -> None:
    uid = _require_valid_uuid(user_id, "user_id")
    eid = _require_valid_uuid(entry_id, "entry_id")
    table = _get_table(settings)
    key = {"pk": f"USER#{uid}", "sk": f"TIMELINE#{eid}"}
    if not table.get_item(Key=key).get("Item"):
        raise LifeFormError(404, "NOT_FOUND", "Timeline entry not found for authenticated user.")
    table.delete_item(Key=key)
    record_audit_event(settings, uid, "user", "timeline_entry.deleted", "timeline_entries", eid)


def list_timeline_entries(settings: Settings, user_id: str) -> list[dict]:
    uid = _require_valid_uuid(user_id, "user_id")
    table = _get_table(settings)
    res = table.query(KeyConditionExpression=Key("pk").eq(f"USER#{uid}") & Key("sk").begins_with("TIMELINE#"))
    items = sorted(res.get("Items", []), key=lambda i: i.get("occurred_at", ""), reverse=True)[:200]
    return [
        {
            "id": r["id"],
            "record_metadata_id": r.get("record_metadata_id"),
            "client_entry_id": r.get("client_entry_id"),
            "entry_category": r["entry_category"],
            "source_label": r["source_label"],
            "verification_status": r["verification_status"],
            "sync_version": int(r.get("sync_version", 1)),
            "occurred_at": r["occurred_at"],
            "created_at": r["created_at"],
            "updated_at": r["updated_at"],
        }
        for r in items
    ]


def create_observation(settings: Settings, user_id: str, payload: dict) -> dict:
    ensure_account_preferences(settings, user_id)
    uid = _require_valid_uuid(user_id, "user_id")
    table = _get_table(settings)
    pk = f"USER#{uid}"
    rec_id = _require_valid_uuid(payload["record_metadata_id"], "record_metadata_id") if payload.get("record_metadata_id") else None
    if rec_id and not table.get_item(Key={"pk": pk, "sk": f"RECORD#{rec_id}"}).get("Item"):
        raise LifeFormError(403, "FORBIDDEN", "Referenced record does not belong to authenticated user.")

    client_entry_id = (payload.get("client_entry_id") or "").strip() or None
    existing = _find_by_client_entry_id(table, uid, "OBS#", client_entry_id) if client_entry_id else None
    obs_id = existing["id"] if existing else str(uuid4())
    sync_version = int(existing.get("sync_version", 1)) if existing else 1
    now = _now_iso()
    observed_at = _to_iso(payload["observed_at"])
    item = _to_ddb({
        "pk": pk,
        "sk": f"OBS#{obs_id}",
        "id": obs_id,
        "record_metadata_id": rec_id,
        "client_entry_id": client_entry_id,
        "metric_name": payload["metric_name"],
        "numeric_value": payload.get("numeric_value"),
        "unit": payload.get("unit"),
        "reference_range": payload.get("reference_range"),
        "page_number": payload.get("page_number"),
        "extraction_confidence": payload.get("extraction_confidence"),
        "verification_status": payload["verification_status"],
        "sync_version": sync_version,
        "observed_at": observed_at,
        "updated_at": now,
    })
    table.put_item(Item=item)
    return {
        "id": obs_id,
        "client_entry_id": client_entry_id,
        "metric_name": payload["metric_name"],
        "numeric_value": payload.get("numeric_value"),
        "unit": payload.get("unit"),
        "verification_status": payload["verification_status"],
        "sync_version": sync_version,
        "observed_at": observed_at,
        "updated_at": now,
    }


def update_observation(settings: Settings, user_id: str, observation_id: str, payload: dict) -> dict:
    uid = _require_valid_uuid(user_id, "user_id")
    oid = _require_valid_uuid(observation_id, "observation_id")
    table = _get_table(settings)
    key = {"pk": f"USER#{uid}", "sk": f"OBS#{oid}"}
    existing = table.get_item(Key=key).get("Item")
    if not existing:
        raise LifeFormError(404, "NOT_FOUND", "Observation not found for authenticated user.")
    server_version = int(existing.get("sync_version", 1))
    expected_version = payload.get("expected_version")
    if expected_version is not None and server_version != expected_version:
        raise LifeFormError(
            409,
            "CONFLICT",
            f"Observation version conflict (server version {server_version}, expected {expected_version}).",
        )
    now = _now_iso()
    num_val = payload.get("numeric_value") if payload.get("numeric_value") is not None else existing.get("numeric_value")
    updated_item = {
        **existing,
        "numeric_value": num_val,
        "unit": payload.get("unit") if payload.get("unit") is not None else existing.get("unit"),
        "reference_range": payload.get("reference_range") if payload.get("reference_range") is not None else existing.get("reference_range"),
        "verification_status": payload.get("verification_status") or existing["verification_status"],
        "sync_version": server_version + 1,
        "updated_at": now,
    }
    table.put_item(Item=_to_ddb(updated_item))
    return {
        "id": oid,
        "record_metadata_id": updated_item.get("record_metadata_id"),
        "client_entry_id": updated_item.get("client_entry_id"),
        "metric_name": updated_item["metric_name"],
        "numeric_value": _from_num(updated_item.get("numeric_value")),
        "unit": updated_item.get("unit"),
        "reference_range": updated_item.get("reference_range"),
        "verification_status": updated_item["verification_status"],
        "sync_version": int(updated_item["sync_version"]),
        "observed_at": updated_item["observed_at"],
        "updated_at": now,
    }


def delete_observation(settings: Settings, user_id: str, observation_id: str) -> None:
    uid = _require_valid_uuid(user_id, "user_id")
    oid = _require_valid_uuid(observation_id, "observation_id")
    table = _get_table(settings)
    key = {"pk": f"USER#{uid}", "sk": f"OBS#{oid}"}
    if not table.get_item(Key=key).get("Item"):
        raise LifeFormError(404, "NOT_FOUND", "Observation not found for authenticated user.")
    table.delete_item(Key=key)
    record_audit_event(settings, uid, "user", "observation.deleted", "extracted_observations", oid)


def list_observations(settings: Settings, user_id: str) -> list[dict]:
    uid = _require_valid_uuid(user_id, "user_id")
    table = _get_table(settings)
    res = table.query(KeyConditionExpression=Key("pk").eq(f"USER#{uid}") & Key("sk").begins_with("OBS#"))
    items = sorted(res.get("Items", []), key=lambda i: i.get("observed_at", ""), reverse=True)[:500]
    return [
        {
            "id": r["id"],
            "record_metadata_id": r.get("record_metadata_id"),
            "client_entry_id": r.get("client_entry_id"),
            "metric_name": r["metric_name"],
            "numeric_value": _from_num(r.get("numeric_value")),
            "unit": r.get("unit"),
            "reference_range": r.get("reference_range"),
            "page_number": int(r["page_number"]) if r.get("page_number") is not None else None,
            "extraction_confidence": _from_num(r.get("extraction_confidence")),
            "verification_status": r["verification_status"],
            "sync_version": int(r.get("sync_version", 1)),
            "observed_at": r["observed_at"],
            "updated_at": r["updated_at"],
        }
        for r in items
    ]


def delete_account_and_metadata(settings: Settings, user_id: str) -> dict:
    uid = _require_valid_uuid(user_id, "user_id")
    table = _get_table(settings)
    pk = f"USER#{uid}"
    res = table.query(KeyConditionExpression=Key("pk").eq(pk), ProjectionExpression="pk, sk")
    items = res.get("Items", [])
    with table.batch_writer() as batch:
        for item in items:
            batch.delete_item(Key={"pk": item["pk"], "sk": item["sk"]})
    return {"deleted": bool(items), "user_id": uid}
