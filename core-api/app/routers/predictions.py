"""Filtered, paginated prediction log for analysts and administrators."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.constants import RoleName
from app.db import get_db
from app.deps import CurrentUser, require_role
from app.models.prediction import FraudPrediction
from app.pagination import PageParams, page_params
from app.services.prediction_queries import (
    PredictionFilters,
    count_predictions,
    prediction_filters,
    prediction_item,
    prediction_statement,
)


router = APIRouter(prefix="/api/predictions", tags=["predictions"])
ANALYST_ROLES = (RoleName.ADMIN, RoleName.FRAUD_ANALYST)


@router.get("")
async def list_predictions(
    filters: PredictionFilters = Depends(prediction_filters),
    params: PageParams = Depends(page_params),
    user: CurrentUser = Depends(require_role(*ANALYST_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    base_statement = prediction_statement(filters)
    total = await count_predictions(db, base_statement)
    statement = base_statement.order_by(
        # Newest first; id makes ordering deterministic for equal timestamps.
        FraudPrediction.decision_written_at.desc(),
        FraudPrediction.id.desc(),
    )
    rows = (
        await db.execute(statement.limit(params.page_size).offset(params.offset))
    ).all()
    pages = max(1, (total + params.page_size - 1) // params.page_size)
    return {
        "items": [
            prediction_item(prediction, transaction, review_status)
            for prediction, transaction, review_status in rows
        ],
        "total": total,
        "page": params.page,
        "page_size": params.page_size,
        "pages": pages,
        "has_prev": params.page > 1,
        "has_next": params.page < pages,
    }
