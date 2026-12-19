"""Tests for customer transaction submission and ownership."""

import pytest
from sqlalchemy import select
from datetime import datetime, timezone

from app.models import ModelVersion

from app.constants import RoleName
from app.deps import CurrentUser
from app.models import FraudPrediction, Role, Transaction, User
from app.services.transactions import get_owned_transaction


async def create_test_user(db_session, role_name, email):
    role = await db_session.scalar(
        select(Role).where(Role.name == role_name.value)
    )

    if role is None:
        role = Role(name=role_name.value)
        db_session.add(role)
        await db_session.flush()

    user = User(
        email=email,
        password_hash="test-only-password-hash",
        role_id=role.id,
    )
    db_session.add(user)
    await db_session.flush()

    return CurrentUser(
        id=user.id,
        email=user.email,
        role=role_name.value,
    )


VALID_PAYLOAD = {
    "type": "TRANSFER",
    "amount": 2500.00,
    "name_dest": "ACCOUNT_123",
}



@pytest.mark.anyio
async def test_customer_can_only_see_own_transactions_and_predictions(
    make_client,
    db_session,
):
    customer_one = await create_test_user(
        db_session,
        RoleName.CUSTOMER,
        "customer-one@example.com",
    )
    customer_two = await create_test_user(
        db_session,
        RoleName.CUSTOMER,
        "customer-two@example.com",
    )

    model_version = ModelVersion(
        version="ownership-test-model",
        algorithm="test",
        hyperparameters={},
        library_versions={},
        feature_schema_version="1.0.0",
        threshold_review=0.5,
        threshold_high_risk=0.9,
        metrics=None,
        artifact_path="test-only",
    )
    db_session.add(model_version)
    await db_session.flush()

    transaction_one = Transaction(
        transaction_id="customer-one-transaction",
        type="TRANSFER",
        amount=1000.0,
        name_orig="CUSTOMER_ONE",
        name_dest="DEST_ONE",
        source="customer_submit",
        owner_user_id=customer_one.id,
    )

    transaction_two = Transaction(
        transaction_id="customer-two-transaction",
        type="TRANSFER",
        amount=2000.0,
        name_orig="CUSTOMER_TWO",
        name_dest="DEST_TWO",
        source="customer_submit",
        owner_user_id=customer_two.id,
    )

    db_session.add_all([transaction_one, transaction_two])
    await db_session.flush()

    now = datetime.now(timezone.utc)

    prediction_one = FraudPrediction(
        transaction_id=transaction_one.transaction_id,
        model_version=model_version.version,
        fraud_probability=0.1,
        risk_tier="APPROVE",
        threshold_review=0.5,
        threshold_high_risk=0.9,
        features={},
        inference_ms=1.0,
        event_ingested_at=now,
        decision_written_at=now,
    )

    prediction_two = FraudPrediction(
        transaction_id=transaction_two.transaction_id,
        model_version=model_version.version,
        fraud_probability=0.95,
        risk_tier="HIGH_RISK",
        threshold_review=0.5,
        threshold_high_risk=0.9,
        features={},
        inference_ms=1.0,
        event_ingested_at=now,
        decision_written_at=now,
    )

    db_session.add_all([prediction_one, prediction_two])
    await db_session.commit()

    async with make_client(customer_one) as client:
        response = await client.get("/api/transactions/mine")

    assert response.status_code == 200

    body = response.json()
    items = body["items"]

    assert len(items) == 1

    assert items[0]["transaction_id"] == (
        "customer-one-transaction"
    )

    assert items[0]["scoring_status"] == "SCORED"

    assert items[0]["prediction"]["risk_tier"] == "APPROVE"

    assert all(
        item["transaction_id"] != "customer-two-transaction"
        for item in items
    )

    assert all(
        item["prediction"]["risk_tier"] != "HIGH_RISK"
        for item in items
    )
