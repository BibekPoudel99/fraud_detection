"""Settings for inference-service (pydantic-settings, same pattern as core-api).

Only two values are needed. The service has no database and no Redis, so it is
deliberately given no DATABASE_URL / REDIS_URL / session secret.
"""

from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # extra="ignore": on a developer machine the repo-root .env also holds core-api's
    # variables, which this service must simply not care about.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Shared secret for POST /predict (API_CONTRACT section 13, D-6). Required: the
    # service refuses to start without it, so it can never run unauthenticated by accident.
    internal_api_token: SecretStr = Field(min_length=16)

    # Which artifact to serve. Relative paths resolve against the working directory
    # (repo root on a developer machine); compose sets /srv/models/<file> in the container.
    model_artifact_path: Path = Path("models/xgb-0001.joblib")