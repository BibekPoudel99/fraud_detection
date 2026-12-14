
"""Tests for POST /internal/predictions."""

import os
from datetime import datetime, timezone

import pytest

from app.config import get_settings
from app.models.prediction import FraudPrediction, ModelVersion
from app.models.transaction import Transaction


TOKEN = get_settings().internal_api_token.get_secret_value()

MODEL_VERSION = "test-model-1.0.0"
SCHEMA_VERSION = "1.0.0"


def valid_payload():
    return {
        "transaction": {
            "transaction_id": "ps-test-1001",
            "step": 100,
            "type": "TRANSFER",
            "amount": 500.0,
            "name_orig": "C10001",
            "oldbalance_org": 1000.0,
            "newbalance_orig": 500.0,
            "name_dest": "C20001",
            "oldbalance_dest": 0.0,
            "newbalance_dest": 500.0,
        },
        "features": {
            "type_is_transfer": 1.0,
            "log_amount": 6.2166,
        },
        "model_version": MODEL_VERSION,
        "feature_schema_version": SCHEMA_VERSION,
        "fraud_probability": 0.90,
        "risk_tier": "HIGH_RISK",
        "threshold_review": 0.30,
        "threshold_high_risk": 0.80,
        "inference_ms": 2.5,
        "event_ingested_at": datetime.now(timezone.utc).isoformat(),
    }


async def register_model(db_session):
    """Register the model metadata required by the endpoint."""
    model = ModelVersion(
        version=MODEL_VERSION,
        algorithm="test",
        hyperparameters={},
        library_versions={},
        feature_schema_version=SCHEMA_VERSION,
        threshold_review=0.30,
        threshold_high_risk=0.80,
        metrics=None,
        artifact_path="test-only",
    )
    db_session.add(model)
    await db_session.commit()


@pytest.mark.anyio
async def test_missing_internal_token_returns_401(make_client):
    async with make_client() as client:
        response = await client.post(
            "/internal/predictions",
            json=valid_payload(),
        )

    assert response.status_code == 401


@pytest.mark.anyio
async def test_wrong_internal_token_returns_401(make_client):
    async with make_client() as client:
        response = await client.post(
            "/internal/predictions",
            json=valid_payload(),
            headers={"X-Internal-Token": "incorrect-token"},
        )

    assert response.status_code == 401


@pytest.mark.anyio
async def test_unknown_model_version_returns_409(make_client):
    payload = valid_payload()

    async with make_client() as client:
        response = await client.post(
            "/internal/predictions",
            json=payload,
            headers={"X-Internal-Token": TOKEN},
        )

    assert response.status_code == 409
    assert response.json()["detail"] == "Unknown model_version"


@pytest.mark.anyio
async def test_fraud_label_is_rejected(make_client):
    payload = valid_payload()
    payload["isFraud"] = 1

    async with make_client() as client:
        response = await client.post(
            "/internal/predictions",
            json=payload,
            headers={"X-Internal-Token": TOKEN},
        )

    assert response.status_code == 422


@pytest.mark.anyio
async def test_new_prediction_is_persisted(make_client, db_session):
    await register_model(db_session)

    payload = valid_payload()

    async with make_client() as client:
        response = await client.post(
            "/internal/predictions",
            json=payload,
            headers={"X-Internal-Token": TOKEN},
        )

    assert response.status_code == 201
    body = response.json()
    assert body["created"] is True
    assert isinstance(body["prediction_id"], int)

    transaction = await db_session.get(
        Transaction,
        payload["transaction"]["transaction_id"],
    )
    assert transaction is not None
    assert transaction.source == "replay"

    prediction = await db_session.get(
        FraudPrediction,
        body["prediction_id"],
    )
    assert prediction is not None
    assert prediction.risk_tier == "HIGH_RISK"
    assert prediction.model_version == MODEL_VERSION


@pytest.mark.anyio
async def test_duplicate_delivery_is_idempotent(make_client, db_session):
    await register_model(db_session)

    payload = valid_payload()

    async with make_client() as client:
        first = await client.post(
            "/internal/predictions",
            json=payload,
            headers={"X-Internal-Token": TOKEN},
        )

        second = await client.post(
            "/internal/predictions",
            json=payload,
            headers={"X-Internal-Token": TOKEN},
        )

    assert first.status_code == 201
    assert second.status_code == 200

    first_body = first.json()
    second_body = second.json()

    assert first_body["created"] is True
    assert second_body["created"] is False
    assert first_body["prediction_id"] == second_body["prediction_id"]


@pytest.mark.anyio
async def test_reused_transaction_id_with_different_data_returns_409(
    make_client,
    db_session,
):
    await register_model(db_session)

    original_payload = valid_payload()
    conflicting_payload = valid_payload()

    # Same transaction ID, but different transaction amount.
    conflicting_payload["transaction"]["amount"] = 5000.0

    async with make_client() as client:
        first = await client.post(
            "/internal/predictions",
            json=original_payload,
            headers={"X-Internal-Token": TOKEN},
        )

        second = await client.post(
            "/internal/predictions",
            json=conflicting_payload,
            headers={"X-Internal-Token": TOKEN},
        )

    assert first.status_code == 201
    assert second.status_code == 409
    assert "different transaction data: amount" in second.json()["detail"]
