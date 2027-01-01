"""Ownership-enforced PostgreSQL CRUD repository with client_entry_id deduplication and optimistic conflict detection."""

from __future__ import annotations

import hashlib
from uuid import UUID, uuid4

from app.core.config import Settings
from app.core.database import get_db_connection
from app.core.errors import LifeFormError


def _require_valid_uuid(raw_id: str, label: str = "identifier") -> UUID:
    try:
        return UUID(raw_id)
    except (ValueError, TypeError) as exc:
        raise LifeFormError(400, "VALIDATION_ERROR", f"Invalid UUID for {label}.") from exc


def _hash_ref(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]


def ensure_account_preferences(settings: Settings, user_id: str) -> None:
    uid = _require_valid_uuid(user_id, "user_id")
    with get_db_connection(settings) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.account_preferences (user_id, auth_provider)
                VALUES (%s, 'cognito')
                ON CONFLICT (user_id) DO NOTHING
                """,
                (uid,),
            )
            cur.execute(
                """
                INSERT INTO public.user_profiles (user_id)
                VALUES (%s)
                ON CONFLICT (user_id) DO NOTHING
                """,
                (uid,),
            )
        conn.commit()


def record_audit_event(
    settings: Settings,
    user_id: str | None,
    actor_type: str,
    event_type: str,
    resource_type: str,
    resource_id: str | None = None,
    request_id: str | None = None,
) -> None:
    uid = _require_valid_uuid(user_id, "user_id") if user_id else None
    with get_db_connection(settings) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.audit_events (user_id, actor_type, event_type, resource_type, resource_ref_hash, request_id)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (uid, actor_type, event_type, resource_type, _hash_ref(resource_id) if resource_id else None, request_id),
            )
        conn.commit()


def get_profile_and_preferences(settings: Settings, user_id: str) -> dict:
    ensure_account_preferences(settings, user_id)
    uid = _require_valid_uuid(user_id, "user_id")
    with get_db_connection(settings) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT ap.user_id, ap.preferred_language, ap.measurement_unit_system,
                       ap.consent_local_analytics, ap.consent_ai_explanations, ap.consent_encrypted_cloud_backup,
                       ap.deletion_requested_at,
                       up.display_name, up.date_of_birth, up.biological_sex_context,
                       up.height_cm, up.weight_kg, up.personal_goals, up.updated_at
                FROM public.account_preferences ap
                JOIN public.user_profiles up ON ap.user_id = up.user_id
                WHERE ap.user_id = %s
                """,
                (uid,),
            )
            row = cur.fetchone()
    if not row:
        raise LifeFormError(404, "NOT_FOUND", "User profile not found.")
    return {
        "user_id": str(row[0]),
        "preferred_language": row[1],
        "unit_system": row[2],
        "consent_local_analytics": bool(row[3]),
        "consent_ai_explanations": bool(row[4]),
        "consent_encrypted_cloud_backup": bool(row[5]),
        "deletion_requested_at": row[6].isoformat() if row[6] else None,
        "display_name": row[7],
        "date_of_birth": row[8],
        "biological_sex_context": row[9],
        "height_cm": row[10],
        "weight_kg": row[11],
        "personal_goals": row[12],
        "updated_at": row[13].isoformat() if row[13] else None,
    }


