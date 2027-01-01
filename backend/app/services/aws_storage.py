"""AWS S3 encrypted backup & CloudFront anatomy asset adapters.

SECURITY BOUNDARIES:
- Medical backups MUST be encrypted client-side before upload (LIFEFORM_ENCRYPTED_BACKUP_V1).
- Keys and passphrases NEVER leave user devices and are never accepted or stored by this adapter.
- S3 backup keys are strictly scoped to backups/{safe_user_id}/... to prevent cross-tenant access.
- Server-side encryption (SSE-S3 AES256 or SSE-KMS) is additionally enforced on every upload presign.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any
from urllib.parse import quote

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import Settings
from app.core.errors import LifeFormError

SAFE_USER_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
SAFE_BACKUP_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
SUPPORTED_ENVELOPE_FORMAT = "LIFEFORM_ENCRYPTED_BACKUP_V1"


@dataclass(frozen=True)
class PresignedUrlResult:
    object_key: str
    upload_url: str
    expires_in_seconds: int
    required_headers: dict[str, str]
    bucket: str


@dataclass(frozen=True)
class PresignedDownloadResult:
    object_key: str
    download_url: str
    expires_in_seconds: int
    bucket: str


def _boto_config(region: str) -> Config:
    return Config(
        region_name=region,
        signature_version="s3v4",
        retries={"max_attempts": 3, "mode": "standard"},
        connect_timeout=5,
        read_timeout=10,
    )


@lru_cache(maxsize=4)
def _get_s3_client(region: str):
    return boto3.client("s3", config=_boto_config(region))


def sanitize_user_prefix(user_id: str) -> str:
    cleaned = user_id.strip()
    if not SAFE_USER_ID_RE.match(cleaned) or ".." in cleaned or "/" in cleaned:
        raise LifeFormError(400, "VALIDATION_ERROR", "Invalid authenticated user identifier for backup scope.")
    return cleaned


def build_user_backup_key(user_id: str, backup_id: str) -> str:
    safe_user = sanitize_user_prefix(user_id)
    cleaned_id = backup_id.strip()
    if not SAFE_BACKUP_ID_RE.match(cleaned_id):
        raise LifeFormError(
            400,
            "VALIDATION_ERROR",
            "backup_id must be 8-64 alphanumeric, underscore, or hyphen characters.",
        )
    return f"backups/{safe_user}/{cleaned_id}.lifeform-enc.json"


def verify_encrypted_envelope_declaration(
    envelope_format: str,
    cipher_algorithm: str,
    kdf_algorithm: str,
) -> None:
    """Enforce client-side encryption contract before generating any S3 upload URL."""
    if envelope_format != SUPPORTED_ENVELOPE_FORMAT:
        raise LifeFormError(
            400,
            "ENCRYPTION_REQUIRED",
            f"Plaintext uploads are prohibited. Expected client-encrypted format {SUPPORTED_ENVELOPE_FORMAT}.",
        )
    if cipher_algorithm != "AES-256-GCM":
        raise LifeFormError(400, "ENCRYPTION_REQUIRED", "Client-side cipher must be AES-256-GCM.")
    if not kdf_algorithm.startswith("PBKDF2-SHA256"):
        raise LifeFormError(400, "ENCRYPTION_REQUIRED", "Client-side KDF must use PBKDF2-SHA256.")


def create_encrypted_backup_upload_url(
    settings: Settings,
    user_id: str,
    backup_id: str,
    envelope_format: str,
    cipher_algorithm: str,
    kdf_algorithm: str,
    content_sha256_b64: str | None = None,
    expires_in_seconds: int = 300,
    s3_client: Any | None = None,
) -> PresignedUrlResult:
    if not settings.aws_backup_configured:
        raise LifeFormError(
            503,
            "AWS_STORAGE_NOT_CONFIGURED",
            "AWS S3 encrypted backup storage is not configured in this environment.",
        )

    verify_encrypted_envelope_declaration(envelope_format, cipher_algorithm, kdf_algorithm)
    object_key = build_user_backup_key(user_id, backup_id)
    ttl = max(60, min(expires_in_seconds, 900))

    client = s3_client or _get_s3_client(settings.aws_region)
    params: dict[str, Any] = {
        "Bucket": settings.s3_backup_bucket,
        "Key": object_key,
        "ContentType": "application/json",
    }
    required_headers = {"Content-Type": "application/json"}

    if settings.s3_backup_kms_key_id.strip():
        params["ServerSideEncryption"] = "aws:kms"
        params["SSEKMSKeyId"] = settings.s3_backup_kms_key_id.strip()
        required_headers["x-amz-server-side-encryption"] = "aws:kms"
        required_headers["x-amz-server-side-encryption-aws-kms-key-id"] = settings.s3_backup_kms_key_id.strip()
    else:
        params["ServerSideEncryption"] = "AES256"
        required_headers["x-amz-server-side-encryption"] = "AES256"

    if content_sha256_b64:
        params["ChecksumSHA256"] = content_sha256_b64
        required_headers["x-amz-checksum-sha256"] = content_sha256_b64

    try:
        url = client.generate_presigned_url(
            ClientMethod="put_object",
            Params=params,
            ExpiresIn=ttl,
        )
    except (BotoCoreError, ClientError) as exc:
        raise LifeFormError(
            502,
            "AWS_STORAGE_ERROR",
            f"Failed to generate encrypted backup upload URL ({type(exc).__name__}).",
        ) from exc

    return PresignedUrlResult(
        object_key=object_key,
        upload_url=url,
        expires_in_seconds=ttl,
        required_headers=required_headers,
        bucket=settings.s3_backup_bucket,
    )


def create_encrypted_backup_download_url(
    settings: Settings,
    user_id: str,
    backup_id: str,
    expires_in_seconds: int = 300,
    s3_client: Any | None = None,
) -> PresignedDownloadResult:
    if not settings.aws_backup_configured:
        raise LifeFormError(
            503,
            "AWS_STORAGE_NOT_CONFIGURED",
            "AWS S3 encrypted backup storage is not configured in this environment.",
        )

    object_key = build_user_backup_key(user_id, backup_id)
    ttl = max(60, min(expires_in_seconds, 900))
    client = s3_client or _get_s3_client(settings.aws_region)

    try:
        url = client.generate_presigned_url(
            ClientMethod="get_object",
            Params={"Bucket": settings.s3_backup_bucket, "Key": object_key},
            ExpiresIn=ttl,
        )
    except (BotoCoreError, ClientError) as exc:
        raise LifeFormError(
            502,
            "AWS_STORAGE_ERROR",
            f"Failed to generate encrypted backup download URL ({type(exc).__name__}).",
        ) from exc

    return PresignedDownloadResult(
        object_key=object_key,
        download_url=url,
        expires_in_seconds=ttl,
        bucket=settings.s3_backup_bucket,
    )


def resolve_anatomy_asset_base_url(settings: Settings) -> dict[str, str]:
    domain = settings.cloudfront_anatomy_domain.strip().removeprefix("https://").removeprefix("http://").strip("/")
    if domain:
        return {
            "delivery_mode": "cloudfront_oac",
            "base_url": f"https://{domain}",
        }
    if settings.s3_anatomy_bucket.strip():
        bucket = quote(settings.s3_anatomy_bucket.strip(), safe="")
        return {
            "delivery_mode": "s3_direct_fallback",
            "base_url": f"https://{bucket}.s3.{settings.aws_region}.amazonaws.com",
        }
    return {
        "delivery_mode": "local_bundled",
        "base_url": "/anatomy",
    }
