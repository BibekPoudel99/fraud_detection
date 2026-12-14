import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    internal_api_token: str
    model_artifact_path: str
    model_version: str
    review_threshold: float
    high_risk_threshold: float


def load_settings() -> Settings:
    token = os.getenv("INTERNAL_API_TOKEN", "").strip()
    if len(token) < 32:
        raise ValueError("INTERNAL_API_TOKEN must contain at least 32 characters")

    artifact_path = os.getenv(
        "MODEL_ARTIFACT_PATH",
        "models/random_forest_v1.0.0.joblib",
    )

    model_version = os.getenv(
        "MODEL_VERSION",
        "random-forest-v1.0.0",
    )

    try:
        review = float(os.environ["REVIEW_THRESHOLD"])
        high_risk = float(os.environ["HIGH_RISK_THRESHOLD"])
    except (KeyError, ValueError) as exc:
        raise ValueError(
            "Set REVIEW_THRESHOLD and HIGH_RISK_THRESHOLD to numeric values"
        ) from exc

    if not (0.0 <= review < high_risk <= 1.0):
        raise ValueError(
            "Thresholds must satisfy 0 <= REVIEW_THRESHOLD "
            "< HIGH_RISK_THRESHOLD <= 1"
        )

    return Settings(
        internal_api_token=token,
        model_artifact_path=artifact_path,
        model_version=model_version,
        review_threshold=review,
        high_risk_threshold=high_risk,
    )