def upsert_profile_and_preferences(settings: Settings, user_id: str, payload: dict) -> dict:
    ensure_account_preferences(settings, user_id)
    uid = _require_valid_uuid(user_id, "user_id")
    with get_db_connection(settings) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE public.account_preferences
                SET preferred_language = %s,
                    measurement_unit_system = %s,
                    consent_local_analytics = %s,
                    consent_ai_explanations = %s,
                    consent_encrypted_cloud_backup = %s,
                    consent_updated_at = NOW(),
                    updated_at = NOW()
                WHERE user_id = %s
                """,
                (
                    payload["preferred_language"],
                    payload["unit_system"],
                    payload["consent_local_analytics"],
                    payload["consent_ai_explanations"],
                    payload["consent_encrypted_cloud_backup"],
                    uid,
                ),
            )
            cur.execute(
                """
                UPDATE public.user_profiles
                SET display_name = %s,
                    date_of_birth = %s,
                    biological_sex_context = %s,
                    height_cm = %s,
                    weight_kg = %s,
                    personal_goals = %s,
                    updated_at = NOW()
                WHERE user_id = %s
                """,
                (
                    payload["display_name"],
                    payload["date_of_birth"],
                    payload["biological_sex_context"],
                    payload["height_cm"],
                    payload["weight_kg"],
                    payload["personal_goals"],
                    uid,
                ),
            )
        conn.commit()
    record_audit_event(settings, user_id, "user", "profile.updated", "user_profiles", str(uid))
    return get_profile_and_preferences(settings, user_id)


def create_record_metadata(settings: Settings, user_id: str, payload: dict) -> dict:
    ensure_account_preferences(settings, user_id)
    uid = _require_valid_uuid(user_id, "user_id")
    record_id = uuid4()
    client_entry_id = (payload.get("client_entry_id") or "").strip() or None
    with get_db_connection(settings) as conn:
        with conn.cursor() as cur:
            if client_entry_id:
                cur.execute(
                    """
                    INSERT INTO public.medical_record_metadata
                      (id, user_id, client_entry_id, category, document_sha256, page_count, source_type, encrypted_s3_key, encryption_format, recorded_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (user_id, client_entry_id) WHERE client_entry_id IS NOT NULL
                    DO UPDATE SET
                      category = EXCLUDED.category,
                      page_count = EXCLUDED.page_count,
                      encrypted_s3_key = COALESCE(EXCLUDED.encrypted_s3_key, public.medical_record_metadata.encrypted_s3_key),
                      encryption_format = EXCLUDED.encryption_format,
                      updated_at = NOW()
                    RETURNING id, sync_version, recorded_at, created_at
                    """,
                    (
                        record_id,
                        uid,
                        client_entry_id,
                        payload["category"],
                        payload["document_sha256"],
                        payload["page_count"],
                        payload["source_type"],
                        payload.get("encrypted_s3_key"),
                        payload.get("encryption_format", "LOCAL_DEVICE_ONLY"),
                        payload["recorded_at"],
                    ),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO public.medical_record_metadata
                      (id, user_id, category, document_sha256, page_count, source_type, encrypted_s3_key, encryption_format, recorded_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING id, sync_version, recorded_at, created_at
                    """,
                    (
                        record_id,
                        uid,
                        payload["category"],
                        payload["document_sha256"],
                        payload["page_count"],
                        payload["source_type"],
                        payload.get("encrypted_s3_key"),
                        payload.get("encryption_format", "LOCAL_DEVICE_ONLY"),
                        payload["recorded_at"],
                    ),
                )
            row = cur.fetchone()
        conn.commit()
    record_audit_event(settings, user_id, "user", "record_metadata.upserted", "medical_record_metadata", str(row[0]))
    return {
        "id": str(row[0]),
        "client_entry_id": client_entry_id,
        "category": payload["category"],
        "document_sha256": payload["document_sha256"],
        "page_count": payload["page_count"],
        "source_type": payload["source_type"],
        "encryption_format": payload.get("encryption_format", "LOCAL_DEVICE_ONLY"),
        "sync_version": row[1],
        "recorded_at": row[2].isoformat(),
        "created_at": row[3].isoformat(),
    }


