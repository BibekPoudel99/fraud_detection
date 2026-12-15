
import pytest
from fastapi.testclient import TestClient

from app.main import app
from pathlib import Path

TEST_TOKEN = "test-only-internal-token-1234567890"

FEATURES = {
    "type_is_transfer": 1,
    "log_amount": 5.0,
    "log_orig_balance_before": 6.0,
    "amount_to_orig_balance": 0.5,
    "orig_balance_zero": 0,
    "orig_drained": 0,
    "orig_balance_error": 0.0,
    "dest_balance_error": 0.0,
    "dest_old_balance_zero": 1,
    "dest_new_balance_zero": 0,
    "dest_inbound_transfer_count_24h": 0,
    "dest_has_prior_inbound_transfer": 0,
}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("INTERNAL_API_TOKEN", TEST_TOKEN)

    monkeypatch.setenv(
        "MODEL_ARTIFACT_PATH",
        str(
            Path(__file__).resolve().parents[2]
            / "models"
            / "random_forest_v1.0.0.joblib"
        ),
    )
    monkeypatch.setenv("MODEL_VERSION", "random-forest-v1.0.0")

    # Test-only values. These are not production risk thresholds.
    monkeypatch.setenv("REVIEW_THRESHOLD", "0.50")
    monkeypatch.setenv("HIGH_RISK_THRESHOLD", "0.90")

    with TestClient(app) as test_client:
        yield test_client


def valid_payload():
    return {
        "feature_schema_version": "1.0.0",
        "instances": [
            {
                "transaction_id": "test-transaction-001",
                "features": FEATURES.copy(),
            }
        ],
    }


def test_health_reports_loaded_model(client):
    response = client.get("/health")

    assert response.status_code == 200, response.text

    body = response.json()
    assert body["status"] == "healthy"
    assert body["model_version"] == "random-forest-v1.0.0"
    assert body["feature_schema_version"] == "1.0.0"


def test_predict_rejects_missing_token(client):
    response = client.post(
        "/predict",
        json=valid_payload(),
    )

    assert response.status_code == 401


def test_predict_rejects_wrong_token(client):
    response = client.post(
        "/predict",
        json=valid_payload(),
        headers={"X-Internal-Token": "wrong-token"},
    )

    assert response.status_code == 401


def test_predict_rejects_wrong_feature_schema(client):
    payload = valid_payload()
    payload["feature_schema_version"] = "2.0.0"

    response = client.post(
        "/predict",
        json=payload,
        headers={"X-Internal-Token": TEST_TOKEN},
    )

    assert response.status_code == 409


def test_predict_rejects_missing_feature(client):
    payload = valid_payload()
    del payload["instances"][0]["features"]["log_amount"]

    response = client.post(
        "/predict",
        json=payload,
        headers={"X-Internal-Token": TEST_TOKEN},
    )

    assert response.status_code == 422


def test_predict_returns_valid_prediction(client):
    response = client.post(
        "/predict",
        json=valid_payload(),
        headers={"X-Internal-Token": TEST_TOKEN},
    )

    assert response.status_code == 200, response.text

    body = response.json()

    assert body["model_version"] == "random-forest-v1.0.0"
    assert body["feature_schema_version"] == "1.0.0"
    assert body["thresholds"] == {
        "review": 0.5,
        "high_risk": 0.9,
    }
    assert len(body["predictions"]) == 1

    prediction = body["predictions"][0]

    assert prediction["transaction_id"] == "test-transaction-001"
    assert 0.0 <= prediction["fraud_probability"] <= 1.0
    assert prediction["risk_tier"] in {
        "APPROVE",
        "REVIEW",
        "HIGH_RISK",
    }

    assert body["inference_ms"] >= 0
