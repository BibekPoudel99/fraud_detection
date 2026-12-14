"""Internal endpoint for persisting NEPSE market activity and anomaly results."""

import hmac
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_db
from app.models.nepse import NepseAnomalyFlag, NepseFloorsheetEvent


router = APIRouter(
    prefix="/internal/nepse",
    tags=["internal", "nepse"],
)


class NepseEventInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: str = Field(min_length=1, max_length=128)
    data_source: Literal["synthetic_demo", "nepse_live"]
    contract_id: str = Field(min_length=1, max_length=64)
    symbol: str = Field(min_length=1, max_length=32)
    buyer_broker: int = Field(gt=0)
    seller_broker: int = Field(gt=0)
    quantity: int = Field(gt=0)
    rate: float = Field(gt=0, allow_inf_nan=False)
    amount: float = Field(gt=0, allow_inf_nan=False)
    business_date: date
    timestamp: datetime
    raw_payload: dict

    @field_validator("timestamp")
    @classmethod
    def timestamp_must_have_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamp must include a timezone")
        return value


class NepseAnalysisInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: str = Field(min_length=1, max_length=128)
    data_source: Literal["synthetic_demo", "nepse_live"]
    symbol: str = Field(min_length=1, max_length=32)
    contract_id: str = Field(min_length=1, max_length=64)
    timestamp: datetime
    quantity: float = Field(gt=0, allow_inf_nan=False)
    amount: float = Field(gt=0, allow_inf_nan=False)
    rate: float = Field(gt=0, allow_inf_nan=False)
    is_anomaly: bool
    anomaly_reasons: list[str]
    z_scores: dict[str, float | None]
    baseline_count: dict[str, int]
    detection_method: str = Field(min_length=1, max_length=64)

    @field_validator("timestamp")
    @classmethod
    def timestamp_must_have_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamp must include a timezone")
        return value


class InternalNepseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    event: NepseEventInput
    analysis: NepseAnalysisInput


async def authenticate_internal_token(
    x_internal_token: str | None,
) -> None:
    expected = get_settings().internal_api_token.get_secret_value()

    if x_internal_token is None or not hmac.compare_digest(
        x_internal_token,
        expected,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid internal token",
        )


@router.post("/analysis", status_code=status.HTTP_201_CREATED)
async def persist_nepse_analysis(
    payload: InternalNepseRequest,
    response: Response,
    x_internal_token: str | None = Header(
        default=None,
        alias="X-Internal-Token",
    ),
    db: AsyncSession = Depends(get_db),
):
    """Persist one NEPSE event and its anomaly assessment atomically."""

    await authenticate_internal_token(x_internal_token)

    event = payload.event
    analysis = payload.analysis

    if (
        event.event_id != analysis.event_id
        or event.data_source != analysis.data_source
        or event.symbol != analysis.symbol
        or event.contract_id != analysis.contract_id
        or event.timestamp != analysis.timestamp
        or float(event.quantity) != analysis.quantity
        or float(event.amount) != analysis.amount
        or float(event.rate) != analysis.rate
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Event and analysis fields do not match",
        )

    event_values = {
        "event_id": event.event_id,
        "data_source": event.data_source,
        "contract_id": event.contract_id,
        "symbol": event.symbol,
        "buyer_broker": event.buyer_broker,
        "seller_broker": event.seller_broker,
        "quantity": event.quantity,
        "rate": event.rate,
        "amount": event.amount,
        "business_date": event.business_date,
        "event_timestamp": event.timestamp,
        "raw_payload": event.raw_payload,
    }

    analysis_values = {
        "event_id": analysis.event_id,
        "is_anomaly": analysis.is_anomaly,
        "anomaly_reasons": analysis.anomaly_reasons,
        "z_scores": analysis.z_scores,
        "baseline_count": analysis.baseline_count,
        "detection_method": analysis.detection_method,
    }

    try:
        event_insert = (
            pg_insert(NepseFloorsheetEvent)
            .values(**event_values)
            .on_conflict_do_nothing(
                index_elements=[NepseFloorsheetEvent.event_id]
            )
        )
        event_result = await db.execute(event_insert)
        event_created = event_result.rowcount == 1

        stored_event_result = await db.execute(
            select(NepseFloorsheetEvent).where(
                NepseFloorsheetEvent.event_id == event.event_id
            )
        )
        stored_event = stored_event_result.scalar_one_or_none()

        if stored_event is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="NEPSE event could not be retrieved after insert",
            )

        for field, incoming_value in event_values.items():
            if getattr(stored_event, field) != incoming_value:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Event ID already exists with different data: {field}",
                )

        analysis_insert = (
            pg_insert(NepseAnomalyFlag)
            .values(**analysis_values)
            .on_conflict_do_nothing(
                index_elements=[NepseAnomalyFlag.event_id]
            )
            .returning(NepseAnomalyFlag.id)
        )

        inserted_result = await db.execute(analysis_insert)
        flag_id = inserted_result.scalar_one_or_none()
        flag_created = flag_id is not None

        if not flag_created:
            stored_flag_result = await db.execute(
                select(NepseAnomalyFlag).where(
                    NepseAnomalyFlag.event_id == event.event_id
                )
            )
            stored_flag = stored_flag_result.scalar_one_or_none()

            if stored_flag is None:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Anomaly insert conflict but existing row was not found",
                )

            for field, incoming_value in analysis_values.items():
                if field == "event_id":
                    continue

                if getattr(stored_flag, field) != incoming_value:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=(
                            "Event already has a different anomaly assessment: "
                            f"{field}"
                        ),
                    )

            flag_id = stored_flag.id

        await db.commit()

        created = event_created or flag_created
        if not created:
            response.status_code = status.HTTP_200_OK

        return {
            "event_id": event.event_id,
            "anomaly_flag_id": flag_id,
            "event_created": event_created,
            "anomaly_created": flag_created,
        }

    except Exception:
        await db.rollback()
        raise
