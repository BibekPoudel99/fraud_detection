"""Dashboard and report summary APIs."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.constants import RoleName
from app.db import get_db
from app.deps import CurrentUser, require_role
from app.services.reporting import (
    DATA_ORIGIN_NOTE,
    DateRange,
    build_latency_block,
    build_summary,
    latest_model_snapshot,
    report_date_range,
)


router = APIRouter(tags=["reports"])
REPORT_ROLES = (RoleName.ADMIN, RoleName.FRAUD_ANALYST)


@router.get("/api/dashboard/summary")
async def dashboard_summary(
    date_range: DateRange = Depends(report_date_range),
    user: CurrentUser = Depends(require_role(*REPORT_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    return await build_summary(db, date_range)


@router.get("/api/reports/summary")
async def report_summary(
    date_range: DateRange = Depends(report_date_range),
    user: CurrentUser = Depends(require_role(*REPORT_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    summary = await build_summary(db, date_range)
    summary["model_snapshot"] = await latest_model_snapshot(db)
    summary["latency"] = await build_latency_block(db, date_range)
    summary["data_origin_note"] = DATA_ORIGIN_NOTE
    return summary
