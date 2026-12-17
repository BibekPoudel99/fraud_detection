"""Tests for analyst review decisions and investigation notes."""

import pytest
from sqlalchemy import select

from app.constants import RoleName
from app.deps import CurrentUser
from app.services.audit import record_review, set_review_status
from app.models import (
    AuditLog,
    FraudPrediction,
    InvestigationNote,
    ModelVersion,
    Role,
    Transaction,
    User,
)


async def create_review_user(db_session, role_name, email):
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



async def create_prediction(
    db_session,
    source="replay",
    risk_tier="HIGH_RISK",
    transaction_id=None,
    decision_at=None,
):
    model = await db_session.get(ModelVersion, "review-test-v1")

    if model is None:
        model = ModelVersion(
            version="review-test-v1",
            algorithm="test",
            hyperparameters={},
            library_versions={},
            feature_schema_version="1.0.0",
            threshold_review=0.5,
            threshold_high_risk=0.9,
            metrics={},
            artifact_path="test-only",
        )
        db_session.add(model)
        await db_session.flush()

    transaction = Transaction(
        transaction_id=(
            transaction_id
            or f"review-test-{source}-{risk_tier}"
        ),
        step=1,
        type="TRANSFER",
        amount=2500.0,
        name_orig="ORIGIN_001",
        oldbalance_org=3000.0,
        newbalance_orig=500.0,
        name_dest="DEST_001",
        oldbalance_dest=0.0,
        newbalance_dest=2500.0,
        source=source,
        owner_user_id=None,
    )
    db_session.add(transaction)
    await db_session.flush()

    prediction = FraudPrediction(
        transaction_id=transaction.transaction_id,
        model_version=model.version,
        fraud_probability=0.95 if risk_tier == "HIGH_RISK" else 0.70,
        risk_tier=risk_tier,
        threshold_review=0.5,
        threshold_high_risk=0.9,
        features={"amount": 2500.0},
        inference_ms=2.5,
        event_ingested_at=decision_at or transaction.created_at,
        decision_written_at=decision_at or transaction.created_at,
    )
    db_session.add(prediction)
    await db_session.flush()

    return prediction, transaction


@pytest.mark.anyio
async def test_analyst_can_view_review_queue(make_client, db_session):
    analyst = await create_review_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "review-queue@example.com",
    )
    prediction, _ = await create_prediction(db_session)

    async with make_client(analyst) as client:
        response = await client.get("/api/reviews")

    assert response.status_code == 200
    ids = {item["prediction_id"] for item in response.json()["items"]}
    assert prediction.id in ids


@pytest.mark.anyio
async def test_admin_can_view_review_detail(make_client, db_session):
    admin = await create_review_user(
        db_session,
        RoleName.ADMIN,
        "review-admin@example.com",
    )
    prediction, transaction = await create_prediction(db_session)

    async with make_client(admin) as client:
        response = await client.get(f"/api/reviews/{prediction.id}")

    assert response.status_code == 200
    assert response.json()["transaction"]["transaction_id"] == transaction.transaction_id


@pytest.mark.anyio
async def test_customer_cannot_access_review_queue(make_client, db_session):
    customer = await create_review_user(
        db_session,
        RoleName.CUSTOMER,
        "review-customer@example.com",
    )

    async with make_client(customer) as client:
        response = await client.get("/api/reviews")

    assert response.status_code == 403


@pytest.mark.anyio
async def test_anonymous_user_cannot_access_review_queue(make_client):
    async with make_client() as client:
        response = await client.get("/api/reviews")

    assert response.status_code == 401


@pytest.mark.anyio
async def test_analyst_can_record_decision_and_audit_log(
    make_client,
    db_session,
):
    analyst = await create_review_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "review-decision@example.com",
    )
    prediction, _ = await create_prediction(db_session)

    async with make_client(analyst) as client:
        response = await client.post(
            f"/api/reviews/{prediction.id}/decision",
            json={"review_status": "CONFIRMED_FRAUD"},
        )

    assert response.status_code == 201
    assert response.json()["actor_user_id"] == analyst.id
    assert response.json()["review_status"] == "CONFIRMED_FRAUD"

    audit = await db_session.scalar(
        select(AuditLog).where(
            AuditLog.prediction_id == prediction.id
        )
    )
    assert audit is not None
    assert audit.actor_user_id == analyst.id
    assert audit.review_status == "CONFIRMED_FRAUD"


