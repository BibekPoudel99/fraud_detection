
"""Unit tests for Flow C PaySim CSV validation."""

import pandas as pd
import pytest
from fastapi import HTTPException

from app.routers.batch_uploads import (
    MAX_UPLOAD_ROWS,
    REQUIRED_COLUMNS,
    _read_csv,
    _validate_rows,
)


def valid_csv_frame():
    return pd.DataFrame(
        {
            "step": [1, 2],
            "type": ["TRANSFER", "CASH_OUT"],
            "amount": [100.0, 200.0],
            "nameOrig": ["CUSTOMER_1", "CUSTOMER_2"],
            "oldbalanceOrg": [500.0, 300.0],
            "newbalanceOrig": [400.0, 100.0],
            "nameDest": ["MERCHANT_1", "MERCHANT_2"],
            "oldbalanceDest": [0.0, 100.0],
            "newbalanceDest": [100.0, 300.0],
        }
    )


def test_valid_paysim_csv_is_accepted():
    frame = valid_csv_frame()

    parsed = _read_csv(frame.to_csv(index=False).encode())

    assert len(parsed) == 2
    assert set(parsed.columns) == REQUIRED_COLUMNS


@pytest.mark.parametrize(
    "label_column",
    ["isFraud", "isFlaggedFraud"],
)
def test_fraud_label_columns_are_rejected(label_column):
    frame = valid_csv_frame()
    frame[label_column] = 0

    with pytest.raises(HTTPException) as exc:
        _read_csv(frame.to_csv(index=False).encode())

    assert exc.value.status_code == 422
    assert label_column in exc.value.detail


def test_missing_required_column_is_rejected():
    frame = valid_csv_frame().drop(columns=["nameDest"])

    with pytest.raises(HTTPException) as exc:
        _read_csv(frame.to_csv(index=False).encode())

    assert exc.value.status_code == 422
    assert "nameDest" in exc.value.detail


def test_unexpected_column_is_rejected():
    frame = valid_csv_frame()
    frame["unexpected_column"] = "value"

    with pytest.raises(HTTPException) as exc:
        _read_csv(frame.to_csv(index=False).encode())

    assert exc.value.status_code == 422
    assert "unexpected_column" in exc.value.detail


def test_empty_csv_is_rejected():
    frame = valid_csv_frame().iloc[0:0]

    with pytest.raises(HTTPException) as exc:
        _read_csv(frame.to_csv(index=False).encode())

    assert exc.value.status_code == 422


def test_duplicate_columns_are_rejected():
    csv_content = (
        "step,step,type,amount,nameOrig,oldbalanceOrg,newbalanceOrig,"
        "nameDest,oldbalanceDest,newbalanceDest\n"
        "1,1,TRANSFER,100,A,500,400,B,0,100\n"
    )

    with pytest.raises(HTTPException) as exc:
        _read_csv(csv_content.encode())

    assert exc.value.status_code == 422


def test_row_limit_is_enforced(monkeypatch):
    monkeypatch.setattr(
        "app.routers.batch_uploads.MAX_UPLOAD_ROWS",
        1,
    )

    frame = valid_csv_frame()

    with pytest.raises(HTTPException) as exc:
        _read_csv(frame.to_csv(index=False).encode())

    assert exc.value.status_code == 413


def test_validate_rows_reports_bad_rows_and_caps_details():
    rows = [
        {
            "step": 1,
            "type": "TRANSFER",
            "amount": 100.0,
            "nameOrig": "C1",
            "oldbalanceOrg": 200.0,
            "newbalanceOrig": 100.0,
            "nameDest": "C2",
            "oldbalanceDest": 0.0,
            "newbalanceDest": 100.0,
        },
        {
            "step": 2,
            "type": "INVALID_TYPE",
            "amount": -50.0,
            "nameOrig": "C3",
            "oldbalanceOrg": 200.0,
            "newbalanceOrig": 100.0,
            "nameDest": "C4",
            "oldbalanceDest": 0.0,
            "newbalanceDest": 100.0,
        },
    ]
    valid_indices, rejected_details, rejected_count = _validate_rows(
        pd.DataFrame(rows)
    )

    assert valid_indices == [0]
    assert rejected_count == 1
    assert len(rejected_details) == 1
    assert rejected_details[0]["row"] == 2
    assert rejected_details[0]["error"]


def test_validate_rows_rejects_malformed_numeric_values():
    frame = valid_csv_frame()
    frame["amount"] = frame["amount"].astype(object)
    frame.loc[0, "amount"] = "not-a-number"

    valid_indices, rejected_details, rejected_count = _validate_rows(frame)

    assert valid_indices == [1]
    assert rejected_count == 1
    assert len(rejected_details) == 1
    assert rejected_details[0]["row"] == 1
    assert rejected_details[0]["error"]


# ---------------------------------------------------------------------------
# Database-backed Flow C integration tests
# ---------------------------------------------------------------------------

from sqlalchemy import func, select