def list_record_metadata(settings: Settings, user_id: str) -> list[dict]:
    uid = _require_valid_uuid(user_id, "user_id")
    with get_db_connection(settings) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, client_entry_id, category, document_sha256, page_count, source_type, encrypted_s3_key, encryption_format, sync_version, recorded_at, created_at
                FROM public.medical_record_metadata
                WHERE user_id = %s
                ORDER BY recorded_at DESC
                LIMIT 200
                """,
                (uid,),
            )
            rows = cur.fetchall()
    return [
        {
            "id": str(r[0]),
            "client_entry_id": r[1],
            "category": r[2],
            "document_sha256": r[3],
            "page_count": r[4],
            "source_type": r[5],
            "encrypted_s3_key": r[6],
            "encryption_format": r[7],
            "sync_version": r[8],
            "recorded_at": r[9].isoformat(),
            "created_at": r[10].isoformat(),
        }
        for r in rows
    ]


def delete_record_metadata(settings: Settings, user_id: str, record_id: str) -> None:
    uid = _require_valid_uuid(user_id, "user_id")
    rid = _require_valid_uuid(record_id, "record_id")
    with get_db_connection(settings) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM public.medical_record_metadata WHERE id = %s AND user_id = %s RETURNING id",
                (rid, uid),
            )
            deleted = cur.fetchone()
        conn.commit()
    if not deleted:
        raise LifeFormError(404, "NOT_FOUND", "Medical record metadata not found for authenticated user.")
    record_audit_event(settings, user_id, "user", "record_metadata.deleted", "medical_record_metadata", str(rid))


def create_timeline_entry(settings: Settings, user_id: str, payload: dict) -> dict:
    ensure_account_preferences(settings, user_id)
    uid = _require_valid_uuid(user_id, "user_id")
    entry_id = uuid4()
    client_entry_id = (payload.get("client_entry_id") or "").strip() or None
    rec_id = _require_valid_uuid(payload["record_metadata_id"], "record_metadata_id") if payload.get("record_metadata_id") else None
    with get_db_connection(settings) as conn:
        with conn.cursor() as cur:
            if rec_id:
                cur.execute(
                    "SELECT 1 FROM public.medical_record_metadata WHERE id = %s AND user_id = %s",
                    (rec_id, uid),
                )
                if not cur.fetchone():
                    raise LifeFormError(403, "FORBIDDEN", "Referenced record does not belong to authenticated user.")
            if client_entry_id:
                cur.execute(
                    """
                    INSERT INTO public.timeline_entries (id, user_id, record_metadata_id, client_entry_id, entry_category, source_label, verification_status, occurred_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (user_id, client_entry_id) WHERE client_entry_id IS NOT NULL
                    DO UPDATE SET
                      source_label = EXCLUDED.source_label,
                      verification_status = EXCLUDED.verification_status,
                      updated_at = NOW()
                    RETURNING id, sync_version, occurred_at, created_at, updated_at
                    """,
                    (entry_id, uid, rec_id, client_entry_id, payload["entry_category"], payload["source_label"], payload["verification_status"], payload["occurred_at"]),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO public.timeline_entries (id, user_id, record_metadata_id, entry_category, source_label, verification_status, occurred_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    RETURNING id, sync_version, occurred_at, created_at, updated_at
                    """,
                    (entry_id, uid, rec_id, payload["entry_category"], payload["source_label"], payload["verification_status"], payload["occurred_at"]),
                )
            row = cur.fetchone()
        conn.commit()
    return {
        "id": str(row[0]),
        "client_entry_id": client_entry_id,
        "record_metadata_id": str(rec_id) if rec_id else None,
        "entry_category": payload["entry_category"],
        "source_label": payload["source_label"],
        "verification_status": payload["verification_status"],
        "sync_version": row[1],
        "occurred_at": row[2].isoformat(),
        "created_at": row[3].isoformat(),
        "updated_at": row[4].isoformat(),
    }


def update_timeline_entry(settings: Settings, user_id: str, entry_id: str, payload: dict) -> dict:
    uid = _require_valid_uuid(user_id, "user_id")
    eid = _require_valid_uuid(entry_id, "entry_id")
    expected_version = payload.get("expected_version")
    with get_db_connection(settings) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT sync_version FROM public.timeline_entries WHERE id = %s AND user_id = %s",
                (eid, uid),
            )
            existing = cur.fetchone()
            if not existing:
                raise LifeFormError(404, "NOT_FOUND", "Timeline entry not found for authenticated user.")
            if expected_version is not None and existing[0] != expected_version:
                raise LifeFormError(
                    409,
                    "CONFLICT",
                    f"Timeline version conflict (server version {existing[0]}, expected {expected_version}).",
                )
            cur.execute(
                """
                UPDATE public.timeline_entries
                SET source_label = COALESCE(%s, source_label),
                    verification_status = COALESCE(%s, verification_status),
                    occurred_at = COALESCE(%s, occurred_at),
                    sync_version = sync_version + 1,
                    updated_at = NOW()
                WHERE id = %s AND user_id = %s
                RETURNING id, record_metadata_id, client_entry_id, entry_category, source_label, verification_status, sync_version, occurred_at, updated_at
                """,
                (payload.get("source_label"), payload.get("verification_status"), payload.get("occurred_at"), eid, uid),
            )
            row = cur.fetchone()
        conn.commit()
    return {
        "id": str(row[0]),
        "record_metadata_id": str(row[1]) if row[1] else None,
        "client_entry_id": row[2],
        "entry_category": row[3],
        "source_label": row[4],
        "verification_status": row[5],
        "sync_version": row[6],
        "occurred_at": row[7].isoformat(),
        "updated_at": row[8].isoformat(),
    }


