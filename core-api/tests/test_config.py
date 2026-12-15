
import pytest
from pydantic import ValidationError

from app.config import Settings


def make_settings(**overrides):
    values = {
        "env": "dev",
        "database_url": "postgresql+asyncpg://test:test@localhost:5432/fraud_test",
        "redis_url": "redis://localhost:6379/0",
        "session_secret_key": "s" * 48,
        "inference_service_url": "http://localhost:8001",
        "internal_api_token": "t" * 48,
        "session_cookie_secure": False,
    }
    values.update(overrides)
    return Settings(**values)


def test_development_allows_insecure_cookie():
    settings = make_settings(env="dev", session_cookie_secure=False)

    assert settings.env == "dev"
    assert settings.session_cookie_secure is False


def test_development_allows_secure_cookie():
    settings = make_settings(env="dev", session_cookie_secure=True)

    assert settings.env == "dev"
    assert settings.session_cookie_secure is True


def test_production_requires_secure_cookie():
    settings = make_settings(
        env="prod",
        session_cookie_secure=True,
        cors_allowed_origins=("https://frontend.example.com",),
    )

    assert settings.env == "prod"
    assert settings.session_cookie_secure is True


def test_production_rejects_insecure_cookie():
    with pytest.raises(ValidationError) as exc_info:
        make_settings(
            env="prod",
            session_cookie_secure=False,
            cors_allowed_origins=("https://frontend.example.com",),
        )

    assert "SESSION_COOKIE_SECURE must be true when ENV=prod" in str(
        exc_info.value
    )


def test_production_rejects_localhost_origins():
    with pytest.raises(ValidationError) as exc_info:
        make_settings(
            env="prod",
            session_cookie_secure=True,
        )

    assert "must not contain localhost origins" in str(exc_info.value)


def test_development_origins_are_configured():
    settings = make_settings()

    assert "http://localhost:5500" in settings.cors_allowed_origins
    assert "http://localhost:8080" in settings.cors_allowed_origins


def test_rejects_origin_with_path():
    with pytest.raises(ValidationError) as exc_info:
        make_settings(
            cors_allowed_origins=("http://localhost:5500/dashboard",)
        )

    assert "exact origins" in str(exc_info.value)
