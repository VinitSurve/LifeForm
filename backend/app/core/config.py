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
    supabase_url: str = "https://fqbsbqvtfnvjlaaexibr.supabase.co"
    supabase_jwks_url: str = "https://fqbsbqvtfnvjlaaexibr.supabase.co/auth/v1/.well-known/jwks.json"
    require_auth: bool = True
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    ai_provider: str = "local_grounded"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "medgemma:2b"
    ocr_engine: str = "tesseract"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def repo_root(self) -> Path:
        return Path(__file__).resolve().parents[3]


@lru_cache
def get_settings() -> Settings:
    return Settings()
