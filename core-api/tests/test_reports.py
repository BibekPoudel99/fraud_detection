"""Integration tests for Sprint 2 B5 dashboard and report aggregates."""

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


BASE_TIME = datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc)


async def _create_analyst(db_session):
    role = Role(name=RoleName.FRAUD_ANALYST.value)
    db_session.add(role)
    await db_session.flush()

    user = User(
        email="b5-analyst@example.test",
        password_hash="test-only-password-hash",
        role_id=role.id,
    )
    db_session.add(user)
    await db_session.flush()

    return CurrentUser(
        id=user.id,
        email=user.email,
        role=RoleName.FRAUD_ANALYST.value,
    )


async def _create_model(db_session):
    model = ModelVersion(
        version="b5-report-model-v1",
        algorithm="test-random-forest",
        hyperparameters={"n_estimators": 10},
        library_versions={"scikit-learn": "test"},
        feature_schema_version="1.0.0",
        threshold_review=0.5,
        threshold_high_risk=0.9,
        metrics={
            "validation": {
                "pr_auc": 0.91,
                "review": {"precision": 0.95, "recall": 0.90},
            },
            "test": {
                "pr_auc": 0.89,
                "review": {"precision": 0.94, "recall": 0.88},
            },
        },
        artifact_path="test-artifacts/b5-model.joblib",
    )
    db_session.add(model)
    await db_session.flush()
    return model


async def _create_prediction(
    db_session,
    index,
    *,
    source="replay",
    step=10,
    tier="HIGH_RISK",
    latency_ms=100,
    inference_ms=2.0,
    decision_at=None,
):
    transaction_id = f"B5-REPORT-{index:03d}"
    transaction = Transaction(
        transaction_id=transaction_id,
        step=step,
        type="TRANSFER",
        amount=1000.0 + index,
        name_orig=f"B5-ORIG-{index}",
        oldbalance_org=2000.0,
        newbalance_orig=1000.0,
        name_dest=f"B5-DEST-{index}",
        oldbalance_dest=0.0,
        newbalance_dest=1000.0,
        source=source,
        owner_user_id=None,
    )
    db_session.add(transaction)
    await db_session.flush()

    if decision_at is None:
        decision_at = BASE_TIME + timedelta(minutes=index)
    prediction = FraudPrediction(
        transaction_id=transaction_id,
        model_version="b5-report-model-v1",
        fraud_probability=0.95 if tier == "HIGH_RISK" else 0.2,
        risk_tier=tier,
        threshold_review=0.5,
        threshold_high_risk=0.9,
        features={"test_feature": float(index)},
        inference_ms=inference_ms,
        event_ingested_at=decision_at - timedelta(milliseconds=latency_ms),
        decision_written_at=decision_at,
    )
    db_session.add(prediction)
    await db_session.flush()
    return prediction


async def _add_audit(db_session, prediction, actor_id, review_status):
    audit = AuditLog(
        prediction_id=prediction.id,
        actor_user_id=actor_id,
        review_status=review_status,
    )
    db_session.add(audit)
    await db_session.flush()
    return audit


@pytest.mark.anyio
async def test_dashboard_and_report_aggregate_known_rows(
    make_client, db_session
):
    analyst = await _create_analyst(db_session)
    await _create_model(db_session)

    first = await _create_prediction(
        db_session, 1, tier="HIGH_RISK", latency_ms=100, inference_ms=2.0
    )
    second = await _create_prediction(
        db_session, 2, tier="REVIEW", latency_ms=200, inference_ms=4.0
    )
    third = await _create_prediction(
        db_session, 3, tier="APPROVE", latency_ms=300, inference_ms=6.0
    )
    fourth = await _create_prediction(
        db_session,
        4,
        source="batch_upload",
        step=13,
        tier="HIGH_RISK",
        latency_ms=900,
        inference_ms=8.0,
    )

    await _add_audit(db_session, first, analyst.id, "CONFIRMED_FRAUD")
    await _add_audit(db_session, first, analyst.id, "FALSE_POSITIVE")
    await _add_audit(db_session, second, analyst.id, "CONFIRMED_FRAUD")

    async with make_client(analyst) as client:
        dashboard_response = await client.get(
            "/api/dashboard/summary",
            params={
                "date_from": "2026-12-16T09:59:00Z",
                "date_to": "2026-12-16T10:10:00Z",
            },
        )
        report_response = await client.get(
            "/api/reports/summary",
            params={
                "date_from": "2026-12-16T09:59:00Z",
                "date_to": "2026-12-16T10:10:00Z",
            },
        )

    assert dashboard_response.status_code == 200
    assert report_response.status_code == 200

    dashboard = dashboard_response.json()
    assert dashboard["total_predictions"] == 4
    assert dashboard["prediction_counts"] == {
        "APPROVE": 1,
        "REVIEW": 1,
        "HIGH_RISK": 2,
    }
    assert dashboard["flagged_count"] == 3
    assert dashboard["flagged_share"] == pytest.approx(0.75)
    assert dashboard["source_counts"] == {
        "replay": 3,
        "batch_upload": 1,
        "customer_submit": 0,
    }
    assert dashboard["review_status_counts"] == {
        "PENDING": 2,
        "CONFIRMED_FRAUD": 1,
        "FALSE_POSITIVE": 1,
    }

    latency = dashboard["replay_latency"]
    assert latency["count"] == 3
    assert latency["decision_latency_ms"]["median"] == pytest.approx(200.0)
    assert latency["decision_latency_ms"]["p95"] == pytest.approx(290.0)
    assert latency["decision_latency_ms"]["max"] == pytest.approx(300.0)
    assert latency["inference_ms"]["median"] == pytest.approx(4.0)
    assert latency["inference_ms"]["p95"] == pytest.approx(5.8)

    assert "not a confirmed fraud rate" in dashboard["flagged_share_label"]
    assert "consumer capacity" in dashboard["note"]
    assert dashboard["trend"]["bucket_type"] == "hour"

    report = report_response.json()
    assert report["model_snapshot"]["version"] == "b5-report-model-v1"
    assert report["model_snapshot"]["threshold_review"] == 0.5
    assert report["model_snapshot"]["threshold_high_risk"] == 0.9
    assert report["model_snapshot"]["validation_metrics"]["pr_auc"] == 0.91
    assert report["model_snapshot"]["test_metrics"]["pr_auc"] == 0.89


