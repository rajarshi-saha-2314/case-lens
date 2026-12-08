"""Application settings loaded from environment variables (and an optional .env file)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent
DATA_DIR = REPO_ROOT / "data"


def normalise_db_url(url: str) -> str:
    """Accept plain `postgres://` / Neon-style URLs and convert them for SQLAlchemy + asyncpg.

    asyncpg does not understand libpq's `sslmode` / `channel_binding` query params, so
    `sslmode=require` becomes `ssl=require` and `channel_binding` is dropped.
    """
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://") :]
    parts = urlsplit(url)
    query = []
    for key, value in parse_qsl(parts.query):
        if key == "sslmode":
            query.append(("ssl", value))
        elif key == "channel_binding":
            continue
        else:
            query.append((key, value))
    return urlunsplit(parts._replace(query=urlencode(query)))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(REPO_ROOT / ".env"), ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    database_url: str = "postgresql+asyncpg://caselens:caselens@localhost:5432/caselens"

    jwt_secret: str = "dev-only-insecure-secret-change-me"
    jwt_expire_minutes: int = 480
    analyst_password: str = "analyst-dev-password"
    viewer_password: str = "viewer-dev-password"

    llm_provider: str = "fake"
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    azure_openai_endpoint: str = ""
    azure_openai_api_key: str = ""
    azure_openai_deployment: str = ""
    azure_openai_api_version: str = "2024-10-21"

    rerun_enabled: bool = True
    rerun_rate_limit_per_hour: int = 5
    agent_max_steps: int = 6
    agent_max_context_tokens: int = 4500  # Groq free tier: 8k tokens/minute for gpt-oss-120b

    embedding_model: str = "BAAI/bge-small-en-v1.5"
    fastembed_cache_path: str = ".fastembed_cache"

    cors_origins: str = "http://localhost:5173"
    log_level: str = "INFO"

    @field_validator("database_url")
    @classmethod
    def _normalise_db_url(cls, v: str) -> str:
        return normalise_db_url(v)

    @field_validator("jwt_secret")
    @classmethod
    def _require_strong_jwt_secret(cls, v: str) -> str:
        # Fail at startup (and so at deploy time) instead of returning 500s on login.
        if len(v.strip()) < 16:
            raise ValueError("JWT_SECRET must be set to a random string of at least 16 characters")
        return v.strip()

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
