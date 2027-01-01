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
    auth_provider: str = "supabase"  # "supabase" | "cognito" | "dual"
    supabase_url: str = "https://fqbsbqvtfnvjlaaexibr.supabase.co"
    supabase_jwks_url: str = "https://fqbsbqvtfnvjlaaexibr.supabase.co/auth/v1/.well-known/jwks.json"
    cognito_region: str = "ap-south-1"
    cognito_user_pool_id: str = ""
    cognito_app_client_id: str = ""
    cognito_jwks_url: str = ""
    require_auth: bool = True
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    ai_provider: str = "local_grounded"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "medgemma:2b"
    ocr_engine: str = "tesseract"
    aws_region: str = "ap-south-1"
    storage_provider: str = "local_only"  # "local_only" | "s3_encrypted_backup"
    s3_backup_bucket: str = ""
    s3_backup_kms_key_id: str = ""
    s3_anatomy_bucket: str = ""
    cloudfront_anatomy_domain: str = ""
    database_url: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def repo_root(self) -> Path:
        return Path(__file__).resolve().parents[3]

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
    def aws_backup_configured(self) -> bool:
        return self.storage_provider == "s3_encrypted_backup" and bool(self.s3_backup_bucket.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()
