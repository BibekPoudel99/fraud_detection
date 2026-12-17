"""Shared prediction-log filtering for the B1 API and B6 exports."""

from datetime import datetime

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select

from app.constants import REVIEW_STATUSES, RISK_TIERS, TRANSACTION_SOURCES
from app.models import AuditLog, FraudPrediction, Transaction


def validate_prediction_filters(
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    risk_tier: str | None = None,
    transaction_id: str | None = None,
    source: str | None = None,
    review_status: str | None = None,
) -> None:
    """Apply the same filter validation to every prediction-log consumer."""
    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="date_from must be less than or equal to date_to",
        )

    if risk_tier is not None and risk_tier not in RISK_TIERS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid risk_tier",
        )

    if source is not None and source not in TRANSACTION_SOURCES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid source",
        )

    if review_status is not None and review_status not in REVIEW_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid review_status",
        )


def latest_audit_id_subquery():
    """Select the latest audit entry for each prediction."""
    return (
        select(func.max(AuditLog.id))
        .where(AuditLog.prediction_id == FraudPrediction.id)
        .correlate(FraudPrediction)
        .scalar_subquery()
    )


def build_prediction_statement(
    *,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    risk_tier: str | None = None,
    transaction_id: str | None = None,
    account: str | None = None,
    source: str | None = None,
    review_status: str | None = None,
):
    """Build the canonical B1 filtered query, including only the latest audit row."""
    validate_prediction_filters(
        date_from=date_from,
        date_to=date_to,
        risk_tier=risk_tier,
        transaction_id=transaction_id,
        source=source,
        review_status=review_status,
    )

    latest_audit_id = latest_audit_id_subquery()

    statement = (
        select(FraudPrediction, Transaction, AuditLog)
        .join(
            Transaction,
            Transaction.transaction_id == FraudPrediction.transaction_id,
        )
        .outerjoin(AuditLog, AuditLog.id == latest_audit_id)
    )

    if date_from is not None:
        statement = statement.where(
            FraudPrediction.decision_written_at >= date_from
        )
    if date_to is not None:
        statement = statement.where(
            FraudPrediction.decision_written_at <= date_to
        )
    if risk_tier is not None:
        statement = statement.where(FraudPrediction.risk_tier == risk_tier)
    if transaction_id is not None:
        statement = statement.where(
            Transaction.transaction_id.startswith(
                transaction_id,
                autoescape=True,
            )
        )
    if account is not None:
        statement = statement.where(
            or_(
                Transaction.name_orig == account,
                Transaction.name_dest == account,
            )
        )
    if source is not None:
        statement = statement.where(Transaction.source == source)

    if review_status == "PENDING":
        statement = statement.where(
            or_(
                AuditLog.id.is_(None),
                AuditLog.review_status == "PENDING",
            )
        )
    elif review_status is not None:
        statement = statement.where(AuditLog.review_status == review_status)

    return statement


def prediction_export_row(prediction, transaction, audit) -> tuple:
    """Return the fixed, privacy-conscious export row."""
    return (
        prediction.id,
        transaction.transaction_id,
        transaction.type,
        transaction.amount,
        prediction.risk_tier,
        prediction.fraud_probability,
        prediction.model_version,
        transaction.source,
        prediction.event_ingested_at.isoformat(),
        prediction.decision_written_at.isoformat(),
        audit.review_status if audit else "PENDING",
    )


def protect_spreadsheet_text(value) -> str:
    """Prevent spreadsheet formula execution in untrusted text cells."""
    text_value = str(value)
    if text_value.startswith(("=", "+", "-", "@")):
        return "'" + text_value
    return text_value
