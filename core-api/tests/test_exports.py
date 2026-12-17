"""Tests for filtered CSV and XLSX prediction exports."""

import csv
import io
from datetime import datetime, timedelta, timezone

import pytest
from openpyxl import load_workbook
from sqlalchemy import select

from app.constants import RoleName
from app.deps import CurrentUser
from app.models import FraudPrediction, ModelVersion, Role, Transaction, User


async def create_export_user(db_session, role_name, email):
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


async def create_export_prediction(
    db_session,
    transaction_id,
    *,
    risk_tier="HIGH_RISK",
    source="replay",
    decision_at=None,
):
    version = "prediction-export-test-v1"
    model = await db_session.get(ModelVersion, version)

    if model is None:
        model = ModelVersion(
            version=version,
            algorithm="test-random-forest",
            hyperparameters={"n_estimators": 10},
            library_versions={"scikit-learn": "test"},
            feature_schema_version="1.0.0",
            threshold_review=0.5,
            threshold_high_risk=0.9,
            metrics={"precision": 0.99},
            artifact_path="test-artifacts/export-model.joblib",
        )
        db_session.add(model)
        await db_session.flush()

    transaction = Transaction(
        transaction_id=transaction_id,
        step=1,
        type="TRANSFER",
        amount=2500.0,
        name_orig="EXPORT_ORIGIN",
        oldbalance_org=3000.0,
        newbalance_orig=500.0,
        name_dest="EXPORT_DEST",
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
        model_version=version,
        fraud_probability=0.95 if risk_tier == "HIGH_RISK" else 0.2,
        risk_tier=risk_tier,
        threshold_review=0.5,
        threshold_high_risk=0.9,
        features={"private_feature": 123.0},
        inference_ms=2.5,
        event_ingested_at=decision_at - timedelta(seconds=1),
        decision_written_at=decision_at,
    )
    db_session.add(prediction)
    await db_session.flush()
    return prediction


@pytest.mark.anyio
async def test_csv_export_has_fixed_header_and_applies_filters(
    make_client, db_session
):
    analyst = await create_export_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "export-csv-analyst@example.test",
    )
    await create_export_prediction(
        db_session,
        "export-csv-high-risk",
        risk_tier="HIGH_RISK",
    )
    await create_export_prediction(
        db_session,
        "export-csv-approved",
        risk_tier="APPROVE",
        source="batch_upload",
    )

    async with make_client(analyst) as client:
        response = await client.get(
            "/api/exports/predictions.csv",
            params={"risk_tier": "APPROVE", "source": "batch_upload"},
        )

    assert response.status_code == 200
    rows = list(csv.reader(io.StringIO(response.text)))
    assert rows[0] == [
        "prediction_id",
        "transaction_id",
        "transaction_type",
        "amount",
        "risk_tier",
        "fraud_probability",
        "model_version",
        "source",
        "event_ingested_at",
        "decision_written_at",
        "review_status",
    ]
    assert len(rows) == 2
    assert rows[1][1] == "export-csv-approved"
    assert rows[1][4] == "APPROVE"
    assert rows[1][7] == "batch_upload"
    assert "features" not in rows[0]
    assert "password" not in response.text.lower()
    assert "session" not in response.text.lower()
    assert "attachment;" in response.headers["content-disposition"]
    assert ".csv" in response.headers["content-disposition"]


@pytest.mark.anyio
async def test_csv_and_xlsx_exports_protect_formula_injection(
    make_client, db_session
):
    analyst = await create_export_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "export-injection-analyst@example.test",
    )
    await create_export_prediction(db_session, "=2+3")

    async with make_client(analyst) as client:
        csv_response = await client.get("/api/exports/predictions.csv")
        xlsx_response = await client.get("/api/exports/predictions.xlsx")

    assert csv_response.status_code == 200
    csv_rows = list(csv.reader(io.StringIO(csv_response.text)))
    assert csv_rows[1][1] == "'=2+3"

    assert xlsx_response.status_code == 200
    workbook = load_workbook(io.BytesIO(xlsx_response.content), read_only=True)
    worksheet = workbook["Predictions"]
    xlsx_rows = list(worksheet.iter_rows(values_only=True))
    assert xlsx_rows[0][1] == "transaction_id"
    assert xlsx_rows[1][1] == "'=2+3"

    cell = worksheet["B2"]
    assert cell.data_type != "f"
    workbook.close()

    assert "attachment;" in xlsx_response.headers["content-disposition"]
    assert ".xlsx" in xlsx_response.headers["content-disposition"]


@pytest.mark.anyio
async def test_xlsx_export_contains_only_filtered_rows(
    make_client, db_session
):
    analyst = await create_export_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "export-xlsx-analyst@example.test",
    )
    await create_export_prediction(
        db_session,
        "export-xlsx-one",
        risk_tier="APPROVE",
    )
    await create_export_prediction(
        db_session,
        "export-xlsx-two",
        risk_tier="HIGH_RISK",
    )

    async with make_client(analyst) as client:
        response = await client.get(
            "/api/exports/predictions.xlsx",
            params={"risk_tier": "HIGH_RISK"},
        )

    assert response.status_code == 200
    workbook = load_workbook(io.BytesIO(response.content), read_only=True)
    rows = list(workbook["Predictions"].iter_rows(values_only=True))
    workbook.close()

    assert len(rows) == 2
    assert rows[1][1] == "export-xlsx-two"
    assert rows[1][4] == "HIGH_RISK"


@pytest.mark.anyio
async def test_exports_reject_customer_and_anonymous_users(
    make_client, db_session
):
    customer = await create_export_user(
        db_session,
        RoleName.CUSTOMER,
        "export-customer@example.test",
    )

    async with make_client(customer) as client:
        customer_csv = await client.get("/api/exports/predictions.csv")
        customer_xlsx = await client.get("/api/exports/predictions.xlsx")

    async with make_client() as client:
        anonymous_csv = await client.get("/api/exports/predictions.csv")
        anonymous_xlsx = await client.get("/api/exports/predictions.xlsx")

    assert customer_csv.status_code == 403
    assert customer_xlsx.status_code == 403
    assert anonymous_csv.status_code == 401
    assert anonymous_xlsx.status_code == 401


@pytest.mark.anyio
async def test_export_row_cap_returns_clear_422(
    make_client, db_session, monkeypatch
):
    from app.routers import exports

    analyst = await create_export_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "export-cap-analyst@example.test",
    )
    await create_export_prediction(db_session, "export-cap-one")

    monkeypatch.setattr(exports, "MAX_EXPORT_ROWS", 0)

    async with make_client(analyst) as client:
        csv_response = await client.get("/api/exports/predictions.csv")
        xlsx_response = await client.get("/api/exports/predictions.xlsx")

    assert csv_response.status_code == 422
    assert xlsx_response.status_code == 422
    assert "exceeding" in csv_response.json()["detail"].lower()
    assert "narrow the filters" in xlsx_response.json()["detail"].lower()
