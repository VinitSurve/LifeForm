"""Cloud migration readiness, authenticated DB diagnostics, and client-encrypted backup endpoints."""

from fastapi import APIRouter, Depends, Header, Request, Response
from pydantic import BaseModel, Field

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import Settings, get_settings
from app.core.database import check_database_health
from app.services.aws_storage import (
    MAX_ENCRYPTED_BACKUP_BYTES,
    create_encrypted_backup_download_url,
    create_encrypted_backup_upload_url,
    delete_user_encrypted_backup,
    list_user_encrypted_backups,
    resolve_anatomy_asset_base_url,
)
from app.services.dynamodb_backup_storage import (
    delete_dynamodb_encrypted_backup,
    get_encrypted_backup_blob,
    list_dynamodb_encrypted_backups,
    put_encrypted_backup_blob,
    validate_dynamodb_presign_request,
)

router = APIRouter(prefix="/cloud", tags=["cloud"])


class EncryptedBackupPresignUploadRequest(BaseModel):
    backup_id: str = Field(..., min_length=8, max_length=64)
    envelope_format: str = Field(..., description="Must be LIFEFORM_ENCRYPTED_BACKUP_V1")
    cipher_algorithm: str = Field(..., description="Must be AES-256-GCM")
    kdf_algorithm: str = Field(..., description="Must start with PBKDF2-SHA256")
    content_length_bytes: int = Field(..., ge=1, le=MAX_ENCRYPTED_BACKUP_BYTES)
    content_sha256_b64: str = Field(..., min_length=43, max_length=48)


class EncryptedBackupPresignDownloadRequest(BaseModel):
    backup_id: str = Field(..., min_length=8, max_length=64)


@router.get("/status")
async def get_cloud_readiness_status(settings: Settings = Depends(get_settings)) -> dict:
    """Public capability summary without triggering live DB probes or leaking hostnames."""
    anatomy_delivery = resolve_anatomy_asset_base_url(settings)
    db_backend = settings.resolved_db_backend
    return {
        "auth_provider": settings.auth_provider,
        "cognito_configured": bool(settings.cognito_user_pool_id and settings.cognito_app_client_id),
        "storage_provider": settings.storage_provider,
        "s3_backup_configured": settings.aws_backup_configured,
        "backup_configured": settings.aws_backup_configured,
        "aws_region": settings.aws_region,
        "database_backend": db_backend,
        "database_configured": db_backend != "none",
        "anatomy_delivery": anatomy_delivery,
        "local_first_policy": "Plaintext medical uploads prohibited; client-side encryption required for backups.",
    }


@router.get("/diagnostics")
async def get_cloud_diagnostics(
    _user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict:
    """Authenticated cloud/database connectivity check without exposing secrets or hostnames."""
    db_status = check_database_health(settings)
    return {
        "auth_provider": settings.auth_provider,
        "storage_provider": settings.storage_provider,
        "database": {
            "configured": db_status.configured,
            "reachable": db_status.reachable,
            "dialect": db_status.dialect,
            "detail": db_status.detail,
        },
    }


@router.post("/backup/presign-upload")
async def presign_encrypted_backup_upload(
    payload: EncryptedBackupPresignUploadRequest,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict:
    if settings.storage_provider == "dynamodb_encrypted_backup":
        meta = validate_dynamodb_presign_request(
            settings=settings,
            user_id=user.user_id,
            backup_id=payload.backup_id,
            envelope_format=payload.envelope_format,
            cipher_algorithm=payload.cipher_algorithm,
            kdf_algorithm=payload.kdf_algorithm,
            content_length_bytes=payload.content_length_bytes,
            content_sha256_b64=payload.content_sha256_b64,
        )
        base = str(request.base_url).rstrip("/")
        return {
            "bucket": meta["bucket"],
            "object_key": meta["object_key"],
            "upload_url": f"{base}{settings.api_prefix}/cloud/backup/object/{payload.backup_id.strip()}",
            "direct_upload": True,
            "expires_in_seconds": 900,
            "signed_content_length_bytes": meta["signed_content_length_bytes"],
            "required_headers": {
                "Content-Type": "application/json",
                "X-LifeForm-Content-SHA256": meta["sha256_b64"],
            },
        }

    result = create_encrypted_backup_upload_url(
        settings=settings,
        user_id=user.user_id,
        backup_id=payload.backup_id,
        envelope_format=payload.envelope_format,
        cipher_algorithm=payload.cipher_algorithm,
        kdf_algorithm=payload.kdf_algorithm,
        content_length_bytes=payload.content_length_bytes,
        content_sha256_b64=payload.content_sha256_b64,
    )
    return {
        "bucket": result.bucket,
        "object_key": result.object_key,
        "upload_url": result.upload_url,
        "direct_upload": False,
        "expires_in_seconds": result.expires_in_seconds,
        "signed_content_length_bytes": result.signed_content_length_bytes,
        "required_headers": result.required_headers,
    }


@router.post("/backup/presign-download")
async def presign_encrypted_backup_download(
    payload: EncryptedBackupPresignDownloadRequest,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict:
    if settings.storage_provider == "dynamodb_encrypted_backup":
        table_name = settings.dynamodb_backup_table.strip()
        cleaned_id = payload.backup_id.strip()
        base = str(request.base_url).rstrip("/")
        return {
            "bucket": table_name,
            "object_key": f"backups/{user.user_id}/{cleaned_id}.lifeform-enc.json",
            "download_url": f"{base}{settings.api_prefix}/cloud/backup/object/{cleaned_id}",
            "direct_download": True,
            "expires_in_seconds": 900,
        }

    result = create_encrypted_backup_download_url(
        settings=settings,
        user_id=user.user_id,
        backup_id=payload.backup_id,
    )
    return {
        "bucket": result.bucket,
        "object_key": result.object_key,
        "download_url": result.download_url,
        "direct_download": False,
        "expires_in_seconds": result.expires_in_seconds,
    }


@router.put("/backup/object/{backup_id}")
async def upload_dynamodb_encrypted_backup_object(
    backup_id: str,
    request: Request,
    x_lifeform_content_sha256: str | None = Header(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict:
    raw = await request.body()
    return put_encrypted_backup_blob(
        settings=settings,
        user_id=user.user_id,
        backup_id=backup_id,
        raw_bytes=raw,
        expected_sha256_b64=x_lifeform_content_sha256,
    )


@router.get("/backup/object/{backup_id}")
async def download_dynamodb_encrypted_backup_object(
    backup_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> Response:
    envelope_json = get_encrypted_backup_blob(settings=settings, user_id=user.user_id, backup_id=backup_id)
    return Response(content=envelope_json, media_type="application/json")


@router.get("/backups")
async def list_my_encrypted_backups(
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict:
    if settings.storage_provider == "dynamodb_encrypted_backup":
        return {"items": list_dynamodb_encrypted_backups(settings=settings, user_id=user.user_id)}
    return {
        "items": list_user_encrypted_backups(settings=settings, user_id=user.user_id),
    }


@router.delete("/backups/{backup_id}")
async def delete_my_encrypted_backup(
    backup_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict:
    if settings.storage_provider == "dynamodb_encrypted_backup":
        return delete_dynamodb_encrypted_backup(settings=settings, user_id=user.user_id, backup_id=backup_id)
    return delete_user_encrypted_backup(
        settings=settings,
        user_id=user.user_id,
        backup_id=backup_id,
    )
