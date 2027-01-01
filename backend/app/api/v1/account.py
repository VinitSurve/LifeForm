"""Authenticated, ownership-enforced PostgreSQL account, profile, metadata, timeline & observation CRUD endpoints."""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import Settings, get_settings
from app.core.errors import LifeFormError
from app.services import account_store

router = APIRouter(prefix="/account", tags=["account"])


def _require_db(settings: Settings) -> None:
    if settings.resolved_db_backend == "none":
        raise LifeFormError(
            503,
            "DATABASE_NOT_CONFIGURED",
            "No persistent account database is configured in this environment.",
        )


class ProfilePreferencesUpsert(BaseModel):
    display_name: str = Field(default="", max_length=120)
    date_of_birth: str = Field(default="", max_length=32)
    biological_sex_context: Literal["unspecified", "female", "male", "intersex"] = "unspecified"
    height_cm: float | None = Field(default=None, ge=30, le=280)
    weight_kg: float | None = Field(default=None, ge=1, le=500)
    unit_system: Literal["metric", "imperial"] = "metric"
    preferred_language: str = Field(default="en", max_length=16)
    personal_goals: str = Field(default="", max_length=400)
    consent_local_analytics: bool = True
    consent_ai_explanations: bool = True
    consent_encrypted_cloud_backup: bool = False


class RecordMetadataCreate(BaseModel):
    client_entry_id: str | None = Field(default=None, max_length=128)
    category: Literal["lab_report", "prescription", "imaging_report", "clinical_note", "vital_log", "other"]
    document_sha256: str = Field(..., min_length=64, max_length=64)
    page_count: int = Field(default=1, ge=1, le=500)
    source_type: Literal["pdf_upload", "image_upload", "camera_scan", "device_import"]
    encrypted_s3_key: str | None = Field(default=None, max_length=256)
    encryption_format: Literal["LOCAL_DEVICE_ONLY", "LIFEFORM_ENCRYPTED_BACKUP_V1"] = "LOCAL_DEVICE_ONLY"
    recorded_at: datetime


class TimelineEntryCreate(BaseModel):
    client_entry_id: str | None = Field(default=None, max_length=128)
    record_metadata_id: str | None = None
    entry_category: Literal["lab_report", "measurement", "user_note", "document"]
    source_label: str = Field(..., min_length=1, max_length=120)
    verification_status: Literal["unverified_ocr", "user_verified", "manual_entry", "device_imported"]
    occurred_at: datetime


class TimelineEntryUpdate(BaseModel):
    source_label: str | None = Field(default=None, min_length=1, max_length=120)
    verification_status: Literal["unverified_ocr", "user_verified", "manual_entry", "device_imported"] | None = None
    occurred_at: datetime | None = None
    expected_version: int | None = Field(default=None, ge=1)


class ObservationCreate(BaseModel):
    client_entry_id: str | None = Field(default=None, max_length=128)
    record_metadata_id: str | None = None
    metric_name: str = Field(..., min_length=1, max_length=120)
    numeric_value: float | None = None
    unit: str | None = Field(default=None, max_length=32)
    reference_range: str | None = Field(default=None, max_length=64)
    page_number: int | None = Field(default=None, ge=1)
    extraction_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    verification_status: Literal["unverified_ocr", "user_verified", "manual_entry", "device_imported"]
    observed_at: datetime


class ObservationUpdate(BaseModel):
    numeric_value: float | None = None
    unit: str | None = Field(default=None, max_length=32)
    reference_range: str | None = Field(default=None, max_length=64)
    verification_status: Literal["unverified_ocr", "user_verified", "manual_entry", "device_imported"] | None = None
    expected_version: int | None = Field(default=None, ge=1)


@router.get("/profile")
async def get_my_profile(
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict:
    _require_db(settings)
    return account_store.get_profile_and_preferences(settings, user.user_id)


@router.put("/profile")
async def update_my_profile(
    payload: ProfilePreferencesUpsert,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict:
    _require_db(settings)
    return account_store.upsert_profile_and_preferences(settings, user.user_id, payload.model_dump())


@router.delete("/profile")
async def delete_my_account_data(
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict:
    _require_db(settings)
    return account_store.delete_account_and_metadata(settings, user.user_id)


@router.get("/records")
async def list_my_records_metadata(
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict:
    _require_db(settings)
    return {"items": account_store.list_record_metadata(settings, user.user_id)}


@router.post("/records")
async def create_my_record_metadata(
    payload: RecordMetadataCreate,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict:
    _require_db(settings)
    return account_store.create_record_metadata(settings, user.user_id, payload.model_dump())


@router.delete("/records/{record_id}")
async def delete_my_record_metadata(
    record_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict:
    _require_db(settings)
    account_store.delete_record_metadata(settings, user.user_id, record_id)
    return {"deleted": True, "id": record_id}


@router.get("/timeline")
async def list_my_timeline(
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict:
    _require_db(settings)
    return {"items": account_store.list_timeline_entries(settings, user.user_id)}


@router.post("/timeline")
async def create_my_timeline_entry(
    payload: TimelineEntryCreate,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict:
    _require_db(settings)
    return account_store.create_timeline_entry(settings, user.user_id, payload.model_dump())


@router.put("/timeline/{entry_id}")
async def update_my_timeline_entry(
    entry_id: str,
    payload: TimelineEntryUpdate,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict:
    _require_db(settings)
    return account_store.update_timeline_entry(settings, user.user_id, entry_id, payload.model_dump())


@router.delete("/timeline/{entry_id}")
async def delete_my_timeline_entry(
    entry_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict:
    _require_db(settings)
    account_store.delete_timeline_entry(settings, user.user_id, entry_id)
    return {"deleted": True, "id": entry_id}


@router.get("/observations")
async def list_my_observations(
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict:
    _require_db(settings)
    return {"items": account_store.list_observations(settings, user.user_id)}


@router.post("/observations")
async def create_my_observation(
    payload: ObservationCreate,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict:
    _require_db(settings)
    return account_store.create_observation(settings, user.user_id, payload.model_dump())


@router.put("/observations/{observation_id}")
async def update_my_observation(
    observation_id: str,
    payload: ObservationUpdate,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict:
    _require_db(settings)
    return account_store.update_observation(settings, user.user_id, observation_id, payload.model_dump())


@router.delete("/observations/{observation_id}")
async def delete_my_observation(
    observation_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict:
    _require_db(settings)
    account_store.delete_observation(settings, user.user_id, observation_id)
    return {"deleted": True, "id": observation_id}
