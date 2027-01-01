"""Cloud migration readiness, RDS health, and client-encrypted S3 backup endpoints."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import Settings, get_settings
from app.core.database import check_database_health
from app.services.aws_storage import (
    create_encrypted_backup_download_url,
    create_encrypted_backup_upload_url,
    resolve_anatomy_asset_base_url,
)

router = APIRouter(prefix="/cloud", tags=["cloud"])


class EncryptedBackupPresignUploadRequest(BaseModel):
    backup_id: str = Field(..., min_length=8, max_length=64)
    envelope_format: str = Field(..., description="Must be LIFEFORM_ENCRYPTED_BACKUP_V1")
    cipher_algorithm: str = Field(..., description="Must be AES-256-GCM")
    kdf_algorithm: str = Field(..., description="Must start with PBKDF2-SHA256")
    content_sha256_b64: str | None = Field(default=None, max_length=128)


class EncryptedBackupPresignDownloadRequest(BaseModel):
    backup_id: str = Field(..., min_length=8, max_length=64)


@router.get("/status")
async def get_cloud_readiness_status(settings: Settings = Depends(get_settings)) -> dict:
    db_status = check_database_health(settings)
    anatomy_delivery = resolve_anatomy_asset_base_url(settings)
    return {
        "auth_provider": settings.auth_provider,
        "cognito_configured": bool(settings.cognito_user_pool_id and settings.cognito_app_client_id),
        "storage_provider": settings.storage_provider,
        "s3_backup_configured": settings.aws_backup_configured,
        "aws_region": settings.aws_region,
        "anatomy_delivery": anatomy_delivery,
        "database": {
            "configured": db_status.configured,
            "reachable": db_status.reachable,
            "dialect": db_status.dialect,
            "host": db_status.host_redacted,
            "detail": db_status.detail,
        },
        "local_first_policy": "Plaintext medical uploads prohibited; client-side encryption required for backups.",
    }


@router.post("/backup/presign-upload")
async def presign_encrypted_backup_upload(
    payload: EncryptedBackupPresignUploadRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict:
    result = create_encrypted_backup_upload_url(
        settings=settings,
        user_id=user.user_id,
        backup_id=payload.backup_id,
        envelope_format=payload.envelope_format,
        cipher_algorithm=payload.cipher_algorithm,
        kdf_algorithm=payload.kdf_algorithm,
        content_sha256_b64=payload.content_sha256_b64,
    )
    return {
        "bucket": result.bucket,
        "object_key": result.object_key,
        "upload_url": result.upload_url,
        "expires_in_seconds": result.expires_in_seconds,
        "required_headers": result.required_headers,
    }


@router.post("/backup/presign-download")
async def presign_encrypted_backup_download(
    payload: EncryptedBackupPresignDownloadRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict:
    result = create_encrypted_backup_download_url(
        settings=settings,
        user_id=user.user_id,
        backup_id=payload.backup_id,
    )
    return {
        "bucket": result.bucket,
        "object_key": result.object_key,
        "download_url": result.download_url,
        "expires_in_seconds": result.expires_in_seconds,
    }
