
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
            "log_orig_balance_before": 6.9078,
            "amount_to_orig_balance": 0.5,
            "orig_balance_zero": 0.0,
            "orig_drained": 0.0,
            "orig_balance_error": 0.0,
            "dest_balance_error": 0.0,
            "dest_old_balance_zero": 1.0,
            "dest_new_balance_zero": 0.0,
            "dest_inbound_transfer_count_24h": 0.0,
            "dest_has_prior_inbound_transfer": 0.0,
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
async def test_worker_cannot_supply_decision_written_at(make_client):
    payload = valid_payload()
    payload["decision_written_at"] = datetime.now(timezone.utc).isoformat()

    async with make_client() as client:
        response = await client.post(
            "/internal/predictions",
            json=payload,
            headers={"X-Internal-Token": TOKEN},
        )

    assert response.status_code == 422


@pytest.mark.parametrize(
    "feature_change", ["missing", "unexpected"]
)
@pytest.mark.anyio
async def test_feature_vector_must_match_frozen_schema(
    feature_change,
    make_client,
    db_session,
):
    payload = valid_payload()
    if feature_change == "missing":
        payload["features"].pop("log_amount")
    else:
        payload["features"]["unexpected_feature"] = 1.0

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
    assert prediction.decision_written_at is not None
    assert prediction.decision_written_at >= prediction.event_ingested_at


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


@pytest.mark.parametrize("changed_field", ["fraud_probability", "features"])
@pytest.mark.anyio
async def test_duplicate_identity_with_changed_prediction_returns_409(
    changed_field,
    make_client,
    db_session,
):
    await register_model(db_session)
    original_payload = valid_payload()
    changed_payload = valid_payload()

    if changed_field == "fraud_probability":
        # Remains HIGH_RISK, but is not the same scored decision.
        changed_payload["fraud_probability"] = 0.95
    else:
        changed_payload["features"]["log_amount"] += 1.0

    async with make_client() as client:
        first = await client.post(
            "/internal/predictions",
            json=original_payload,
            headers={"X-Internal-Token": TOKEN},
        )
        second = await client.post(
            "/internal/predictions",
            json=changed_payload,
            headers={"X-Internal-Token": TOKEN},
        )

    assert first.status_code == 201
    assert second.status_code == 409
    assert "different prediction data" in second.json()["detail"]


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

@pytest.mark.anyio
async def test_prediction_insert_failure_rolls_back_transaction(
    make_client,
    db_session,
    monkeypatch,
):
    """A failed prediction insert must not leave an orphan transaction."""
    await register_model(db_session)

    payload = valid_payload()
    transaction_id = payload["transaction"]["transaction_id"]

    original_execute = db_session.execute

    async def fail_prediction_insert(statement, *args, **kwargs):
        table = getattr(statement, "table", None)

        if getattr(table, "name", None) == FraudPrediction.__tablename__:
            raise RuntimeError("simulated prediction insert failure")

        return await original_execute(statement, *args, **kwargs)

    monkeypatch.setattr(db_session, "execute", fail_prediction_insert)

    with pytest.raises(
        RuntimeError,
        match="simulated prediction insert failure",
    ):
        async with make_client() as client:
            await client.post(
                "/internal/predictions",
                json=payload,
                headers={"X-Internal-Token": TOKEN},
            )

    # Restore execute before verifying the database state.
    monkeypatch.setattr(db_session, "execute", original_execute)

    transaction = await db_session.get(Transaction, transaction_id)
    assert transaction is None

    from sqlalchemy import select, func

    prediction_count = await db_session.scalar(
        select(func.count())
        .select_from(FraudPrediction)
        .where(FraudPrediction.transaction_id == transaction_id)
    )
    assert prediction_count == 0

