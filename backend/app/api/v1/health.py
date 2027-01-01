"""Health check and shared domain contract endpoints."""

import json
from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings

router = APIRouter(tags=["health"])


@router.get("/health")
async def health_check() -> dict:
    return {"status": "ok", "service": "lifeform-api", "version": "v1"}


@router.get("/meta/contracts")
async def get_domain_contracts(settings: Settings = Depends(get_settings)) -> dict:
    contract_path = settings.repo_root / "packages" / "contracts" / "lifeform-domain.json"
    if not contract_path.exists():
        return {"schemaVersion": "1.0.0", "apiVersion": "v1"}
    return json.loads(contract_path.read_text(encoding="utf-8"))
