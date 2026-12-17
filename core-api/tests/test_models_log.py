"""Tests for read-only model-version and ETL-run logs."""

from datetime import datetime, timedelta, timezone

import pytest

from app.constants import RoleName
from app.deps import CurrentUser
from app.models import (
    EtlRun,
    FraudPrediction,
    ModelVersion,
    Role,
    Transaction,
    User,
)


async def create_user(db_session, role_name, email):
    from sqlalchemy import select

    role = await db_session.scalar(
        select(Role).where(Role.name == role_name.value)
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


async def create_model(db_session, version):
    model = ModelVersion(
        version=version,
        algorithm="test-random-forest",
        hyperparameters={"n_estimators": 25, "max_depth": 5},
        library_versions={"scikit-learn": "test-version"},
        feature_schema_version="1.0.0",
        threshold_review=0.5,
        threshold_high_risk=0.9,
        metrics={"precision": 0.98, "recall": 0.95},
        artifact_path=f"test-artifacts/{version}.joblib",
    )
    db_session.add(model)
    await db_session.flush()
    return model


async def create_prediction(db_session, version, transaction_id, risk_tier):
    transaction = Transaction(
        transaction_id=transaction_id,
        step=1,
        type="TRANSFER",
        amount=1000.0,
        name_orig="MODEL_LOG_ORIGIN",
        oldbalance_org=1500.0,
        newbalance_orig=500.0,
        name_dest="MODEL_LOG_DEST",
        oldbalance_dest=0.0,
        newbalance_dest=1000.0,
        source="replay",
        owner_user_id=None,
    )
    db_session.add(transaction)
    await db_session.flush()

    now = datetime.now(timezone.utc)
    prediction = FraudPrediction(
        transaction_id=transaction.transaction_id,
        model_version=version,
        fraud_probability={
            "APPROVE": 0.1,
            "REVIEW": 0.7,
            "HIGH_RISK": 0.95,
        }[risk_tier],
        risk_tier=risk_tier,
        threshold_review=0.5,
        threshold_high_risk=0.9,
        features={"test_feature": 1.0},
        inference_ms=1.5,
        event_ingested_at=now - timedelta(seconds=1),
        decision_written_at=now,
    )
    db_session.add(prediction)
    await db_session.flush()
    return prediction


@pytest.mark.anyio
async def test_model_list_returns_metadata_and_risk_tier_counts(
    make_client, db_session
):
    analyst = await create_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "model-log-list@example.test",
    )
    model = await create_model(db_session, "model-log-test-v1")

    await create_prediction(
        db_session, model.version, "model-log-approve-001", "APPROVE"
    )
    await create_prediction(
        db_session, model.version, "model-log-review-001", "REVIEW"
    )
    await create_prediction(
        db_session, model.version, "model-log-high-001", "HIGH_RISK"
    )
    await create_prediction(
        db_session, model.version, "model-log-high-002", "HIGH_RISK"
    )

    async with make_client(analyst) as client:
        response = await client.get("/api/models")

    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 1
    assert len(payload["items"]) == 1

    item = payload["items"][0]
    assert item["version"] == "model-log-test-v1"
    assert item["algorithm"] == "test-random-forest"
    assert item["hyperparameters"]["n_estimators"] == 25
    assert item["library_versions"]["scikit-learn"] == "test-version"
    assert item["feature_schema_version"] == "1.0.0"
    assert item["threshold_review"] == 0.5
    assert item["threshold_high_risk"] == 0.9
    assert item["metrics"]["precision"] == 0.98
    assert item["artifact_path"] == "test-artifacts/model-log-test-v1.joblib"
    assert item["prediction_counts"] == {
        "APPROVE": 1,
        "REVIEW": 1,
        "HIGH_RISK": 2,
    }
    assert item["prediction_count"] == 4
    assert item["created_at"] is not None


@pytest.mark.anyio
async def test_model_detail_returns_counts_and_unknown_version_is_404(
    make_client, db_session
):
    admin = await create_user(
        db_session,
        RoleName.ADMIN,
        "model-log-detail@example.test",
    )
    model = await create_model(db_session, "model-log-detail-v1")
    await create_prediction(
        db_session, model.version, "model-log-detail-001", "HIGH_RISK"
    )

    async with make_client(admin) as client:
        response = await client.get(
            f"/api/models/{model.version}"
        )
        missing_response = await client.get(
            "/api/models/no-such-model-version"
        )

    assert response.status_code == 200
    assert response.json()["version"] == model.version
    assert response.json()["prediction_counts"]["HIGH_RISK"] == 1
    assert response.json()["prediction_count"] == 1
    assert missing_response.status_code == 404


@pytest.mark.anyio
async def test_etl_runs_filter_and_paginate_newest_first(
    make_client, db_session
):
    analyst = await create_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "etl-log-list@example.test",
    )
    base_time = datetime.now(timezone.utc)

    db_session.add_all(
        [
            EtlRun(
                kind="replay_priming",
                feature_schema_version="1.0.0",
                status="ok",
                started_at=base_time,
                finished_at=base_time + timedelta(seconds=5),
                details={"source": "PaySim", "rows": 100},
            ),
            EtlRun(
                kind="batch_feature_build",
                feature_schema_version="1.0.0",
                status="failed",
                started_at=base_time + timedelta(seconds=10),
                finished_at=base_time + timedelta(seconds=12),
                details={"reason": "test failure"},
            ),
            EtlRun(
                kind="replay_priming",
                feature_schema_version="1.0.0",
                status="ok",
                started_at=base_time + timedelta(seconds=20),
                finished_at=base_time + timedelta(seconds=25),
                details={"source": "PaySim", "rows": 200},
            ),
        ]
    )
    await db_session.flush()

    async with make_client(analyst) as client:
        page_response = await client.get(
            "/api/etl-runs",
            params={"page": 1, "page_size": 2},
        )
        filtered_response = await client.get(
            "/api/etl-runs",
            params={"kind": "replay_priming", "status": "ok"},
        )
        failed_response = await client.get(
            "/api/etl-runs",
            params={"status": "failed"},
        )

    assert page_response.status_code == 200
    page = page_response.json()
    assert page["total"] == 3
    assert page["page"] == 1
    assert page["page_size"] == 2
    assert len(page["items"]) == 2
    assert page["items"][0]["started_at"] > page["items"][1]["started_at"]

    assert filtered_response.status_code == 200
    filtered = filtered_response.json()
    assert filtered["total"] == 2
    assert all(item["kind"] == "replay_priming" for item in filtered["items"])
    assert all(item["status"] == "ok" for item in filtered["items"])
    assert all("details" in item for item in filtered["items"])

    assert failed_response.status_code == 200
    assert failed_response.json()["total"] == 1
    assert failed_response.json()["items"][0]["status"] == "failed"


@pytest.mark.anyio
async def test_model_and_etl_log_routes_are_read_only(
    make_client, db_session
):
    admin = await create_user(
        db_session,
        RoleName.ADMIN,
        "model-log-readonly@example.test",
    )

    async with make_client(admin) as client:
        model_post = await client.post("/api/models", json={})
        model_put = await client.put(
            "/api/models/read-only-version", json={}
        )
        model_delete = await client.delete(
            "/api/models/read-only-version"
        )
        etl_post = await client.post("/api/etl-runs", json={})
        etl_put = await client.put("/api/etl-runs", json={})
        etl_delete = await client.delete("/api/etl-runs")

    assert model_post.status_code == 405
    assert model_put.status_code == 405
    assert model_delete.status_code == 405
    assert etl_post.status_code == 405
    assert etl_put.status_code == 405
    assert etl_delete.status_code == 405
