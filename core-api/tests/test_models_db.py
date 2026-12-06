"""Constraint and pagination tests against a REAL, THROWAWAY Postgres.

Set TEST_DATABASE_URL (the database name must contain "test": these tests DROP ALL TABLES):
    docker run --name pg-test -e POSTGRES_PASSWORD=dev -p 5433:5432 -d postgres:16
    docker exec pg-test createdb -U postgres fraud_test
    $env:TEST_DATABASE_URL = "postgresql+asyncpg://postgres:dev@localhost:5433/fraud_test"
Without it every test here is skipped (the `db_session` fixture lives in conftest.py).
"""

from datetime import datetime, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import FraudPrediction, ModelVersion, Role, Transaction
from app.pagination import PageParams, paginate

pytestmark = pytest.mark.anyio


def _txn(tid="t-1", **over) -> Transaction:
    base = dict(
        transaction_id=tid, step=1, type="TRANSFER", amount=10.0, name_orig="C1",
        oldbalance_org=100.0, newbalance_orig=90.0, name_dest="C2", oldbalance_dest=0.0,
        newbalance_dest=10.0, source="replay",
    )
    base.update(over)
    return Transaction(**base)


def _model(version="m-1") -> ModelVersion:
    return ModelVersion(
        version=version, algorithm="logreg", hyperparameters={}, library_versions={},
        feature_schema_version="1.0.0", threshold_review=0.3, threshold_high_risk=0.8,
        artifact_path="data/models/x.joblib",
    )


def _pred(tid="t-1", mv="m-1", tier="REVIEW", p=0.5) -> FraudPrediction:
    now = datetime.now(timezone.utc)
    return FraudPrediction(
        transaction_id=tid, model_version=mv, fraud_probability=p, risk_tier=tier,
        threshold_review=0.3, threshold_high_risk=0.8, features={"a": 1.0}, inference_ms=1.0,
        event_ingested_at=now, decision_written_at=now,
    )


async def test_duplicate_transaction_and_model_version_is_rejected(db_session: AsyncSession):
    db_session.add_all([_txn(), _model()])
    await db_session.commit()
    db_session.add(_pred())
    await db_session.commit()
    db_session.add(_pred())
    with pytest.raises(IntegrityError):
        await db_session.commit()


async def test_bad_source_is_rejected(db_session: AsyncSession):
    db_session.add(_txn(source="made_up"))
    with pytest.raises(IntegrityError):
        await db_session.commit()


async def test_bad_risk_tier_is_rejected(db_session: AsyncSession):
    db_session.add_all([_txn(), _model()])
    await db_session.commit()
    db_session.add(_pred(tier="MAYBE"))
    with pytest.raises(IntegrityError):
        await db_session.commit()


async def test_probability_outside_0_1_is_rejected(db_session: AsyncSession):
    db_session.add_all([_txn(), _model()])
    await db_session.commit()
    db_session.add(_pred(p=1.5))
    with pytest.raises(IntegrityError):
        await db_session.commit()


async def test_pagination_counts_pages(db_session: AsyncSession):
    db_session.add_all([Role(name=f"r{i:02d}") for i in range(25)])
    await db_session.commit()
    stmt = select(Role).order_by(Role.name)
    page2 = await paginate(db_session, stmt, PageParams(page=2, page_size=10))
    assert (page2.total, page2.pages, len(page2.items)) == (25, 3, 10)
    assert page2.items[0].name == "r10"
    last = await paginate(db_session, stmt, PageParams(page=3, page_size=10))
    assert len(last.items) == 5 and not last.has_next and last.has_prev
