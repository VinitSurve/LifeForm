"""AWS S3 encrypted backup & CloudFront anatomy asset adapters.

SECURITY BOUNDARIES:
- Medical backups MUST be encrypted client-side before upload (LIFEFORM_ENCRYPTED_BACKUP_V1).
- Keys and passphrases NEVER leave user devices and are never accepted or stored by this adapter.
- S3 backup keys are strictly scoped to backups/{safe_user_id}/... to prevent cross-tenant access.
- Every upload presign enforces a maximum object size (25 MiB), required SHA-256 checksum binding,
  strictly bounded TTL (60-900s), Content-Type=application/json, and SSE-S3/SSE-KMS headers.
"""

from __future__ import annotations

import base64
import binascii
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
MAX_ENCRYPTED_BACKUP_BYTES = 25 * 1024 * 1024  # 25 MiB cap per backup bundle
MIN_PRESIGN_EXPIRY_SECONDS = 60
MAX_PRESIGN_EXPIRY_SECONDS = 900


@dataclass(frozen=True)
class PresignedUrlResult:
    object_key: str
    upload_url: str
    expires_in_seconds: int
    signed_content_length_bytes: int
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


def validate_sha256_b64(checksum_b64: str) -> str:
    cleaned = checksum_b64.strip()
    try:
        raw = base64.b64decode(cleaned, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise LifeFormError(400, "VALIDATION_ERROR", "content_sha256_b64 must be valid base64.") from exc
    if len(raw) != 32:
        raise LifeFormError(400, "VALIDATION_ERROR", "content_sha256_b64 must decode to a 32-byte SHA-256 digest.")
    return base64.b64encode(raw).decode("ascii")


def validate_presign_ttl(expires_in_seconds: int) -> int:
    if expires_in_seconds < MIN_PRESIGN_EXPIRY_SECONDS or expires_in_seconds > MAX_PRESIGN_EXPIRY_SECONDS:
        raise LifeFormError(
            400,
            "VALIDATION_ERROR",
            f"Presigned URL expiry must be between {MIN_PRESIGN_EXPIRY_SECONDS} and {MAX_PRESIGN_EXPIRY_SECONDS} seconds.",
        )
    return expires_in_seconds


def create_encrypted_backup_upload_url(
    settings: Settings,
    user_id: str,
    backup_id: str,
    envelope_format: str,
    cipher_algorithm: str,
    kdf_algorithm: str,
    content_length_bytes: int,
    content_sha256_b64: str,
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
    if content_length_bytes < 1 or content_length_bytes > MAX_ENCRYPTED_BACKUP_BYTES:
        raise LifeFormError(
            400,
            "VALIDATION_ERROR",
            f"Encrypted backup size must be between 1 and {MAX_ENCRYPTED_BACKUP_BYTES} bytes.",
        )
    canonical_sha256 = validate_sha256_b64(content_sha256_b64)
    ttl = validate_presign_ttl(expires_in_seconds)
    object_key = build_user_backup_key(user_id, backup_id)

    client = s3_client or _get_s3_client(settings.aws_region)
    params: dict[str, Any] = {
        "Bucket": settings.s3_backup_bucket,
        "Key": object_key,
        "ContentType": "application/json",
        "ContentLength": content_length_bytes,
        "ChecksumSHA256": canonical_sha256,
    }
    required_headers = {
        "Content-Type": "application/json",
        "x-amz-checksum-sha256": canonical_sha256,
    }

    if settings.s3_backup_kms_key_id.strip():
        params["ServerSideEncryption"] = "aws:kms"
        params["SSEKMSKeyId"] = settings.s3_backup_kms_key_id.strip()
        required_headers["x-amz-server-side-encryption"] = "aws:kms"
        required_headers["x-amz-server-side-encryption-aws-kms-key-id"] = settings.s3_backup_kms_key_id.strip()
    else:
        params["ServerSideEncryption"] = "AES256"
        required_headers["x-amz-server-side-encryption"] = "AES256"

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
        signed_content_length_bytes=content_length_bytes,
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

    ttl = validate_presign_ttl(expires_in_seconds)
    object_key = build_user_backup_key(user_id, backup_id)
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


def list_user_encrypted_backups(
    settings: Settings,
    user_id: str,
    s3_client: Any | None = None,
) -> list[dict[str, Any]]:
    if not settings.aws_backup_configured:
        raise LifeFormError(
            503,
            "AWS_STORAGE_NOT_CONFIGURED",
            "AWS S3 encrypted backup storage is not configured in this environment.",
        )

    safe_user = sanitize_user_prefix(user_id)
    prefix = f"backups/{safe_user}/"
    client = s3_client or _get_s3_client(settings.aws_region)

    try:
        resp = client.list_objects_v2(
            Bucket=settings.s3_backup_bucket,
            Prefix=prefix,
            MaxKeys=100,
        )
    except (BotoCoreError, ClientError) as exc:
        raise LifeFormError(
            502,
            "AWS_STORAGE_ERROR",
            f"Failed to list encrypted backups ({type(exc).__name__}).",
        ) from exc

    backups: list[dict[str, Any]] = []
    for item in resp.get("Contents", []):
        key = str(item.get("Key", ""))
        if not key.startswith(prefix) or not key.endswith(".lifeform-enc.json"):
            continue
        backup_id = key[len(prefix) : -len(".lifeform-enc.json")]
        last_mod = item.get("LastModified")
        backups.append(
            {
                "backup_id": backup_id,
                "object_key": key,
                "size_bytes": int(item.get("Size", 0) or 0),
                "last_modified": last_mod.isoformat() if hasattr(last_mod, "isoformat") else str(last_mod or ""),
                "etag": str(item.get("ETag", "")).strip('"'),
            }
        )
    return backups


def delete_user_encrypted_backup(
    settings: Settings,
    user_id: str,
    backup_id: str,
    s3_client: Any | None = None,
) -> dict[str, Any]:
    if not settings.aws_backup_configured:
        raise LifeFormError(
            503,
            "AWS_STORAGE_NOT_CONFIGURED",
            "AWS S3 encrypted backup storage is not configured in this environment.",
        )

    object_key = build_user_backup_key(user_id, backup_id)
    client = s3_client or _get_s3_client(settings.aws_region)

    try:
        client.delete_object(Bucket=settings.s3_backup_bucket, Key=object_key)
    except (BotoCoreError, ClientError) as exc:
        raise LifeFormError(
            502,
            "AWS_STORAGE_ERROR",
            f"Failed to delete encrypted backup ({type(exc).__name__}).",
        ) from exc

    return {
        "deleted": True,
        "backup_id": backup_id.strip(),
        "object_key": object_key,
    }


def resolve_anatomy_asset_base_url(settings: Settings) -> dict[str, str]:
    domain = settings.cloudfront_anatomy_domain.strip().removeprefix("https://").removeprefix("http://").strip("/")
    if domain:
        return {
            "delivery_mode": "cloudfront_oac",
            "base_url": f"https://{domain}",
            "manifest_url": f"https://{domain}/anatomy/manifest.json",
            "anatomy_prefix": "/anatomy",
        }
    if settings.s3_anatomy_bucket.strip():
        bucket = quote(settings.s3_anatomy_bucket.strip(), safe="")
        origin = f"https://{bucket}.s3.{settings.aws_region}.amazonaws.com"
        return {
            "delivery_mode": "s3_direct_fallback",
            "base_url": origin,
            "manifest_url": f"{origin}/anatomy/manifest.json",
            "anatomy_prefix": "/anatomy",
        }
    return {
        "delivery_mode": "local_bundled",
        "base_url": "/anatomy",
        "manifest_url": "/anatomy/manifest.json",
        "anatomy_prefix": "/anatomy",
    }