from app.constants import RoleName
from app.deps import CurrentUser
from app.models import Role, User, Transaction, FraudPrediction
from app.models.prediction import ModelVersion
from shared.schemas.predict import Prediction, PredictResponse, Thresholds


TEST_MODEL_VERSION = "random-forest-v1.0.0"
TEST_SCHEMA_VERSION = "1.0.0"


async def create_batch_test_user(db_session, role_name, email):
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


async def register_batch_test_model(db_session):
    existing = await db_session.get(
        ModelVersion,
        TEST_MODEL_VERSION,
    )
    if existing is not None:
        return

    db_session.add(
        ModelVersion(
            version=TEST_MODEL_VERSION,
            algorithm="test",
            hyperparameters={},
            library_versions={},
            feature_schema_version=TEST_SCHEMA_VERSION,
            threshold_review=0.5,
            threshold_high_risk=0.9,
            metrics=None,
            artifact_path="test-only",
        )
    )
    await db_session.commit()


def make_batch_csv(row_count=2):
    rows = []
    for index in range(row_count):
        rows.append(
            {
                "step": index + 1,
                "type": "TRANSFER",
                "amount": 100.0 + index,
                "nameOrig": f"ORIGIN_{index}",
                "oldbalanceOrg": 500.0,
                "newbalanceOrig": 400.0 - index,
                "nameDest": f"DEST_{index}",
                "oldbalanceDest": 0.0,
                "newbalanceDest": 100.0 + index,
            }
        )

    return pd.DataFrame(rows).to_csv(index=False).encode()


def fake_inference_response(payload):
    return PredictResponse(
        model_version=TEST_MODEL_VERSION,
        feature_schema_version=TEST_SCHEMA_VERSION,
        thresholds=Thresholds(
            review=0.5,
            high_risk=0.9,
        ),
        predictions=[
            Prediction(
                transaction_id=item.transaction_id,
                fraud_probability=0.1,
                risk_tier="APPROVE",
            )
            for item in payload.instances
        ],
        inference_ms=1.25,
    )


@pytest.mark.anyio
async def test_analyst_batch_upload_persists_transactions_and_predictions(
    make_client,
    db_session,
    monkeypatch,
):
    from app.routers import batch_uploads

    analyst = await create_batch_test_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "batch-analyst-upload@example.com",
    )
    await register_batch_test_model(db_session)

    async def fake_request_inference(client, payload):
        return fake_inference_response(payload)

    monkeypatch.setattr(
        batch_uploads,
        "_request_inference",
        fake_request_inference,
    )

    async with make_client(analyst) as client:
        response = await client.post(
            "/api/batch-uploads",
            files={
                "file": (
                    "transactions.csv",
                    make_batch_csv(2),
                    "text/csv",
                )
            },
        )

    assert response.status_code == 201, response.text

    body = response.json()
    assert body["status"] == "completed"
    assert body["total_rows"] == 2
    assert body["scored_rows"] == 2
    assert body["skipped_rows"] == 0
    assert body["rejected_rows"] == 0
    assert body["rejected"] == []
    assert body["model_version"] == TEST_MODEL_VERSION
    assert body["risk_tier_counts"]["APPROVE"] == 2

    transactions = (
        await db_session.scalars(
            select(Transaction).where(
                Transaction.source == "batch_upload"
            )
        )
    ).all()

    predictions = (
        await db_session.scalars(
            select(FraudPrediction).where(
                FraudPrediction.model_version == TEST_MODEL_VERSION
            )
        )
    ).all()

    assert len(transactions) == 2
    assert len(predictions) == 2
    assert all(row.owner_user_id == analyst.id for row in transactions)
    assert all(row.source == "batch_upload" for row in transactions)


