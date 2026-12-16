from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.constants import REVIEW_STATUSES
from app.models.audit import AuditLog


async def record_review(
    db: AsyncSession,
    prediction_id: int,
    actor_user_id: int,
    review_status: str,
) -> AuditLog:
    """Add an audit record; the caller controls transaction commit/rollback."""

    if review_status not in REVIEW_STATUSES:
        raise ValueError(
            f"review_status must be one of: {', '.join(REVIEW_STATUSES)}"
        )

    audit = AuditLog(
        prediction_id=prediction_id,
        actor_user_id=actor_user_id,
        review_status=review_status,
    )
    db.add(audit)
    await db.flush()
    await db.refresh(audit)
    return audit


async def set_review_status(
    db: AsyncSession,
    audit_id: int,
    review_status: str,
) -> bool:
    """Update only review_status. Return False when the audit row is absent."""

    if review_status not in REVIEW_STATUSES:
        raise ValueError(
            f"review_status must be one of: {', '.join(REVIEW_STATUSES)}"
        )

    result = await db.execute(
        update(AuditLog)
        .where(AuditLog.id == audit_id)
        .values(review_status=review_status)
        .execution_options(synchronize_session=False)
    )
    return result.rowcount == 1
