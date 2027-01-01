"""Licensed 3D anatomy asset catalog loader and system metadata."""

import json
from pathlib import Path

from app.core.config import Settings
from app.core.errors import LifeFormError


def load_anatomy_manifest(settings: Settings) -> dict:
    manifest_path: Path = settings.repo_root / "assets" / "anatomy" / "manifest.json"
    if not manifest_path.exists():
        return {
            "schemaVersion": "1.0.0",
            "assets": [],
            "notice": "No licensed anatomy manifest present yet.",
        }
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def get_system_assets(settings: Settings, system_id: str) -> dict:
    manifest = load_anatomy_manifest(settings)
    assets = [a for a in manifest.get("assets", []) if a.get("body_system") == system_id]
    if not assets and system_id not in {
        "skeletal",
        "muscular",
        "cardiovascular",
        "nervous",
        "respiratory",
        "digestive",
        "urinary",
        "reproductive",
    }:
        raise LifeFormError(404, "NOT_FOUND", f"Unknown body system: {system_id}")
    return {"body_system": system_id, "assets": assets}
