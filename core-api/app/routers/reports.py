"""Dashboard and printable report summary endpoints (Sprint 2 B5)."""

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.constants import RoleName
from app.db import get_db
from app.deps import CurrentUser, require_role
from app.services.reporting import build_reporting_summary


router = APIRouter(
    tags=["dashboard and reports"],
    dependencies=[
        Depends(require_role(RoleName.ADMIN, RoleName.FRAUD_ANALYST))
    ],
)


async def _summary(
    date_from: datetime | None,
    date_to: datetime | None,
    db: AsyncSession,
    *,
    include_model_snapshot: bool,
):
    return await build_reporting_summary(
        db,
        date_from=date_from,
        date_to=date_to,
        include_model_snapshot=include_model_snapshot,
    )


@router.get("/api/dashboard/summary")
async def dashboard_summary(
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(
        require_role(RoleName.ADMIN, RoleName.FRAUD_ANALYST)
    ),
):
    """Return dashboard aggregate counts, trends, and replay latency."""
    return await _summary(
        date_from,
        date_to,
        db,
        include_model_snapshot=False,
    )


@router.get("/api/reports/summary")
async def report_summary(
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(
        require_role(RoleName.ADMIN, RoleName.FRAUD_ANALYST)
    ),
):
    """Return dashboard aggregates plus the registered model snapshot."""
    return await _summary(
        date_from,
        date_to,
        db,
        include_model_snapshot=True,
    )
