"""Tests for prediction, reporting, export, and model-log read APIs."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.constants import RoleName
from app.deps import CurrentUser
from app.models import (
    AuditLog,
    EtlRun,
    FraudPrediction,
    ModelVersion,
    Role,
    Transaction,
    User,
)


async def add_actor(db_session, role_name: RoleName) -> CurrentUser:
    role = await db_session.scalar(select(Role).where(Role.name == role_name.value))
    if role is None:
        role = Role(name=role_name.value)
        db_session.add(role)
        await db_session.flush()
    user = User(
        email=f"read-api-{role_name.value}@example.com",
        password_hash="test-only-password-hash",
        role_id=role.id,
    )
    db_session.add(user)
    await db_session.flush()
    return CurrentUser(id=user.id, email=user.email, role=role_name.value)


async def seed_prediction_data(db_session):
    model = ModelVersion(
        version="read-api-v1",
        algorithm="test",
        hyperparameters={},
        library_versions={},
        feature_schema_version="1.0.0",
        threshold_review=0.5,
        threshold_high_risk=0.9,
        metrics={"validation": {"pr_auc": 0.9}, "test": {"pr_auc": 0.8}},
        artifact_path="models/read-api-v1.joblib",
    )
    db_session.add(model)
    await db_session.flush()
    now = datetime.now(timezone.utc)
    rows = []
    for suffix, tier, probability, origin in (
        ("one", "HIGH_RISK", 0.95, "+SUM(1,1)"),
        ("two", "REVIEW", 0.7, "ORIGIN_002"),
    ):
        transaction = Transaction(
            transaction_id=f"read-api-{suffix}",
            type="TRANSFER",
            amount=100.0,
            name_orig=origin,
            name_dest="DEST_001",
            source="replay",
        )
        db_session.add(transaction)
        await db_session.flush()
        prediction = FraudPrediction(
            transaction_id=transaction.transaction_id,
            model_version=model.version,
            fraud_probability=probability,
            risk_tier=tier,
            threshold_review=0.5,
            threshold_high_risk=0.9,
            features={"private_feature": 1.0},
            inference_ms=2.0,
            event_ingested_at=now - timedelta(milliseconds=10),
            decision_written_at=now,
        )
        db_session.add(prediction)
        await db_session.flush()
        rows.append((transaction, prediction))
    return model, rows


@pytest.mark.anyio
async def test_prediction_log_filters_latest_review_and_omits_features(
    make_client, db_session
):
    analyst = await add_actor(db_session, RoleName.FRAUD_ANALYST)
    _, rows = await seed_prediction_data(db_session)
    db_session.add(
        AuditLog(
            prediction_id=rows[0][1].id,
            actor_user_id=analyst.id,
            review_status="FALSE_POSITIVE",
        )
    )
    await db_session.commit()

    async with make_client(analyst) as client:
        all_rows = await client.get("/api/predictions")
        filtered = await client.get(
            "/api/predictions",
            params={
                "risk_tier": "HIGH_RISK",
                "account": "sum",
                "review_status": "FALSE_POSITIVE",
            },
        )

    assert all_rows.status_code == 200
    assert all_rows.json()["total"] == 2
    assert "features" not in all_rows.json()["items"][0]
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["review_status"] == "FALSE_POSITIVE"


@pytest.mark.anyio
async def test_report_summaries_include_counts_and_latency_note(
    make_client, db_session
):
    analyst = await add_actor(db_session, RoleName.FRAUD_ANALYST)
    await seed_prediction_data(db_session)
    await db_session.commit()

    async with make_client(analyst) as client:
        dashboard = await client.get("/api/dashboard/summary")
        report = await client.get("/api/reports/summary")

    assert dashboard.status_code == 200
    assert dashboard.json()["tier_counts"] == {
        "APPROVE": 0,
        "REVIEW": 1,
        "HIGH_RISK": 1,
    }
    assert dashboard.json()["flagged_share"] == 1.0
    assert report.status_code == 200
    assert report.json()["latency"]["count"] == 2
    assert report.json()["latency"]["end_to_end_latency_ms"]["median"] == pytest.approx(
        10.0, abs=1.0
    )
    assert "below" in report.json()["latency"]["note"]
    assert report.json()["model_snapshot"]["version"] == "read-api-v1"


@pytest.mark.anyio
async def test_csv_export_uses_filters_and_escapes_formula_cells(
    make_client, db_session
):
    analyst = await add_actor(db_session, RoleName.FRAUD_ANALYST)
    _, rows = await seed_prediction_data(db_session)
    db_session.add(
        AuditLog(
            prediction_id=rows[0][1].id,
            actor_user_id=analyst.id,
            review_status="FALSE_POSITIVE",
        )
    )
    await db_session.commit()

    async with make_client(analyst) as client:
        response = await client.get(
            "/api/exports/predictions.csv",
            params={"review_status": "FALSE_POSITIVE"},
        )

    assert response.status_code == 200
    assert response.headers["content-disposition"].startswith("attachment;")
    assert response.text.count("\r\n") == 2
    assert "'+SUM(1,1)" in response.text
    assert "private_feature" not in response.text


@pytest.mark.anyio
async def test_model_and_etl_logs_are_read_only(make_client, db_session):
    analyst = await add_actor(db_session, RoleName.FRAUD_ANALYST)
    model, _ = await seed_prediction_data(db_session)
    now = datetime.now(timezone.utc)
    db_session.add(
        EtlRun(
            kind="replay_priming",
            feature_schema_version="1.0.0",
            status="ok",
            started_at=now - timedelta(seconds=2),
            finished_at=now,
            details={"accounts_primed": 10},
        )
    )
    await db_session.commit()

    async with make_client(analyst) as client:
        models = await client.get("/api/models")
        detail = await client.get(f"/api/models/{model.version}")
        runs = await client.get("/api/etl-runs")
        write = await client.post("/api/models")

    assert models.status_code == 200
    assert models.json()["items"][0]["version"] == model.version
    assert detail.status_code == 200
    assert detail.json()["prediction_counts"]["HIGH_RISK"] == 1
    assert runs.status_code == 200
    assert runs.json()["items"][0]["kind"] == "replay_priming"
    assert write.status_code == 405