@pytest.mark.anyio
async def test_invalid_review_decision_is_rejected(make_client, db_session):
    analyst = await create_review_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "review-invalid@example.com",
    )
    prediction, _ = await create_prediction(db_session)

    async with make_client(analyst) as client:
        response = await client.post(
            f"/api/reviews/{prediction.id}/decision",
            json={"review_status": "APPROVE"},
        )

    assert response.status_code == 422


@pytest.mark.anyio
async def test_analyst_can_add_and_list_investigation_notes(
    make_client,
    db_session,
):
    analyst = await create_review_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "review-note@example.com",
    )
    prediction, transaction = await create_prediction(db_session)

    async with make_client(analyst) as client:
        created = await client.post(
            f"/api/reviews/{prediction.id}/notes",
            json={"body": "Verified unusual transfer activity."},
        )
        listed = await client.get(
            f"/api/reviews/{prediction.id}/notes"
        )

    assert created.status_code == 201
    assert created.json()["author_user_id"] == analyst.id
    assert created.json()["body"] == "Verified unusual transfer activity."

    assert listed.status_code == 200
    assert listed.json()["transaction_id"] == transaction.transaction_id
    assert len(listed.json()["items"]) == 1


@pytest.mark.anyio
async def test_empty_investigation_note_is_rejected(
    make_client,
    db_session,
):
    analyst = await create_review_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "review-empty-note@example.com",
    )
    prediction, _ = await create_prediction(db_session)

    async with make_client(analyst) as client:
        response = await client.post(
            f"/api/reviews/{prediction.id}/notes",
            json={"body": "   "},
        )

    assert response.status_code == 422


@pytest.mark.anyio
async def test_customer_transaction_cannot_be_reviewed(
    make_client,
    db_session,
):
    analyst = await create_review_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "review-customer-source@example.com",
    )
    prediction, _ = await create_prediction(
        db_session,
        source="customer_submit",
    )

    async with make_client(analyst) as client:
        detail = await client.get(
            f"/api/reviews/{prediction.id}"
        )
        decision = await client.post(
            f"/api/reviews/{prediction.id}/decision",
            json={"review_status": "CONFIRMED_FRAUD"},
        )

    assert detail.status_code == 404
    assert decision.status_code == 404

    audit = await db_session.scalar(
        select(AuditLog).where(
            AuditLog.prediction_id == prediction.id
        )
    )
    assert audit is None

@pytest.mark.anyio
async def test_record_review_service_inserts_audit_row(db_session):
    analyst = await create_review_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "audit-service-insert@example.com",
    )
    prediction, _ = await create_prediction(db_session)

    audit = await record_review(
        db_session,
        prediction_id=prediction.id,
        actor_user_id=analyst.id,
        review_status="CONFIRMED_FRAUD",
    )
    await db_session.commit()

    stored = await db_session.get(AuditLog, audit.id)
    assert stored is not None
    assert stored.prediction_id == prediction.id
    assert stored.actor_user_id == analyst.id
    assert stored.review_status == "CONFIRMED_FRAUD"
    assert stored.created_at is not None


@pytest.mark.anyio
async def test_set_review_status_changes_only_status(db_session):
    analyst = await create_review_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "audit-service-update@example.com",
    )
    prediction, _ = await create_prediction(db_session)

    audit = await record_review(
        db_session,
        prediction_id=prediction.id,
        actor_user_id=analyst.id,
        review_status="PENDING",
    )
    await db_session.commit()

    original_id = audit.id
    original_prediction_id = audit.prediction_id
    original_actor_id = audit.actor_user_id
    original_created_at = audit.created_at

    updated = await set_review_status(
        db_session, audit.id, "FALSE_POSITIVE"
    )
    await db_session.commit()
    await db_session.refresh(audit)

    assert updated is True
    assert audit.id == original_id
    assert audit.prediction_id == original_prediction_id
    assert audit.actor_user_id == original_actor_id
    assert audit.created_at == original_created_at
    assert audit.review_status == "FALSE_POSITIVE"


@pytest.mark.anyio
async def test_set_review_status_returns_false_for_missing_audit(db_session):
    result = await set_review_status(
        db_session, 999999999, "PENDING"
    )
    assert result is False


