"""Tests for the analyst/admin prediction log API."""

from datetime import datetime, timedelta, timezone

import pytest

from app.constants import RoleName
from app.deps import CurrentUser
from app.models import (
    AuditLog,
    FraudPrediction,
    ModelVersion,
    Role,
    Transaction,
    User,
)


async def create_user(db_session, role_name, email):
    role = await db_session.scalar(
        __import__("sqlalchemy").select(Role).where(
            Role.name == role_name.value
        )
    )
    if role is None:
        role = Role(name=role_name.value)
        db_session.add(role)
        await db_session.flush()

    db_user = User(
        email=email,
        password_hash="test-only-password-hash",
        role_id=role.id,
    )
    db_session.add(db_user)
    await db_session.flush()

    return CurrentUser(
        id=db_user.id,
        email=db_user.email,
        role=role_name.value,
    )


async def create_model(db_session, version="prediction-api-test-v1"):
    model = ModelVersion(
        version=version,
        algorithm="test-random-forest",
        hyperparameters={"n_estimators": 10},
        library_versions={"scikit-learn": "test"},
        feature_schema_version="1.0.0",
        threshold_review=0.5,
        threshold_high_risk=0.9,
        metrics={"precision": 0.99},
        artifact_path="test-artifacts/model.joblib",
    )
    db_session.add(model)
    await db_session.flush()
    return model


async def create_prediction(
    db_session,
    transaction_id,
    *,
    risk_tier="HIGH_RISK",
    source="replay",
    name_orig="ORIGIN_TEST",
    name_dest="DEST_TEST",
    decision_at=None,
    features=None,
):
    if not await db_session.get(ModelVersion, "prediction-api-test-v1"):
        await create_model(db_session)

    transaction = Transaction(
        transaction_id=transaction_id,
        step=1,
        type="TRANSFER",
        amount=2500.0,
        name_orig=name_orig,
        oldbalance_org=3000.0,
        newbalance_orig=500.0,
        name_dest=name_dest,
        oldbalance_dest=0.0,
        newbalance_dest=2500.0,
        source=source,
        owner_user_id=None,
    )
    db_session.add(transaction)
    await db_session.flush()

    decision_at = decision_at or datetime.now(timezone.utc)
    prediction = FraudPrediction(
        transaction_id=transaction_id,
        model_version="prediction-api-test-v1",
        fraud_probability=0.95 if risk_tier == "HIGH_RISK" else 0.2,
        risk_tier=risk_tier,
        threshold_review=0.5,
        threshold_high_risk=0.9,
        features=features if features is not None else {"private_feature": 123.0},
        inference_ms=2.5,
        event_ingested_at=decision_at - timedelta(seconds=1),
        decision_written_at=decision_at,
    )
    db_session.add(prediction)
    await db_session.flush()
    return prediction, transaction


async def add_audit(db_session, prediction, actor_id, review_status):
    audit = AuditLog(
        prediction_id=prediction.id,
        actor_user_id=actor_id,
        review_status=review_status,
    )
    db_session.add(audit)
    await db_session.flush()
    return audit


@pytest.mark.anyio
async def test_analyst_can_list_predictions_without_exposing_features(
    make_client, db_session
):
    analyst = await create_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "prediction-list-analyst@example.test",
    )
    prediction, transaction = await create_prediction(
        db_session, "prediction-api-list-001"
    )

    async with make_client(analyst) as client:
        response = await client.get("/api/predictions")

    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 1
    assert len(payload["items"]) == 1

    item = payload["items"][0]
    assert item["id"] == prediction.id
    assert item["transaction_id"] == transaction.transaction_id
    assert item["risk_tier"] == "HIGH_RISK"
    assert item["review_status"] == "PENDING"
    assert "features" not in item


@pytest.mark.anyio
async def test_prediction_log_filters_transaction_prefix_and_account(
    make_client, db_session
):
    analyst = await create_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "prediction-filter-analyst@example.test",
    )
    await create_prediction(
        db_session,
        "PFX-ALPHA-001",
        name_orig="ORIGIN_ALPHA",
        name_dest="DEST_ALPHA",
        source="replay",
    )
    await create_prediction(
        db_session,
        "OTHER-BETA-001",
        name_orig="ORIGIN_BETA",
        name_dest="DEST_BETA",
        source="batch_upload",
        risk_tier="APPROVE",
    )

    async with make_client(analyst) as client:
        prefix_response = await client.get(
            "/api/predictions",
            params={"transaction_id": "PFX-"},
        )
        origin_response = await client.get(
            "/api/predictions",
            params={"account": "ORIGIN_ALPHA"},
        )
        destination_response = await client.get(
            "/api/predictions",
            params={"account": "DEST_BETA"},
        )
        source_response = await client.get(
            "/api/predictions",
            params={"source": "batch_upload"},
        )
        tier_response = await client.get(
            "/api/predictions",
            params={"risk_tier": "APPROVE"},
        )

    assert prefix_response.status_code == 200
    assert [x["transaction_id"] for x in prefix_response.json()["items"]] == [
        "PFX-ALPHA-001"
    ]
    assert origin_response.json()["total"] == 1
    assert origin_response.json()["items"][0]["transaction_id"] == "PFX-ALPHA-001"
    assert destination_response.json()["total"] == 1
    assert destination_response.json()["items"][0]["transaction_id"] == "OTHER-BETA-001"
    assert source_response.json()["total"] == 1
    assert source_response.json()["items"][0]["source"] == "batch_upload"
    assert tier_response.json()["total"] == 1
    assert tier_response.json()["items"][0]["risk_tier"] == "APPROVE"


