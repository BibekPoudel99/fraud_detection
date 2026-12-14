
import joblib
import pytest

from app.model_loader import (
    ModelLoadError,
    load_model_artifact,
    EXPECTED_FEATURE_NAMES,
)
from pathlib import Path


MODEL_PATH = str(
    Path(__file__).resolve().parents[2]
    / "models"
    / "random_forest_v1.0.0.joblib"
)

def test_loads_valid_random_forest_artifact():
    artifact = load_model_artifact(MODEL_PATH)

    assert artifact["feature_schema_version"] == "1.0.0"
    assert artifact["feature_names"] == EXPECTED_FEATURE_NAMES
    assert artifact["training_threshold"] == pytest.approx(
        0.7199605876769428
    )
    assert artifact["model"] is not None
    assert artifact["scaler"] is None


def test_rejects_missing_artifact():
    with pytest.raises(ModelLoadError, match="does not exist"):
        load_model_artifact("models/does_not_exist.joblib")


def test_rejects_incompatible_feature_schema(tmp_path):
    original = joblib.load(MODEL_PATH)
    original["feature_schema_version"] = "9.9.9"

    bad_path = tmp_path / "bad_schema.joblib"
    joblib.dump(original, bad_path)

    with pytest.raises(ModelLoadError, match="Unsupported feature schema"):
        load_model_artifact(str(bad_path))


def test_rejects_artifact_without_predict_proba(tmp_path):
    bad_path = tmp_path / "invalid_model.joblib"

    joblib.dump(
        {
            "model": {"not": "a model"},
            "feature_names": EXPECTED_FEATURE_NAMES,
            "feature_schema_version": "1.0.0",
            "threshold": 0.5,
        },
        bad_path,
    )

    with pytest.raises(ModelLoadError, match="predict_proba"):
        load_model_artifact(str(bad_path))

def test_deployed_artifact_has_exact_feature_count():
    artifact = load_model_artifact(MODEL_PATH)

    assert len(artifact["feature_names"]) == 12
    assert len(set(artifact["feature_names"])) == 12


def test_deployed_artifact_training_threshold_is_valid():
    artifact = load_model_artifact(MODEL_PATH)

    assert 0.0 <= artifact["training_threshold"] <= 1.0


def test_deployed_artifact_sha256_matches_manifest():
    import hashlib
    from pathlib import Path

    expected_sha256 = (
        "f3cf59940a5827823008d2f8ab8300c97e9e8c06704e3ad522a680a9ce0b779d"
    )

    artifact_path = Path(MODEL_PATH)
    actual_sha256 = hashlib.sha256(artifact_path.read_bytes()).hexdigest()

    assert actual_sha256 == expected_sha256
