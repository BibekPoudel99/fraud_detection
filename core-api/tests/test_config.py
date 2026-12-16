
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


def test_session_idle_timeout_defaults_to_1800():
    settings = make_settings()

    assert settings.session_idle_timeout_seconds == 1800


def test_session_idle_timeout_accepts_minimum_value():
    settings = make_settings(session_idle_timeout_seconds=60)

    assert settings.session_idle_timeout_seconds == 60


def test_session_idle_timeout_rejects_values_below_minimum():
    with pytest.raises(ValidationError):
        make_settings(session_idle_timeout_seconds=59)


def test_session_idle_timeout_rejects_zero():
    with pytest.raises(ValidationError):
        make_settings(session_idle_timeout_seconds=0)




def test_session_settings_load_from_environment(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@localhost:5432/fraud_test")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setenv("SESSION_SECRET_KEY", "s" * 48)
    monkeypatch.setenv("INFERENCE_SERVICE_URL", "http://localhost:8001")
    monkeypatch.setenv("INTERNAL_API_TOKEN", "t" * 48)
    monkeypatch.setenv("SESSION_IDLE_TIMEOUT_SECONDS", "900")
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "true")
    monkeypatch.setenv("ENV", "dev")

    settings = Settings(_env_file=None)

    assert settings.session_idle_timeout_seconds == 900
    assert settings.session_cookie_secure is True


def test_session_settings_reject_invalid_environment_timeout(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@localhost:5432/fraud_test")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setenv("SESSION_SECRET_KEY", "s" * 48)
    monkeypatch.setenv("INFERENCE_SERVICE_URL", "http://localhost:8001")
    monkeypatch.setenv("INTERNAL_API_TOKEN", "t" * 48)
    monkeypatch.setenv("SESSION_IDLE_TIMEOUT_SECONDS", "30")
    monkeypatch.setenv("ENV", "dev")

    with pytest.raises(ValidationError):
        Settings(_env_file=None)
