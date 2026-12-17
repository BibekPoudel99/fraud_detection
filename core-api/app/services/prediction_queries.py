"""Shared filtering and query construction for analyst prediction views."""

from dataclasses import dataclass
from datetime import datetime

from fastapi import HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.sql import Select
from sqlalchemy.ext.asyncio import AsyncSession

from app.constants import REVIEW_STATUSES, RISK_TIERS, TRANSACTION_SOURCES
from app.models.audit import AuditLog
from app.models.prediction import FraudPrediction
from app.models.transaction import Transaction


@dataclass(frozen=True)
class PredictionFilters:
    date_from: datetime | None = None
    date_to: datetime | None = None
    risk_tier: str | None = None
    transaction_id: str | None = None
    account: str | None = None
    source: str | None = None
    review_status: str | None = None


def prediction_filters(
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    risk_tier: str | None = Query(default=None),
    transaction_id: str | None = Query(default=None, max_length=64),
    account: str | None = Query(default=None, max_length=64),
    source: str | None = Query(default=None),
    review_status: str | None = Query(default=None),
) -> PredictionFilters:
    if date_from is not None and (date_from.tzinfo is None or date_from.utcoffset() is None):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "date_from must include a timezone",
        )
    if date_to is not None and (date_to.tzinfo is None or date_to.utcoffset() is None):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "date_to must include a timezone",
        )
    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "date_from must not be after date_to",
        )
    if risk_tier is not None and risk_tier not in RISK_TIERS:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Invalid risk_tier: {risk_tier}",
        )
    if source is not None and source not in TRANSACTION_SOURCES:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Invalid source: {source}",
        )
    if review_status is not None and review_status not in REVIEW_STATUSES:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Invalid review_status: {review_status}",
        )
    return PredictionFilters(
        date_from=date_from,
        date_to=date_to,
        risk_tier=risk_tier,
        transaction_id=transaction_id.strip() if transaction_id else None,
        account=account.strip() if account else None,
        source=source,
        review_status=review_status,
    )


def latest_audit_id_for_prediction():
    return (
        select(func.max(AuditLog.id))
        .where(AuditLog.prediction_id == FraudPrediction.id)
        .correlate(FraudPrediction)
        .scalar_subquery()
    )


def prediction_statement(filters: PredictionFilters) -> Select:
    statement = (
        select(FraudPrediction, Transaction, AuditLog.review_status)
        .join(
            Transaction,
            Transaction.transaction_id == FraudPrediction.transaction_id,
        )
        .outerjoin(
            AuditLog,
            AuditLog.id == latest_audit_id_for_prediction(),
        )
    )
    if filters.date_from is not None:
        statement = statement.where(
            FraudPrediction.decision_written_at >= filters.date_from
        )
    if filters.date_to is not None:
        statement = statement.where(
            FraudPrediction.decision_written_at <= filters.date_to
        )
    if filters.risk_tier is not None:
        statement = statement.where(FraudPrediction.risk_tier == filters.risk_tier)
    if filters.transaction_id:
        statement = statement.where(
            Transaction.transaction_id.startswith(
                filters.transaction_id, autoescape=True
            )
        )
    if filters.account:
        account = filters.account.lower()
        statement = statement.where(
            or_(
                func.lower(Transaction.name_orig).contains(
                    account, autoescape=True
                ),
                func.lower(Transaction.name_dest).contains(
                    account, autoescape=True
                ),
            )
        )
    if filters.source is not None:
        statement = statement.where(Transaction.source == filters.source)
    if filters.review_status is not None:
        statement = statement.where(
            func.coalesce(AuditLog.review_status, "PENDING")
            == filters.review_status
        )
    return statement


def prediction_item(
    prediction: FraudPrediction,
    transaction: Transaction,
    review_status: str | None,
) -> dict:
    return {
        "id": prediction.id,
        "transaction_id": transaction.transaction_id,
        "type": transaction.type,
        "amount": transaction.amount,
        "risk_tier": prediction.risk_tier,
        "fraud_probability": prediction.fraud_probability,
        "model_version": prediction.model_version,
        "source": transaction.source,
        "review_status": review_status or "PENDING",
        "event_ingested_at": prediction.event_ingested_at,
        "decision_written_at": prediction.decision_written_at,
    }


async def count_predictions(db: AsyncSession, statement: Select) -> int:
    result = await db.scalar(
        select(func.count()).select_from(statement.order_by(None).subquery())
    )
    return result or 0
