"""Read-only NEPSE market-activity API for analysts and administrators."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.constants import RoleName
from app.db import get_db
from app.deps import CurrentUser, require_role
from app.models.nepse import NepseAnomalyFlag, NepseFloorsheetEvent
from app.pagination import PageParams, page_params


router = APIRouter(prefix="/api/nepse", tags=["NEPSE market activity"])

ANALYST_ROLES = (RoleName.ADMIN, RoleName.FRAUD_ANALYST)
FLAG_TYPES = ("ANOMALY", "NO_ANOMALY")


def _validate_filters(
    flag_type: str | None,
    date_from: datetime | None,
    date_to: datetime | None,
) -> None:
    if flag_type is not None and flag_type not in FLAG_TYPES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="flag_type must be ANOMALY or NO_ANOMALY",
        )

    for field_name, value in (
        ("date_from", date_from),
        ("date_to", date_to),
    ):
        if value is not None and (
            value.tzinfo is None or value.utcoffset() is None
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"{field_name} must include a timezone",
            )

    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="date_from must be less than or equal to date_to",
        )


def _base_statement(
    symbol: str | None,
    flag_type: str | None,
    date_from: datetime | None,
    date_to: datetime | None,
):
    statement = (
        select(NepseFloorsheetEvent, NepseAnomalyFlag)
        .join(
            NepseAnomalyFlag,
            NepseAnomalyFlag.event_id == NepseFloorsheetEvent.event_id,
        )
    )

    if symbol is not None:
        statement = statement.where(
            NepseFloorsheetEvent.symbol == symbol.strip().upper()
        )

    if flag_type == "ANOMALY":
        statement = statement.where(NepseAnomalyFlag.is_anomaly.is_(True))
    elif flag_type == "NO_ANOMALY":
        statement = statement.where(NepseAnomalyFlag.is_anomaly.is_(False))

    if date_from is not None:
        statement = statement.where(
            NepseFloorsheetEvent.event_timestamp >= date_from
        )

    if date_to is not None:
        statement = statement.where(
            NepseFloorsheetEvent.event_timestamp <= date_to
        )

    return statement


@router.get("/activity")
async def list_nepse_activity(
    symbol: str | None = Query(default=None, min_length=1, max_length=32),
    flag_type: str | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    params: PageParams = Depends(page_params),
    user: CurrentUser = Depends(require_role(*ANALYST_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    """List persisted market activity and its statistical anomaly assessment."""

    _validate_filters(flag_type, date_from, date_to)

    base = _base_statement(symbol, flag_type, date_from, date_to)

    total = await db.scalar(
        select(func.count()).select_from(base.order_by(None).subquery())
    )

    result = await db.execute(
        base.order_by(
            NepseFloorsheetEvent.event_timestamp.desc(),
            NepseAnomalyFlag.id.desc(),
        )
        .limit(params.page_size)
        .offset(params.offset)
    )

    items = []
    for event, flag in result.all():
        items.append(
            {
                "event_id": event.event_id,
                "contract_id": event.contract_id,
                "symbol": event.symbol,
                "buyer_broker": event.buyer_broker,
                "seller_broker": event.seller_broker,
                "quantity": event.quantity,
                "rate": event.rate,
                "amount": event.amount,
                "business_date": event.business_date,
                "event_timestamp": event.event_timestamp,
                "data_origin": event.data_source,
                "flag_type": (
                    "ANOMALY" if flag.is_anomaly else "NO_ANOMALY"
                ),
                "anomaly_reasons": flag.anomaly_reasons,
                "z_scores": flag.z_scores,
                "baseline_count": flag.baseline_count,
                "detection_method": flag.detection_method,
                "flag_created_at": flag.created_at,
            }
        )

    return {
        "items": items,
        "total": total or 0,
        "page": params.page,
        "page_size": params.page_size,
    }


@router.get("/summary")
async def get_nepse_activity_summary(
    symbol: str | None = Query(default=None, min_length=1, max_length=32),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    user: CurrentUser = Depends(require_role(*ANALYST_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    """Return market-activity flag counts for the selected scope."""

    _validate_filters(None, date_from, date_to)

    statement = (
        select(
            case(
                (NepseAnomalyFlag.is_anomaly.is_(True), "ANOMALY"),
                else_="NO_ANOMALY",
            ).label("flag_type"),
            func.count(NepseAnomalyFlag.id).label("count"),
        )
        .select_from(NepseAnomalyFlag)
        .join(
            NepseFloorsheetEvent,
            NepseFloorsheetEvent.event_id == NepseAnomalyFlag.event_id,
        )
        .group_by(NepseAnomalyFlag.is_anomaly)
    )

    if symbol is not None:
        statement = statement.where(
            NepseFloorsheetEvent.symbol == symbol.strip().upper()
        )

    if date_from is not None:
        statement = statement.where(
            NepseFloorsheetEvent.event_timestamp >= date_from
        )

    if date_to is not None:
        statement = statement.where(
            NepseFloorsheetEvent.event_timestamp <= date_to
        )

    rows = (await db.execute(statement)).all()
    counts = {"ANOMALY": 0, "NO_ANOMALY": 0}

    for flag_type, count in rows:
        counts[flag_type] = count

    return {
        "symbol": symbol.strip().upper() if symbol else None,
        "total": sum(counts.values()),
        "counts_by_flag_type": counts,
    }
