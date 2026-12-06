"""core-api settings: read from the environment, then from the repo-root .env (README 5.15).

No secret has a default. A missing or invalid required value stops startup with a message that
names the environment variable.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

# core-api/app/config.py -> parents[2] is the repo root, where .env lives.
REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    env: Literal["dev", "prod"] = "dev"
    database_url: str  # postgresql+asyncpg://user:password@host:5432/dbname
    redis_url: str
    session_secret_key: SecretStr = Field(min_length=32)
    inference_service_url: str
    internal_api_token: SecretStr = Field(min_length=32)  # shared with workers and inference-service
    session_idle_timeout_seconds: int = Field(default=1800, ge=60)
    session_cookie_secure: bool = False  # True behind HTTPS


@lru_cache
def get_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as exc:
        lines = []
        for err in exc.errors():
            name = str(err["loc"][0]).upper() if err["loc"] else "SETTINGS"
            lines.append(f"  {name}: {err['msg']}")
        raise SystemExit(
            "core-api cannot start: fix these settings (see .env.example):\n"
            + "\n".join(lines)
            + "\nTip: python -c \"import secrets; print(secrets.token_urlsafe(48))\" "
            "makes a SESSION_SECRET_KEY."
        ) from None
