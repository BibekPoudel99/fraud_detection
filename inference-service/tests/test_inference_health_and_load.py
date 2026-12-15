"""GET /health and artifact loading. File names are prefixed test_inference_ so they cannot
collide with core-api/tests (pytest 'prepend' import mode needs unique basenames)."""

import dataclasses

import joblib
import pytest
from fastapi.testclient import TestClient
from sklearn.dummy import DummyClassifier

from inference_helpers import TOKEN, make_artifact
from inference_app.config import Settings
from inference_app.main import create_app
from inference_app.model_store import ModelLoadError, load_model
from shared.features import FEATURE_NAMES


def test_health_ok_without_token(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_health_503_when_artifact_missing(tmp_path):
    settings = Settings(internal_api_token=TOKEN, model_artifact_path=tmp_path / "nope.joblib")
    with TestClient(create_app(settings), raise_server_exceptions=False) as c:
        r = c.get("/health")
    assert r.status_code == 503
    assert r.json() == {"code": "MODEL_NOT_LOADED", "message": "Model artifact is not loaded."}


def test_settings_require_a_token(monkeypatch, tmp_path):
    monkeypatch.delenv("INTERNAL_API_TOKEN", raising=False)
    monkeypatch.chdir(tmp_path)  # no .env here
    with pytest.raises(Exception):
        Settings()


def test_settings_reject_short_token():
    with pytest.raises(Exception):
        Settings(internal_api_token="short")


def _dump(tmp_path, **overrides):
    path = tmp_path / "a.joblib"
    joblib.dump(make_artifact(**overrides), path)
    return path


def test_load_valid_artifact(tmp_path):
    model = load_model(_dump(tmp_path))
    assert model.model_version == "test-0001"
    assert model.feature_names == FEATURE_NAMES
    assert model.fraud_column == 1


def test_load_rejects_wrong_feature_order(tmp_path):
    names = list(FEATURE_NAMES)
    names[0], names[1] = names[1], names[0]
    with pytest.raises(ModelLoadError, match="feature_names"):
        load_model(_dump(tmp_path, feature_names=names))


def test_load_rejects_wrong_schema_version(tmp_path):
    with pytest.raises(ModelLoadError, match="feature_schema_version"):
        load_model(_dump(tmp_path, feature_schema_version="0.2.0"))


@pytest.mark.parametrize(
    "thresholds",
    [{"review": 0.8, "high_risk": 0.3}, {"review": 0.5, "high_risk": 0.5}, {"review": 0.1}, [0.3, 0.8]],
)
def test_load_rejects_bad_thresholds(tmp_path, thresholds):
    with pytest.raises(ModelLoadError, match="thresholds"):
        load_model(_dump(tmp_path, thresholds=thresholds))


def test_load_rejects_missing_key(tmp_path):
    artifact = make_artifact()
    del artifact["estimator"]
    path = tmp_path / "a.joblib"
    joblib.dump(artifact, path)
    with pytest.raises(ModelLoadError, match="missing required keys"):
        load_model(path)


def test_load_rejects_estimator_without_fraud_class(tmp_path):
    only_zero = DummyClassifier(strategy="most_frequent").fit([[0.0] * 12] * 3, [0, 0, 0])
    with pytest.raises(ModelLoadError, match="classes_"):
        load_model(_dump(tmp_path, estimator=only_zero))


def test_load_rejects_non_dict(tmp_path):
    path = tmp_path / "a.joblib"
    joblib.dump([1, 2, 3], path)
    with pytest.raises(ModelLoadError, match="dict"):
        load_model(path)


def test_model_is_frozen(client):
    with pytest.raises(dataclasses.FrozenInstanceError):
        client.app.state.model.model_version = "x"