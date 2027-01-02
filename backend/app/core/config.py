"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "LIFEFORM API"
    api_prefix: str = "/api/v1"
    auth_provider: str = "cognito"
    cognito_region: str = "ap-south-1"
    cognito_user_pool_id: str = ""
    cognito_app_client_id: str = ""
    cognito_jwks_url: str = ""
    cognito_required_scopes: str = "openid|aws.cognito.signin.user.admin"
    require_auth: bool = True
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    ai_provider: str = "local_grounded"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "medgemma:2b"
    ocr_engine: str = "tesseract"
    aws_region: str = "ap-south-1"
    storage_provider: str = "s3_encrypted_backup"
    s3_backup_bucket: str = ""
    s3_backup_kms_key_id: str = ""
    s3_anatomy_bucket: str = ""
    cloudfront_anatomy_domain: str = ""
    db_backend: str = "auto"
    dynamodb_account_table: str = ""
    dynamodb_backup_table: str = ""
    backup_audit_lambda_name: str = ""
    database_url: str = ""
    db_pool_min_size: int = 1
    db_pool_max_size: int = 5
    rate_limit_enabled: bool = True
    rate_limit_default_rpm: int = 120
    rate_limit_sensitive_rpm: int = 30

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def repo_root(self) -> Path:
        root = Path(__file__).resolve().parents[3]
        if (root / "packages").exists() or (root / "assets").exists():
            return root
        lambda_root = Path(__file__).resolve().parents[2]
        if (lambda_root / "packages").exists() or (lambda_root / "assets").exists():
            return lambda_root
        return root

    @property
    def resolved_cognito_issuer(self) -> str:
        if not self.cognito_user_pool_id:
            return ""
        return f"https://cognito-idp.{self.cognito_region}.amazonaws.com/{self.cognito_user_pool_id}"

    @property
    def resolved_cognito_jwks_url(self) -> str:
        if self.cognito_jwks_url:
            return self.cognito_jwks_url
        issuer = self.resolved_cognito_issuer
        return f"{issuer}/.well-known/jwks.json" if issuer else ""

    @property
    def resolved_db_backend(self) -> str:
        mode = self.db_backend.strip().lower()
        if mode == "postgres" or (mode == "auto" and bool(self.database_url.strip())):
            return "postgres" if self.database_url.strip() else "none"
        if mode == "dynamodb" or (mode == "auto" and bool(self.dynamodb_account_table.strip())):
            return "dynamodb" if self.dynamodb_account_table.strip() else "none"
        return "none"

    @property
    def aws_backup_configured(self) -> bool:
        if self.storage_provider == "dynamodb_encrypted_backup":
            return bool(self.dynamodb_backup_table.strip())
        return self.storage_provider == "s3_encrypted_backup" and bool(self.s3_backup_bucket.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()
