from pathlib import Path
from typing import Any

import joblib


EXPECTED_FEATURE_NAMES = [
    "type_is_transfer",
    "log_amount",
    "log_orig_balance_before",
    "amount_to_orig_balance",
    "orig_balance_zero",
    "orig_drained",
    "orig_balance_error",
    "dest_balance_error",
    "dest_old_balance_zero",
    "dest_new_balance_zero",
    "dest_inbound_transfer_count_24h",
    "dest_has_prior_inbound_transfer",
]

EXPECTED_FEATURE_SCHEMA_VERSION = "1.0.0"


class ModelLoadError(RuntimeError):
    """Raised when a model artifact is missing or incompatible."""


def load_model_artifact(path: str) -> dict[str, Any]:
    artifact_path = Path(path)

    if not artifact_path.is_file():
        raise ModelLoadError(
            f"Model artifact does not exist: {artifact_path}"
        )

    try:
        artifact = joblib.load(artifact_path)
    except Exception as exc:
        raise ModelLoadError("Could not load model artifact") from exc

    if not isinstance(artifact, dict):
        raise ModelLoadError("Model artifact must contain a dictionary")

    model = artifact.get("model")
    if model is None or not callable(
        getattr(model, "predict_proba", None)
    ):
        raise ModelLoadError(
            "Artifact model must implement predict_proba()"
        )

    feature_names = artifact.get("feature_names")
    if feature_names != EXPECTED_FEATURE_NAMES:
        raise ModelLoadError(
            "Artifact feature names do not match feature-schema-1.0.0"
        )

    schema_version = artifact.get("feature_schema_version")
    if schema_version != EXPECTED_FEATURE_SCHEMA_VERSION:
        raise ModelLoadError(
            f"Unsupported feature schema version: {schema_version}"
        )

    threshold = artifact.get("threshold")
    if (
        not isinstance(threshold, (int, float))
        or not 0.0 <= float(threshold) <= 1.0
    ):
        raise ModelLoadError("Artifact threshold is missing or invalid")

    scaler = artifact.get("scaler")

    if scaler is not None and not callable(
        getattr(scaler, "transform", None)
    ):
        raise ModelLoadError("Artifact scaler must implement transform()")

    classes = getattr(model, "classes_", None)
    if classes is None or 1 not in classes:
        raise ModelLoadError(
            "Model must expose class 1 for fraud probability extraction"
        )

    return {
        "model": model,
        "scaler": scaler,
        "feature_names": feature_names,
        "feature_schema_version": schema_version,
        "training_threshold": float(threshold),
    }