@pytest.mark.anyio
async def test_prediction_log_uses_latest_audit_status(
    make_client, db_session
):
    analyst = await create_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "prediction-audit-analyst@example.test",
    )
    prediction, _ = await create_prediction(
        db_session, "prediction-api-audit-001"
    )

    await add_audit(
        db_session, prediction, analyst.id, "CONFIRMED_FRAUD"
    )
    await add_audit(
        db_session, prediction, analyst.id, "FALSE_POSITIVE"
    )

    async with make_client(analyst) as client:
        all_response = await client.get("/api/predictions")
        pending_response = await client.get(
            "/api/predictions",
            params={"review_status": "PENDING"},
        )
        latest_response = await client.get(
            "/api/predictions",
            params={"review_status": "FALSE_POSITIVE"},
        )
        old_status_response = await client.get(
            "/api/predictions",
            params={"review_status": "CONFIRMED_FRAUD"},
        )

    assert all_response.status_code == 200
    assert all_response.json()["items"][0]["review_status"] == "FALSE_POSITIVE"
    assert pending_response.json()["total"] == 0
    assert latest_response.json()["total"] == 1
    assert old_status_response.json()["total"] == 0


@pytest.mark.anyio
async def test_prediction_log_pagination_order_and_validation(
    make_client, db_session
):
    analyst = await create_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "prediction-page-analyst@example.test",
    )
    base_time = datetime.now(timezone.utc)
    await create_prediction(
        db_session,
        "prediction-page-001",
        decision_at=base_time,
    )
    await create_prediction(
        db_session,
        "prediction-page-002",
        decision_at=base_time + timedelta(seconds=2),
    )
    await create_prediction(
        db_session,
        "prediction-page-003",
        decision_at=base_time + timedelta(seconds=1),
    )

    async with make_client(analyst) as client:
        page_response = await client.get(
            "/api/predictions",
            params={"page": 1, "page_size": 2},
        )
        second_page_response = await client.get(
            "/api/predictions",
            params={"page": 2, "page_size": 2},
        )
        invalid_tier_response = await client.get(
            "/api/predictions",
            params={"risk_tier": "UNKNOWN"},
        )
        invalid_date_response = await client.get(
            "/api/predictions",
            params={
                "date_from": "2026-12-17T00:00:00Z",
                "date_to": "2026-12-16T00:00:00Z",
            },
        )
        invalid_page_size_response = await client.get(
            "/api/predictions",
            params={"page_size": 101},
        )

    assert page_response.status_code == 200
    first_page = page_response.json()
    assert first_page["total"] == 3
    assert first_page["page"] == 1
    assert first_page["page_size"] == 2
    assert [x["transaction_id"] for x in first_page["items"]] == [
        "prediction-page-002",
        "prediction-page-003",
    ]

    assert second_page_response.status_code == 200
    assert [x["transaction_id"] for x in second_page_response.json()["items"]] == [
        "prediction-page-001"
    ]
    assert invalid_tier_response.status_code == 422
    assert invalid_date_response.status_code == 422
    assert invalid_page_size_response.status_code == 422


@pytest.mark.anyio
async def test_prediction_list_never_exposes_feature_payloads(
    make_client, db_session
):
    analyst = await create_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "prediction-feature-isolation@example.test",
    )
    await create_prediction(
        db_session,
        "feature-isolation-001",
        features={"customer_one_private_sentinel": 987654.321},
    )
    await create_prediction(
        db_session,
        "feature-isolation-002",
        features={"customer_two_private_sentinel": 123456.789},
    )

    async with make_client(analyst) as client:
        response = await client.get("/api/predictions")

    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 2
    assert len(payload["items"]) == 2
    assert all("features" not in item for item in payload["items"])

    serialized = response.text
    assert "customer_one_private_sentinel" not in serialized
    assert "customer_two_private_sentinel" not in serialized
    assert "987654.321" not in serialized
    assert "123456.789" not in serialized


@pytest.mark.anyio
async def test_customer_cannot_access_analyst_prediction_log(
    make_client, db_session
):
    customer = await create_user(
        db_session,
        RoleName.CUSTOMER,
        "prediction-log-customer@example.test",
    )

    async with make_client(customer) as client:
        response = await client.get("/api/predictions")

    assert response.status_code == 403
