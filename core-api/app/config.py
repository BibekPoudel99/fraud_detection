
"""core-api settings: read from the environment, then from the repo-root .env."""

from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, ValidationError, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]

DEVELOPMENT_ORIGINS = (
    "http://localhost:5500",
    "http://127.0.0.1:5500",
    "http://localhost:8080",
    "http://127.0.0.1:8080",
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: Literal["dev", "prod"] = "dev"
    database_url: str
    redis_url: str
    session_secret_key: SecretStr = Field(min_length=32)
    inference_service_url: str
    internal_api_token: SecretStr = Field(min_length=32)
    session_idle_timeout_seconds: int = Field(default=1800, ge=60)
    session_cookie_secure: bool = False

    cors_allowed_origins: tuple[str, ...] = DEVELOPMENT_ORIGINS

    @model_validator(mode="after")
    def validate_security_settings(self):
        if self.env == "prod":
            if not self.session_cookie_secure:
                raise ValueError(
                    "SESSION_COOKIE_SECURE must be true when ENV=prod"
                )

            for origin in self.cors_allowed_origins:
                parsed = urlsplit(origin)
                if parsed.hostname in {"localhost", "127.0.0.1", "::1"}:
                    raise ValueError(
                        "CORS_ALLOWED_ORIGINS must not contain localhost "
                        "origins when ENV=prod"
                    )

        for origin in self.cors_allowed_origins:
            parsed = urlsplit(origin)
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.netloc
                or parsed.path
                or parsed.query
                or parsed.fragment
                or origin != f"{parsed.scheme}://{parsed.netloc}"
            ):
                raise ValueError(
                    "CORS_ALLOWED_ORIGINS entries must be exact origins "
                    "such as http://localhost:5500"
                )

        return self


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
