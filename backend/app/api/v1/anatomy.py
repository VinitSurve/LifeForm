"""Anatomy asset catalog and system metadata endpoints."""

from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.services.anatomy import get_system_assets, load_anatomy_manifest

router = APIRouter(prefix="/anatomy", tags=["anatomy"])


@router.get("/catalog")
async def get_anatomy_catalog(settings: Settings = Depends(get_settings)) -> dict:
    return load_anatomy_manifest(settings)


@router.get("/systems/{system_id}")
async def get_anatomy_system(system_id: str, settings: Settings = Depends(get_settings)) -> dict:
    return get_system_assets(settings, system_id)
