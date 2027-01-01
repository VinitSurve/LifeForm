"""Account metadata persistence router supporting PostgreSQL and Always-Free DynamoDB."""

from __future__ import annotations

from app.core.config import Settings
from app.core.errors import LifeFormError
from app.services import db_repository, dynamodb_repository


def _repo(settings: Settings):
    backend = settings.resolved_db_backend
    if backend == "postgres":
        return db_repository
    if backend == "dynamodb":
        return dynamodb_repository
    raise LifeFormError(
        503,
        "DATABASE_NOT_CONFIGURED",
        "No persistent account database is configured in this environment.",
    )


def get_profile_and_preferences(settings: Settings, user_id: str) -> dict:
    return _repo(settings).get_profile_and_preferences(settings, user_id)


def upsert_profile_and_preferences(settings: Settings, user_id: str, payload: dict) -> dict:
    return _repo(settings).upsert_profile_and_preferences(settings, user_id, payload)


def delete_account_and_metadata(settings: Settings, user_id: str) -> dict:
    return _repo(settings).delete_account_and_metadata(settings, user_id)


def list_record_metadata(settings: Settings, user_id: str) -> list[dict]:
    return _repo(settings).list_record_metadata(settings, user_id)


def create_record_metadata(settings: Settings, user_id: str, payload: dict) -> dict:
    return _repo(settings).create_record_metadata(settings, user_id, payload)


def delete_record_metadata(settings: Settings, user_id: str, record_id: str) -> None:
    _repo(settings).delete_record_metadata(settings, user_id, record_id)


def list_timeline_entries(settings: Settings, user_id: str) -> list[dict]:
    return _repo(settings).list_timeline_entries(settings, user_id)


def create_timeline_entry(settings: Settings, user_id: str, payload: dict) -> dict:
    return _repo(settings).create_timeline_entry(settings, user_id, payload)


def update_timeline_entry(settings: Settings, user_id: str, entry_id: str, payload: dict) -> dict:
    return _repo(settings).update_timeline_entry(settings, user_id, entry_id, payload)


def delete_timeline_entry(settings: Settings, user_id: str, entry_id: str) -> None:
    _repo(settings).delete_timeline_entry(settings, user_id, entry_id)


def list_observations(settings: Settings, user_id: str) -> list[dict]:
    return _repo(settings).list_observations(settings, user_id)


def create_observation(settings: Settings, user_id: str, payload: dict) -> dict:
    return _repo(settings).create_observation(settings, user_id, payload)


def update_observation(settings: Settings, user_id: str, observation_id: str, payload: dict) -> dict:
    return _repo(settings).update_observation(settings, user_id, observation_id, payload)


def delete_observation(settings: Settings, user_id: str, observation_id: str) -> None:
    _repo(settings).delete_observation(settings, user_id, observation_id)
