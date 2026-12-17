"""Analyst fraud review, decision history, and investigation notes."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.constants import REVIEW_STATUSES, RoleName
from app.db import get_db
from app.deps import CurrentUser, require_role
from app.models.audit import AuditLog
from app.services.audit import record_review
from app.models.casework import InvestigationNote
from app.models.prediction import FraudPrediction
from app.models.transaction import Transaction
from app.models.user import User


router = APIRouter(prefix="/api/reviews", tags=["fraud reviews"])

ANALYST_ROLES = (
    RoleName.ADMIN,
    RoleName.FRAUD_ANALYST,
)

REVIEWABLE_SOURCES = ("replay", "batch_upload")
REVIEWABLE_TIERS = ("REVIEW", "HIGH_RISK")
DISCLAIMER_TEXT = (
    "This is a probability-based decision-support estimate, not a fraud "
    "determination. All flagged transactions require human review before "
    "action is taken."
)


class ReviewDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    review_status: str

    @field_validator("review_status")
    @classmethod
    def validate_review_status(cls, value: str) -> str:
        if value not in ("CONFIRMED_FRAUD", "FALSE_POSITIVE"):
            raise ValueError(
                "review_status must be CONFIRMED_FRAUD or FALSE_POSITIVE"
            )
        return value


class InvestigationNoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: str = Field(min_length=1, max_length=5000)

    @field_validator("body")
    @classmethod
    def validate_body(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Note cannot be empty")
        return value


def latest_audit_id_subquery():
    return (
        select(func.max(AuditLog.id))
        .where(AuditLog.prediction_id == FraudPrediction.id)
        .correlate(FraudPrediction)
        .scalar_subquery()
    )


@router.get("")
async def list_review_queue(
    review_status: str | None = Query(default=None),
    risk_tier: str | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    user: CurrentUser = Depends(require_role(*ANALYST_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    """List REVIEW and HIGH_RISK predictions with optional filters and pagination."""

    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="date_from must be less than or equal to date_to",
        )

    if review_status is not None and review_status not in REVIEW_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid review_status: {review_status}",
        )
    if risk_tier is not None and risk_tier not in REVIEWABLE_TIERS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid risk_tier for review queue: {risk_tier}",
        )

    latest_audit_id = latest_audit_id_subquery()

    base_stmt = (
        select(FraudPrediction, Transaction, AuditLog)
        .join(
            Transaction,
            Transaction.transaction_id == FraudPrediction.transaction_id,
        )
        .outerjoin(AuditLog, AuditLog.id == latest_audit_id)
        .where(Transaction.source.in_(REVIEWABLE_SOURCES))
    )

    if risk_tier is not None:
        base_stmt = base_stmt.where(FraudPrediction.risk_tier == risk_tier)
    else:
        base_stmt = base_stmt.where(FraudPrediction.risk_tier.in_(REVIEWABLE_TIERS))

    if review_status is None or review_status == "PENDING":
        base_stmt = base_stmt.where(
            (AuditLog.id.is_(None)) | (AuditLog.review_status == "PENDING")
        )
    else:
        base_stmt = base_stmt.where(AuditLog.review_status == review_status)

    if date_from is not None:
        base_stmt = base_stmt.where(FraudPrediction.decision_written_at >= date_from)
    if date_to is not None:
        base_stmt = base_stmt.where(FraudPrediction.decision_written_at <= date_to)

    total = await db.scalar(
        select(func.count()).select_from(base_stmt.order_by(None).subquery())
    )

    offset = (page - 1) * page_size
    statement = (
        base_stmt.order_by(
            FraudPrediction.decision_written_at.desc(),
            FraudPrediction.id.desc(),
        )
        .limit(page_size)
        .offset(offset)
    )

    result = await db.execute(statement)
    rows = result.all()

    return {
        "items": [
            {
                "prediction_id": prediction.id,
                "transaction_id": transaction.transaction_id,
                "type": transaction.type,
                "amount": transaction.amount,
                "name_orig": transaction.name_orig,
                "name_dest": transaction.name_dest,
                "fraud_probability": prediction.fraud_probability,
                "risk_tier": prediction.risk_tier,
                "model_version": prediction.model_version,
                "source": transaction.source,
                "review_status": (
                    audit.review_status if audit else "PENDING"
                ),
                "decision_written_at": prediction.decision_written_at,
            }
            for prediction, transaction, audit in rows
        ],
        "total": total or 0,
        "page": page,
        "page_size": page_size,
    }


@router.get("/{prediction_id}")
async def get_review_detail(
    prediction_id: int,
    user: CurrentUser = Depends(require_role(*ANALYST_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    """Inspect one prediction, its transaction, and full decision history."""

    statement = (
        select(FraudPrediction, Transaction)
        .join(
            Transaction,
            Transaction.transaction_id == FraudPrediction.transaction_id,
        )
        .where(FraudPrediction.id == prediction_id)
        .where(Transaction.source.in_(REVIEWABLE_SOURCES))
    )

    result = await db.execute(statement)
    row = result.one_or_none()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Review prediction not found",
        )

    prediction, transaction = row

    history_rows = (
        await db.execute(
            select(AuditLog, User.email)
            .join(User, User.id == AuditLog.actor_user_id)
            .where(AuditLog.prediction_id == prediction.id)
            .order_by(AuditLog.created_at.asc(), AuditLog.id.asc())
        )
    ).all()

    audit_history = [
        {
            "audit_id": entry.id,
            "actor_user_id": entry.actor_user_id,
            "actor_email": actor_email,
            "review_status": entry.review_status,
            "created_at": entry.created_at,
        }
        for entry, actor_email in history_rows
    ]
    latest_audit = audit_history[-1] if audit_history else None

    return {
        "prediction_id": prediction.id,
        "transaction": {
            "transaction_id": transaction.transaction_id,
            "step": transaction.step,
            "type": transaction.type,
            "amount": transaction.amount,
            "name_orig": transaction.name_orig,
            "oldbalance_org": transaction.oldbalance_org,
            "newbalance_orig": transaction.newbalance_orig,
            "name_dest": transaction.name_dest,
            "oldbalance_dest": transaction.oldbalance_dest,
            "newbalance_dest": transaction.newbalance_dest,
            "source": transaction.source,
            "created_at": transaction.created_at,
        },
        "prediction": {
            "model_version": prediction.model_version,
            "fraud_probability": prediction.fraud_probability,
            "risk_tier": prediction.risk_tier,
            "threshold_review": prediction.threshold_review,
            "threshold_high_risk": prediction.threshold_high_risk,

            "inference_ms": prediction.inference_ms,
            "event_ingested_at": prediction.event_ingested_at,
            "decision_written_at": prediction.decision_written_at,
        },
        "review_status": (
            latest_audit["review_status"] if latest_audit else "PENDING"
        ),
        "audit": latest_audit,
        "audit_history": audit_history,
        "disclaimer": DISCLAIMER_TEXT,
    }


@router.post("/{prediction_id}/decision", status_code=201)
async def record_review_decision(
    prediction_id: int,
    payload: ReviewDecisionRequest,
    user: CurrentUser = Depends(require_role(*ANALYST_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    """Append an analyst decision to the audit history."""

    result = await db.execute(
        select(FraudPrediction, Transaction)
        .join(
            Transaction,
            Transaction.transaction_id == FraudPrediction.transaction_id,
        )
        .where(FraudPrediction.id == prediction_id)
        .where(Transaction.source.in_(REVIEWABLE_SOURCES))
    )

    row = result.one_or_none()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Review prediction not found",
        )

    prediction, transaction = row

    if prediction.risk_tier == "APPROVE":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="APPROVE predictions cannot enter the review workflow",
        )

    try:
        audit = await record_review(
            db=db,
            prediction_id=prediction.id,
            actor_user_id=user.id,
            review_status=payload.review_status,
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise

    return {
        "audit_id": audit.id,
        "prediction_id": prediction.id,
        "transaction_id": transaction.transaction_id,
        "actor_user_id": user.id,
        "review_status": audit.review_status,
        "created_at": audit.created_at,
    }


@router.get("/{prediction_id}/notes")
async def list_investigation_notes(
    prediction_id: int,
    user: CurrentUser = Depends(require_role(*ANALYST_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    """List notes associated with a prediction's transaction."""

    result = await db.execute(
        select(FraudPrediction.transaction_id)
        .join(
            Transaction,
            Transaction.transaction_id == FraudPrediction.transaction_id,
        )
        .where(FraudPrediction.id == prediction_id)
        .where(Transaction.source.in_(REVIEWABLE_SOURCES))
    )

    transaction_id = result.scalar_one_or_none()

    if transaction_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Review prediction not found",
        )

    notes_result = await db.execute(
        select(InvestigationNote)
        .where(InvestigationNote.transaction_id == transaction_id)
        .order_by(InvestigationNote.created_at.asc())
    )

    return {
        "transaction_id": transaction_id,
        "items": [
            {
                "id": note.id,
                "author_user_id": note.author_user_id,
                "body": note.body,
                "created_at": note.created_at,
                "updated_at": note.updated_at,
            }
            for note in notes_result.scalars().all()
        ],
    }


@router.post(
    "/{prediction_id}/notes",
    status_code=status.HTTP_201_CREATED,
)
async def add_investigation_note(
    prediction_id: int,
    payload: InvestigationNoteRequest,
    user: CurrentUser = Depends(require_role(*ANALYST_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    """Add an investigation note to the prediction's transaction."""

    result = await db.execute(
        select(FraudPrediction.transaction_id)
        .join(
            Transaction,
            Transaction.transaction_id == FraudPrediction.transaction_id,
        )
        .where(FraudPrediction.id == prediction_id)
        .where(Transaction.source.in_(REVIEWABLE_SOURCES))
    )

    transaction_id = result.scalar_one_or_none()

    if transaction_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Review prediction not found",
        )

    note = InvestigationNote(
        transaction_id=transaction_id,
        author_user_id=user.id,
        body=payload.body,
    )

    try:
        db.add(note)
        await db.commit()
        await db.refresh(note)
    except Exception:
        await db.rollback()
        raise

    return {
        "id": note.id,
        "transaction_id": note.transaction_id,
        "author_user_id": note.author_user_id,
        "body": note.body,
        "created_at": note.created_at,
        "updated_at": note.updated_at,
    }