def delete_timeline_entry(settings: Settings, user_id: str, entry_id: str) -> None:
    uid = _require_valid_uuid(user_id, "user_id")
    eid = _require_valid_uuid(entry_id, "entry_id")
    with get_db_connection(settings) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM public.timeline_entries WHERE id = %s AND user_id = %s RETURNING id",
                (eid, uid),
            )
            deleted = cur.fetchone()
        conn.commit()
    if not deleted:
        raise LifeFormError(404, "NOT_FOUND", "Timeline entry not found for authenticated user.")
    record_audit_event(settings, user_id, "user", "timeline_entry.deleted", "timeline_entries", str(eid))


def list_timeline_entries(settings: Settings, user_id: str) -> list[dict]:
    uid = _require_valid_uuid(user_id, "user_id")
    with get_db_connection(settings) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, record_metadata_id, client_entry_id, entry_category, source_label, verification_status, sync_version, occurred_at, created_at, updated_at
                FROM public.timeline_entries
                WHERE user_id = %s
                ORDER BY occurred_at DESC
                LIMIT 200
                """,
                (uid,),
            )
            rows = cur.fetchall()
    return [
        {
            "id": str(r[0]),
            "record_metadata_id": str(r[1]) if r[1] else None,
            "client_entry_id": r[2],
            "entry_category": r[3],
            "source_label": r[4],
            "verification_status": r[5],
            "sync_version": r[6],
            "occurred_at": r[7].isoformat(),
            "created_at": r[8].isoformat(),
            "updated_at": r[9].isoformat(),
        }
        for r in rows
    ]


def create_observation(settings: Settings, user_id: str, payload: dict) -> dict:
    ensure_account_preferences(settings, user_id)
    uid = _require_valid_uuid(user_id, "user_id")
    obs_id = uuid4()
    client_entry_id = (payload.get("client_entry_id") or "").strip() or None
    rec_id = _require_valid_uuid(payload["record_metadata_id"], "record_metadata_id") if payload.get("record_metadata_id") else None
    with get_db_connection(settings) as conn:
        with conn.cursor() as cur:
            if rec_id:
                cur.execute(
                    "SELECT 1 FROM public.medical_record_metadata WHERE id = %s AND user_id = %s",
                    (rec_id, uid),
                )
                if not cur.fetchone():
                    raise LifeFormError(403, "FORBIDDEN", "Referenced record does not belong to authenticated user.")
            if client_entry_id:
                cur.execute(
                    """
                    INSERT INTO public.extracted_observations
                      (id, user_id, record_metadata_id, client_entry_id, metric_name, numeric_value, unit, reference_range, page_number, extraction_confidence, verification_status, observed_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (user_id, client_entry_id) WHERE client_entry_id IS NOT NULL
                    DO UPDATE SET
                      numeric_value = EXCLUDED.numeric_value,
                      unit = EXCLUDED.unit,
                      verification_status = EXCLUDED.verification_status,
                      updated_at = NOW()
                    RETURNING id, sync_version, observed_at, updated_at
                    """,
                    (
                        obs_id,
                        uid,
                        rec_id,
                        client_entry_id,
                        payload["metric_name"],
                        payload.get("numeric_value"),
                        payload.get("unit"),
                        payload.get("reference_range"),
                        payload.get("page_number"),
                        payload.get("extraction_confidence"),
                        payload["verification_status"],
                        payload["observed_at"],
                    ),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO public.extracted_observations
                      (id, user_id, record_metadata_id, metric_name, numeric_value, unit, reference_range, page_number, extraction_confidence, verification_status, observed_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING id, sync_version, observed_at, updated_at
                    """,
                    (
                        obs_id,
                        uid,
                        rec_id,
                        payload["metric_name"],
                        payload.get("numeric_value"),
                        payload.get("unit"),
                        payload.get("reference_range"),
                        payload.get("page_number"),
                        payload.get("extraction_confidence"),
                        payload["verification_status"],
                        payload["observed_at"],
                    ),
                )
            row = cur.fetchone()
        conn.commit()
    return {
        "id": str(row[0]),
        "client_entry_id": client_entry_id,
        "metric_name": payload["metric_name"],
        "numeric_value": payload.get("numeric_value"),
        "unit": payload.get("unit"),
        "verification_status": payload["verification_status"],
        "sync_version": row[1],
        "observed_at": row[2].isoformat(),
        "updated_at": row[3].isoformat(),
    }