@pytest.mark.anyio
async def test_replay_only_trend_uses_step_buckets(make_client, db_session):
    analyst = await _create_analyst(db_session)
    await _create_model(db_session)

    await _create_prediction(
        db_session, 11, step=100, tier="APPROVE"
    )
    await _create_prediction(
        db_session, 12, step=100, tier="REVIEW"
    )
    await _create_prediction(
        db_session, 13, step=101, tier="HIGH_RISK"
    )

    async with make_client(analyst) as client:
        response = await client.get(
            "/api/dashboard/summary",
            params={
                "date_from": "2026-12-16T09:00:00Z",
                "date_to": "2026-12-16T12:00:00Z",
            },
        )

    assert response.status_code == 200
    trend = response.json()["trend"]
    assert trend["bucket_type"] == "step"
    assert trend["items"] == [
        {
            "bucket": 100,
            "total": 2,
            "risk_tier_counts": {
                "APPROVE": 1,
                "REVIEW": 1,
                "HIGH_RISK": 0,
            },
        },
        {
            "bucket": 101,
            "total": 1,
            "risk_tier_counts": {
                "APPROVE": 0,
                "REVIEW": 0,
                "HIGH_RISK": 1,
            },
        },
    ]


@pytest.mark.anyio
async def test_default_reporting_window_is_last_24_hours(
    make_client, db_session
):
    analyst = await _create_analyst(db_session)
    await _create_model(db_session)

    now = datetime.now(timezone.utc)

    await _create_prediction(
        db_session,
        21,
        step=200,
        decision_at=now - timedelta(minutes=10),
    )
    await _create_prediction(
        db_session,
        22,
        step=201,
        decision_at=now - timedelta(minutes=5),
    )
    await _create_prediction(
        db_session,
        23,
        step=202,
        decision_at=now - timedelta(hours=25),
    )

    async with make_client(analyst) as client:
        default_response = await client.get("/api/dashboard/summary")
        wider_response = await client.get(
            "/api/dashboard/summary",
            params={
                "date_from": (now - timedelta(hours=26)).isoformat(),
                "date_to": (now + timedelta(minutes=1)).isoformat(),
            },
        )

    assert default_response.status_code == 200
    default_body = default_response.json()

    assert default_body["total_predictions"] == 2
    assert default_body["source_counts"]["replay"] == 2
    assert default_body["replay_latency"]["count"] == 2
    assert default_body["trend"]["bucket_type"] == "step"
    assert [item["bucket"] for item in default_body["trend"]["items"]] == [
        200,
        201,
    ]
    assert default_body["date_from"] is not None
    assert default_body["date_to"] is not None

    assert wider_response.status_code == 200
    assert wider_response.json()["total_predictions"] == 3


@pytest.mark.anyio
async def test_empty_date_range_returns_zero_aggregates(
    make_client, db_session
):
    analyst = await _create_analyst(db_session)
    await _create_model(db_session)

    async with make_client(analyst) as client:
        response = await client.get(
            "/api/reports/summary",
            params={
                "date_from": "2035-01-01T00:00:00Z",
                "date_to": "2035-01-02T00:00:00Z",
            },
        )

    assert response.status_code == 200
    body = response.json()
    assert body["total_predictions"] == 0
    assert body["prediction_counts"] == {
        "APPROVE": 0,
        "REVIEW": 0,
        "HIGH_RISK": 0,
    }
    assert body["flagged_count"] == 0
    assert body["flagged_share"] == 0
    assert all(value == 0 for value in body["source_counts"].values())
    assert all(value == 0 for value in body["review_status_counts"].values())
    assert body["replay_latency"]["count"] == 0
    assert body["replay_latency"]["decision_latency_ms"] == {
        "median": 0,
        "p95": 0,
        "max": 0,
    }
    assert body["replay_latency"]["inference_ms"] == {
        "median": 0,
        "p95": 0,
    }
    assert body["model_snapshot"]["version"] == "b5-report-model-v1"


@pytest.mark.anyio
async def test_dashboard_and_report_require_admin_or_analyst(
    make_client, db_session
):
    customer = CurrentUser(
        id=999,
        email="b5-customer@example.test",
        role=RoleName.CUSTOMER.value,
    )

    async with make_client(customer) as client:
        dashboard = await client.get("/api/dashboard/summary")
        report = await client.get("/api/reports/summary")

    assert dashboard.status_code == 403
    assert report.status_code == 403

    async with make_client(None) as client:
        dashboard = await client.get("/api/dashboard/summary")
        report = await client.get("/api/reports/summary")

    assert dashboard.status_code == 401
    assert report.status_code == 401


@pytest.mark.anyio
async def test_reporting_rejects_reversed_date_range(
    make_client, db_session
):
    analyst = await _create_analyst(db_session)

    async with make_client(analyst) as client:
        response = await client.get(
            "/api/dashboard/summary",
            params={
                "date_from": "2026-12-17T00:00:00Z",
                "date_to": "2026-12-16T00:00:00Z",
            },
        )

    assert response.status_code == 422
