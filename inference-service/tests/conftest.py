"""Fixtures for inference-service tests (helpers live in inference_helpers.py)."""

import dataclasses

import joblib
import pytest
from fastapi.testclient import TestClient

from inference_app.config import Settings
from inference_app.main import create_app
from inference_helpers import TOKEN, FakeEstimator, make_artifact


@pytest.fixture
def artifact_path(tmp_path):
    path = tmp_path / "test-0001.joblib"
    joblib.dump(make_artifact(), path)
    return path


@pytest.fixture
def settings(artifact_path):
    return Settings(internal_api_token=TOKEN, model_artifact_path=artifact_path)


@pytest.fixture
def client(settings):
    # raise_server_exceptions=False: an unexpected error must come back as the contract's 500 body.
    with TestClient(create_app(settings), raise_server_exceptions=False) as c:
        yield c


@pytest.fixture
def fake_client(client):
    """Same app, but scoring is replaced by FakeEstimator (loading was already validated)."""
    state = client.app.state
    state.model = dataclasses.replace(state.model, estimator=FakeEstimator())
    return client