def update_observation(settings: Settings, user_id: str, observation_id: str, payload: dict) -> dict:
    uid = _require_valid_uuid(user_id, "user_id")
    oid = _require_valid_uuid(observation_id, "observation_id")
    expected_version = payload.get("expected_version")
    with get_db_connection(settings) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT sync_version FROM public.extracted_observations WHERE id = %s AND user_id = %s",
                (oid, uid),
            )
            existing = cur.fetchone()
            if not existing:
                raise LifeFormError(404, "NOT_FOUND", "Observation not found for authenticated user.")
            if expected_version is not None and existing[0] != expected_version:
                raise LifeFormError(
                    409,
                    "CONFLICT",
                    f"Observation version conflict (server version {existing[0]}, expected {expected_version}).",
                )
            cur.execute(
                """
                UPDATE public.extracted_observations
                SET numeric_value = COALESCE(%s, numeric_value),
                    unit = COALESCE(%s, unit),
                    reference_range = COALESCE(%s, reference_range),
                    verification_status = COALESCE(%s, verification_status),
                    sync_version = sync_version + 1,
                    updated_at = NOW()
                WHERE id = %s AND user_id = %s
                RETURNING id, record_metadata_id, client_entry_id, metric_name, numeric_value, unit, reference_range, verification_status, sync_version, observed_at, updated_at
                """,
                (
                    payload.get("numeric_value"),
                    payload.get("unit"),
                    payload.get("reference_range"),
                    payload.get("verification_status"),
                    oid,
                    uid,
                ),
            )
            row = cur.fetchone()
        conn.commit()
    return {
        "id": str(row[0]),
        "record_metadata_id": str(row[1]) if row[1] else None,
        "client_entry_id": row[2],
        "metric_name": row[3],
        "numeric_value": row[4],
        "unit": row[5],
        "reference_range": row[6],
        "verification_status": row[7],
        "sync_version": row[8],
        "observed_at": row[9].isoformat(),
        "updated_at": row[10].isoformat(),
    }


def delete_observation(settings: Settings, user_id: str, observation_id: str) -> None:
    uid = _require_valid_uuid(user_id, "user_id")
    oid = _require_valid_uuid(observation_id, "observation_id")
    with get_db_connection(settings) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM public.extracted_observations WHERE id = %s AND user_id = %s RETURNING id",
                (oid, uid),
            )
            deleted = cur.fetchone()
        conn.commit()
    if not deleted:
        raise LifeFormError(404, "NOT_FOUND", "Observation not found for authenticated user.")
    record_audit_event(settings, user_id, "user", "observation.deleted", "extracted_observations", str(oid))


def list_observations(settings: Settings, user_id: str) -> list[dict]:
    uid = _require_valid_uuid(user_id, "user_id")
    with get_db_connection(settings) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, record_metadata_id, client_entry_id, metric_name, numeric_value, unit, reference_range, page_number, extraction_confidence, verification_status, sync_version, observed_at, updated_at
                FROM public.extracted_observations
                WHERE user_id = %s
                ORDER BY observed_at DESC
                LIMIT 500
                """,
                (uid,),
            )
            rows = cur.fetchall()
    return [
        {
            "id": str(r[0]),
            "record_metadata_id": str(r[1]) if r[1] else None,
            "client_entry_id": r[2],
            "metric_name": r[3],
            "numeric_value": r[4],
            "unit": r[5],
            "reference_range": r[6],
            "page_number": r[7],
            "extraction_confidence": r[8],
            "verification_status": r[9],
            "sync_version": r[10],
            "observed_at": r[11].isoformat(),
            "updated_at": r[12].isoformat(),
        }
        for r in rows
    ]


def delete_account_and_metadata(settings: Settings, user_id: str) -> dict:
    uid = _require_valid_uuid(user_id, "user_id")
    with get_db_connection(settings) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM public.account_preferences WHERE user_id = %s RETURNING user_id",
                (uid,),
            )
            row = cur.fetchone()
        conn.commit()
    return {"deleted": bool(row), "user_id": str(uid)}