@pytest.mark.anyio
async def test_audit_service_rejects_invalid_status_before_database_write(
    db_session,
):
    analyst = await create_review_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "audit-service-invalid@example.com",
    )
    prediction, _ = await create_prediction(db_session)

    with pytest.raises(ValueError, match="review_status"):
        await record_review(
            db_session,
            prediction_id=prediction.id,
            actor_user_id=analyst.id,
            review_status="INVALID_STATUS",
        )

    with pytest.raises(ValueError, match="review_status"):
        await set_review_status(
            db_session, 999999999, "INVALID_STATUS"
        )

    count = await db_session.scalar(
        select(AuditLog).where(
            AuditLog.prediction_id == prediction.id
        )
    )
    assert count is None


def test_audit_service_has_no_delete_function():
    import inspect
    import app.services.audit as audit_service

    function_names = [
        name
        for name, member in inspect.getmembers(
            audit_service, inspect.isfunction
        )
        if member.__module__ == audit_service.__name__
    ]

    assert function_names == ["record_review", "set_review_status"]
    assert not any("delete" in name.lower() for name in function_names)


@pytest.mark.anyio
async def test_approve_prediction_decision_returns_422(
    make_client,
    db_session,
):
    analyst = await create_review_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "review-approve-reject@example.com",
    )
    prediction, _ = await create_prediction(
        db_session,
        risk_tier="APPROVE",
    )

    async with make_client(analyst) as client:
        response = await client.post(
            f"/api/reviews/{prediction.id}/decision",
            json={"review_status": "FALSE_POSITIVE"},
        )

    assert response.status_code == 422


@pytest.mark.anyio
async def test_review_detail_returns_chronological_history_and_disclaimer(
    make_client,
    db_session,
):
    analyst = await create_review_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "review-history@example.com",
    )
    prediction, _ = await create_prediction(db_session)

    async with make_client(analyst) as client:
        first = await client.post(
            f"/api/reviews/{prediction.id}/decision",
            json={"review_status": "FALSE_POSITIVE"},
        )
        second = await client.post(
            f"/api/reviews/{prediction.id}/decision",
            json={"review_status": "CONFIRMED_FRAUD"},
        )
        detail = await client.get(f"/api/reviews/{prediction.id}")

    assert first.status_code == 201
    assert second.status_code == 201
    assert detail.status_code == 200

    body = detail.json()
    prediction_body = body["prediction"]
    history = body["audit_history"]

    assert [entry["review_status"] for entry in history] == [
        "FALSE_POSITIVE",
        "CONFIRMED_FRAUD",
    ]
    assert body["review_status"] == "CONFIRMED_FRAUD"

    # Required model decision metadata.
    assert prediction_body["model_version"] == prediction.model_version
    assert prediction_body["fraud_probability"] == prediction.fraud_probability
    assert prediction_body["threshold_review"] == prediction.threshold_review
    assert prediction_body["threshold_high_risk"] == prediction.threshold_high_risk

    # Decision history identifies the actor and records the decision time.
    assert all(entry["actor_user_id"] == analyst.id for entry in history)
    assert all(
        entry["actor_email"] == "review-history@example.com"
        for entry in history
    )
    assert all(entry["created_at"] is not None for entry in history)

    # Raw model features are not part of the browser-facing response.
    assert "features" not in prediction_body

    assert "decision-support estimate" in body["disclaimer"]


@pytest.mark.anyio
async def test_record_review_service_inserts_audit_row(db_session):
    analyst = await create_review_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "audit-service-insert@example.com",
    )
    prediction, _ = await create_prediction(db_session)

    audit = await record_review(
        db_session,
        prediction_id=prediction.id,
        actor_user_id=analyst.id,
        review_status="CONFIRMED_FRAUD",
    )
    await db_session.commit()

    stored = await db_session.get(AuditLog, audit.id)
    assert stored is not None
    assert stored.prediction_id == prediction.id
    assert stored.actor_user_id == analyst.id
    assert stored.review_status == "CONFIRMED_FRAUD"
    assert stored.created_at is not None


@pytest.mark.anyio
async def test_set_review_status_changes_only_status(db_session):
    analyst = await create_review_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "audit-service-update@example.com",
    )
    prediction, _ = await create_prediction(db_session)

    audit = await record_review(
        db_session,
        prediction_id=prediction.id,
        actor_user_id=analyst.id,
        review_status="PENDING",
    )
    await db_session.commit()

    original_id = audit.id
    original_prediction_id = audit.prediction_id
    original_actor_id = audit.actor_user_id
    original_created_at = audit.created_at

    updated = await set_review_status(
        db_session, audit.id, "FALSE_POSITIVE"
    )
    await db_session.commit()
    await db_session.refresh(audit)

    assert updated is True
    assert audit.id == original_id
    assert audit.prediction_id == original_prediction_id
    assert audit.actor_user_id == original_actor_id
    assert audit.created_at == original_created_at
    assert audit.review_status == "FALSE_POSITIVE"


