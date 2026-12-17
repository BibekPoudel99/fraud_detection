"""Read-only prediction log API for analysts and administrators."""

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.constants import RoleName
from app.db import get_db
from app.deps import CurrentUser, require_role
from app.models import FraudPrediction
from app.pagination import PageParams, page_params
from app.services.prediction_queries import build_prediction_statement

router = APIRouter(
    prefix="/api/predictions",
    tags=["prediction log"],
)


@router.get("")
async def list_predictions(
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    risk_tier: str | None = Query(default=None),
    transaction_id: str | None = Query(default=None, min_length=1, max_length=64),
    account: str | None = Query(default=None, min_length=1, max_length=64),
    source: str | None = Query(default=None),
    review_status: str | None = Query(default=None),
    params: PageParams = Depends(page_params),
    user: CurrentUser = Depends(require_role(RoleName.ADMIN, RoleName.FRAUD_ANALYST)),
    db: AsyncSession = Depends(get_db),
):
    """Search and paginate predictions without exposing their feature vectors."""
    statement = build_prediction_statement(
        date_from=date_from,
        date_to=date_to,
        risk_tier=risk_tier,
        transaction_id=transaction_id,
        account=account,
        source=source,
        review_status=review_status,
    )

    total = await db.scalar(
        select(func.count()).select_from(statement.order_by(None).subquery())
    )

    rows = (
        await db.execute(
            statement.order_by(
                FraudPrediction.decision_written_at.desc(),
                FraudPrediction.id.desc(),
            )
            .limit(params.page_size)
            .offset(params.offset)
        )
    ).all()

    items = []
    for prediction, transaction, audit in rows:
        items.append(
            {
                "id": prediction.id,
                "transaction_id": transaction.transaction_id,
                "type": transaction.type,
                "amount": transaction.amount,
                "risk_tier": prediction.risk_tier,
                "fraud_probability": prediction.fraud_probability,
                "model_version": prediction.model_version,
                "source": transaction.source,
                "event_ingested_at": prediction.event_ingested_at,
                "decision_written_at": prediction.decision_written_at,
                "review_status": audit.review_status if audit else "PENDING",
            }
        )

    return {
        "items": items,
        "total": total or 0,
        "page": params.page,
        "page_size": params.page_size,
    }