@pytest.mark.anyio
async def test_batch_upload_sorts_chronologically_and_stably(
    make_client,
    db_session,
    monkeypatch,
):
    from app.routers import batch_uploads

    analyst = await create_batch_test_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "batch-stable-order@example.com",
    )
    await register_batch_test_model(db_session)

    frame = pd.DataFrame(
        [
            {
                "step": 3,
                "type": "TRANSFER",
                "amount": 103.0,
                "nameOrig": "ORIGIN_STEP3",
                "oldbalanceOrg": 500.0,
                "newbalanceOrig": 397.0,
                "nameDest": "DEST_STEP3",
                "oldbalanceDest": 0.0,
                "newbalanceDest": 103.0,
            },
            {
                "step": 1,
                "type": "TRANSFER",
                "amount": 101.0,
                "nameOrig": "ORIGIN_STEP1_A",
                "oldbalanceOrg": 500.0,
                "newbalanceOrig": 399.0,
                "nameDest": "DEST_STEP1_A",
                "oldbalanceDest": 0.0,
                "newbalanceDest": 101.0,
            },
            {
                "step": 1,
                "type": "TRANSFER",
                "amount": 102.0,
                "nameOrig": "ORIGIN_STEP1_B",
                "oldbalanceOrg": 500.0,
                "newbalanceOrig": 398.0,
                "nameDest": "DEST_STEP1_B",
                "oldbalanceDest": 0.0,
                "newbalanceDest": 102.0,
            },
            {
                "step": 2,
                "type": "TRANSFER",
                "amount": 104.0,
                "nameOrig": "ORIGIN_STEP2",
                "oldbalanceOrg": 500.0,
                "newbalanceOrig": 396.0,
                "nameDest": "DEST_STEP2",
                "oldbalanceDest": 0.0,
                "newbalanceDest": 104.0,
            },
        ]
    )

    captured = {}
    original_builder = batch_uploads.build_feature_table

    def spy_build_feature_table(frame, *, store=None, validate=True):
        captured["steps"] = frame["step"].tolist()
        captured["origins"] = frame["nameOrig"].tolist()
        captured["store"] = store
        captured["validate"] = validate
        return original_builder(frame, store=store, validate=validate)

    async def fake_request_inference(client, payload):
        return fake_inference_response(payload)

    monkeypatch.setattr(
        batch_uploads,
        "build_feature_table",
        spy_build_feature_table,
    )
    monkeypatch.setattr(
        batch_uploads,
        "_request_inference",
        fake_request_inference,
    )

    async with make_client(analyst) as client:
        response = await client.post(
            "/api/batch-uploads",
            files={
                "file": (
                    "unordered-transactions.csv",
                    frame.to_csv(index=False).encode(),
                    "text/csv",
                )
            },
        )

    assert response.status_code == 201, response.text
    assert response.json()["scored_rows"] == 4

    assert captured["steps"] == [1, 1, 2, 3]
    assert captured["origins"] == [
        "ORIGIN_STEP1_A",
        "ORIGIN_STEP1_B",
        "ORIGIN_STEP2",
        "ORIGIN_STEP3",
    ]
    assert captured["store"] is None
    assert captured["validate"] is False


@pytest.mark.anyio
async def test_customer_batch_upload_is_rejected(
    make_client,
    db_session,
):
    customer = await create_batch_test_user(
        db_session,
        RoleName.CUSTOMER,
        "batch-customer-rejected@example.com",
    )

    async with make_client(customer) as client:
        response = await client.post(
            "/api/batch-uploads",
            files={
                "file": (
                    "transactions.csv",
                    make_batch_csv(),
                    "text/csv",
                )
            },
        )

    assert response.status_code == 403


@pytest.mark.anyio
async def test_anonymous_batch_upload_is_rejected(make_client):
    async with make_client() as client:
        response = await client.post(
            "/api/batch-uploads",
            files={
                "file": (
                    "transactions.csv",
                    make_batch_csv(),
                    "text/csv",
                )
            },
        )

    assert response.status_code == 401


@pytest.mark.anyio
async def test_batch_upload_chunks_inference_at_500(
    make_client,
    db_session,
    monkeypatch,
):
    from app.routers import batch_uploads

    analyst = await create_batch_test_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "batch-chunk-analyst@example.com",
    )
    await register_batch_test_model(db_session)

    chunk_sizes = []

    async def fake_request_inference(client, payload):
        chunk_sizes.append(len(payload.instances))
        return fake_inference_response(payload)

    monkeypatch.setattr(
        batch_uploads,
        "_request_inference",
        fake_request_inference,
    )

    async with make_client(analyst) as client:
        response = await client.post(
            "/api/batch-uploads",
            files={
                "file": (
                    "large-transactions.csv",
                    make_batch_csv(501),
                    "text/csv",
                )
            },
        )

    assert response.status_code == 201, response.text
    assert chunk_sizes == [500, 1]
    assert response.json()["scored_rows"] == 501


@pytest.mark.anyio
async def test_inference_failure_does_not_persist_batch_rows(
    make_client,
    db_session,
    monkeypatch,
):
    from fastapi import HTTPException
    from app.routers import batch_uploads

    analyst = await create_batch_test_user(
        db_session,
        RoleName.FRAUD_ANALYST,
        "batch-failure-analyst@example.com",
    )
    await register_batch_test_model(db_session)

    async def failed_inference(client, payload):
        raise HTTPException(
            status_code=503,
            detail="Test inference failure",
        )

    monkeypatch.setattr(
        batch_uploads,
        "_request_inference",
        failed_inference,
    )

    async with make_client(analyst) as client:
        response = await client.post(
            "/api/batch-uploads",
            files={
                "file": (
                    "transactions.csv",
                    make_batch_csv(2),
                    "text/csv",
                )
            },
        )

    assert response.status_code == 503

    transaction_count = await db_session.scalar(
        select(func.count())
        .select_from(Transaction)
        .where(Transaction.source == "batch_upload")
    )
    prediction_count = await db_session.scalar(
        select(func.count())
        .select_from(FraudPrediction)
        .where(FraudPrediction.model_version == TEST_MODEL_VERSION)
    )

    assert transaction_count == 0
    assert prediction_count == 0