@pytest.mark.anyio
async def test_concurrent_duplicate_delivery_creates_only_one_prediction(
    db_session,
):
    """Concurrent identical requests must produce one prediction record."""
    import asyncio
    import httpx

    from sqlalchemy import func, select
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.db import get_db
    from app.main import create_app

    await register_model(db_session)

    payload = valid_payload()
    transaction_id = payload["transaction"]["transaction_id"]

    session_factory = async_sessionmaker(
        bind=db_session.bind,
        expire_on_commit=False,
    )

    async def post_with_session(session):
        app = create_app()

        async def override_db():
            yield session

        app.dependency_overrides[get_db] = override_db

        transport = httpx.ASGITransport(app=app)

        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://test",
        ) as client:
            return await client.post(
                "/internal/predictions",
                json=payload,
                headers={"X-Internal-Token": TOKEN},
            )

    async with session_factory() as session_one:
        async with session_factory() as session_two:
            response_one, response_two = await asyncio.gather(
                post_with_session(session_one),
                post_with_session(session_two),
            )

    assert sorted([response_one.status_code, response_two.status_code]) == [
        200,
        201,
    ]

    body_one = response_one.json()
    body_two = response_two.json()

    assert sorted([body_one["created"], body_two["created"]]) == [
        False,
        True,
    ]

    # Both responses must refer to the same persisted prediction.
    body_one.pop("created")
    body_two.pop("created")
    assert body_one == body_two

    transaction_count = await db_session.scalar(
        select(func.count())
        .select_from(Transaction)
        .where(Transaction.transaction_id == transaction_id)
    )

    prediction_count = await db_session.scalar(
        select(func.count())
        .select_from(FraudPrediction)
        .where(FraudPrediction.transaction_id == transaction_id)
    )

    assert transaction_count == 1
    assert prediction_count == 1

@pytest.mark.anyio
async def test_missing_token_with_invalid_body_returns_401(make_client):
    async with make_client() as client:
        response = await client.post(
            "/internal/predictions",
            json={},
        )

    print("Unauthenticated malformed request status:", response.status_code)
    assert response.status_code == 401


@pytest.mark.anyio
async def test_wrong_token_with_invalid_body_returns_401(make_client):
    async with make_client() as client:
        response = await client.post(
            "/internal/predictions",
            json={},
            headers={"X-Internal-Token": "incorrect-token"},
        )

    assert response.status_code == 401


@pytest.mark.anyio
async def test_valid_token_with_invalid_body_returns_422(make_client):
    async with make_client() as client:
        response = await client.post(
            "/internal/predictions",
            json={},
            headers={"X-Internal-Token": TOKEN},
        )

    assert response.status_code == 422


# ---------------------------------------------------------------------------
# Sprint 2 B3: WebSocket notification integration
# ---------------------------------------------------------------------------

@pytest.mark.anyio
async def test_new_prediction_broadcasts_exact_event_after_commit(
    make_client,
    db_session,
    monkeypatch,
):
    from app.ws import manager

    await register_model(db_session)

    events = []
    monkeypatch.setattr(manager, "broadcast", lambda event: events.append(event))

    payload = valid_payload()

    async with make_client() as client:
        response = await client.post(
            "/internal/predictions",
            json=payload,
            headers={"X-Internal-Token": TOKEN},
        )

    assert response.status_code == 201
    assert response.json()["created"] is True
    assert len(events) == 1

    event = events[0]

    assert set(event) == {
        "type",
        "id",
        "transaction_id",
        "risk_tier",
        "fraud_probability",
        "model_version",
        "source",
        "decision_written_at",
    }
    assert event["type"] == "prediction"
    assert event["id"] == response.json()["prediction_id"]
    assert event["transaction_id"] == payload["transaction"]["transaction_id"]
    assert event["risk_tier"] == payload["risk_tier"]
    assert event["fraud_probability"] == payload["fraud_probability"]
    assert event["model_version"] == MODEL_VERSION
    assert event["source"] == "replay"
    assert datetime.fromisoformat(event["decision_written_at"]).tzinfo is not None

    # No account names, feature vector, or other private transaction fields.
    assert "features" not in event
    assert "name_orig" not in event
    assert "name_dest" not in event


@pytest.mark.anyio
async def test_duplicate_prediction_does_not_broadcast_again(
    make_client,
    db_session,
    monkeypatch,
):
    from app.ws import manager

    await register_model(db_session)

    events = []
    monkeypatch.setattr(manager, "broadcast", lambda event: events.append(event))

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
    assert first.json()["created"] is True
    assert second.json()["created"] is False
    assert first.json()["prediction_id"] == second.json()["prediction_id"]
    assert len(events) == 1


@pytest.mark.anyio
async def test_failed_commit_does_not_broadcast(
    make_client,
    db_session,
    monkeypatch,
):
    from app.ws import manager

    await register_model(db_session)

    events = []
    monkeypatch.setattr(manager, "broadcast", lambda event: events.append(event))

    async def fail_commit():
        raise RuntimeError("simulated commit failure")

    monkeypatch.setattr(db_session, "commit", fail_commit)

    payload = valid_payload()

    with pytest.raises(RuntimeError, match="simulated commit failure"):
        async with make_client() as client:
            await client.post(
                "/internal/predictions",
                json=payload,
                headers={"X-Internal-Token": TOKEN},
            )

    assert events == []
