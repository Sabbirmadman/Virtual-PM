"""Application configuration, loaded from environment / .env (pydantic-settings)."""
from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # Database
    database_url: str = "postgresql+asyncpg://vpm:vpm@localhost:5432/virtual_pm"

    # Redis / SAQ
    redis_url: str = "redis://localhost:6379/0"

    # LLM defaults (a project may override provider/model/credentials in its config)
    llm_provider: str = "openai"  # openai | anthropic
    llm_model: str = "gpt-5-mini"
    openai_api_key: str | None = None
    anthropic_api_key: str | None = None

    # Embeddings (BGE-M3 served over HTTP)
    embeddings_url: str = "http://localhost:8081"
    embeddings_dim: int = 1024

    # App
    app_env: str = "dev"
    log_level: str = "INFO"
    default_canonical_lang: str = "en"

    # Where uploaded source files are stored (shared volume between api + worker in Docker).
    uploads_dir: str = "uploads"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