@pytest.mark.anyio
async def test_set_review_status_returns_false_for_missing_audit(db_session):
    result = await set_review_status(
        db_session, 999999999, "PENDING"
    )
    assert result is False


@pytest.mark.anyio
async def test_audit_service_rejects_invalid_status_before_database_write(
    db_session,
):
    analyst = await create_review_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "audit-service-invalid@example.com",
    )
    prediction, _ = await create_prediction(db_session)

    with pytest.raises(ValueError, match="review_status"):
        await record_review(
            db_session,
            prediction_id=prediction.id,
            actor_user_id=analyst.id,
            review_status="INVALID_STATUS",
        )

    with pytest.raises(ValueError, match="review_status"):
        await set_review_status(
            db_session, 999999999, "INVALID_STATUS"
        )

    count = await db_session.scalar(
        select(AuditLog).where(
            AuditLog.prediction_id == prediction.id
        )
    )
    assert count is None


def test_audit_service_has_no_delete_function():
    import inspect
    import app.services.audit as audit_service

    function_names = [
        name
        for name, member in inspect.getmembers(audit_service, inspect.isfunction)
        if member.__module__ == audit_service.__name__
    ]

    assert function_names == ["record_review", "set_review_status"]
    assert not any("delete" in name.lower() for name in function_names)



@pytest.mark.anyio
async def test_review_queue_rejects_reversed_date_range(make_client, db_session):
    analyst = await create_review_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "review-date-range@example.com",
    )

    async with make_client(analyst) as client:
        response = await client.get(
            "/api/reviews",
            params={
                "date_from": "2030-01-01T00:00:00",
                "date_to": "2020-01-01T00:00:00",
            },
        )

    assert response.status_code == 422
    assert response.json()["detail"] == (
        "date_from must be less than or equal to date_to"
    )

@pytest.mark.anyio
async def test_review_queue_filters_and_paginates(make_client, db_session):
    from datetime import datetime, timedelta, timezone

    analyst = await create_review_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "review-filter-pagination@example.com",
    )

    base_time = datetime.now(timezone.utc)

    first, _ = await create_prediction(
        db_session,
        transaction_id="review-filter-high-001",
        risk_tier="HIGH_RISK",
        decision_at=base_time - timedelta(days=3),
    )
    second, _ = await create_prediction(
        db_session,
        transaction_id="review-filter-high-002",
        risk_tier="HIGH_RISK",
        decision_at=base_time - timedelta(days=2),
    )
    third, _ = await create_prediction(
        db_session,
        transaction_id="review-filter-high-003",
        risk_tier="HIGH_RISK",
        decision_at=base_time - timedelta(days=1),
    )
    other_tier, _ = await create_prediction(
        db_session,
        transaction_id="review-filter-review-001",
        risk_tier="REVIEW",
        decision_at=base_time - timedelta(hours=12),
    )

    for prediction in (first, second, third, other_tier):
        await record_review(
            db_session,
            prediction_id=prediction.id,
            actor_user_id=analyst.id,
            review_status="CONFIRMED_FRAUD",
        )

    await db_session.commit()

    params = {
        "review_status": "CONFIRMED_FRAUD",
        "risk_tier": "HIGH_RISK",
        "date_from": (base_time - timedelta(days=4)).isoformat(),
        "date_to": (base_time - timedelta(hours=18)).isoformat(),
        "page": 1,
        "page_size": 2,
    }

    async with make_client(analyst) as client:
        first_response = await client.get("/api/reviews", params=params)
        second_response = await client.get(
            "/api/reviews",
            params={**params, "page": 2},
        )

    assert first_response.status_code == 200
    assert second_response.status_code == 200

    first_page = first_response.json()
    second_page = second_response.json()

    assert first_page["total"] == 3
    assert first_page["page"] == 1
    assert first_page["page_size"] == 2

    assert [
        item["transaction_id"] for item in first_page["items"]
    ] == [
        "review-filter-high-003",
        "review-filter-high-002",
    ]

    assert [
        item["transaction_id"] for item in second_page["items"]
    ] == ["review-filter-high-001"]

    assert all(
        item["risk_tier"] == "HIGH_RISK"
        and item["review_status"] == "CONFIRMED_FRAUD"
        for item in first_page["items"]
    )
