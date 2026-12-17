"""Filtered CSV and Excel exports of the prediction log."""

import csv
import io
from datetime import datetime, timezone
from typing import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from sqlalchemy.ext.asyncio import AsyncSession

from app.constants import RoleName
from app.db import get_db
from app.deps import CurrentUser, require_role
from app.models.prediction import FraudPrediction
from app.pagination import MAX_PAGE_SIZE
from app.services.prediction_queries import (
    PredictionFilters,
    count_predictions,
    prediction_filters,
    prediction_statement,
)


router = APIRouter(prefix="/api/exports", tags=["exports"])
ANALYST_ROLES = (RoleName.ADMIN, RoleName.FRAUD_ANALYST)
MAX_EXPORT_ROWS = 100_000
EXPORT_COLUMNS = (
    "prediction_id",
    "transaction_id",
    "type",
    "amount",
    "risk_tier",
    "model_score",
    "model_version",
    "source",
    "review_status",
    "event_ingested_at",
    "decision_written_at",
    "origin_account",
    "destination_account",
)


def _ordered_export_statement(filters: PredictionFilters):
    return prediction_statement(filters).order_by(
        FraudPrediction.decision_written_at.desc(),
        FraudPrediction.id.desc(),
    )


def _export_values(row) -> tuple:
    prediction, transaction, review_status = row
    return (
        prediction.id,
        transaction.transaction_id,
        transaction.type,
        transaction.amount,
        prediction.risk_tier,
        prediction.fraud_probability,
        prediction.model_version,
        transaction.source,
        review_status or "PENDING",
        prediction.event_ingested_at,
        prediction.decision_written_at,
        transaction.name_orig or "",
        transaction.name_dest,
    )


def _safe_cell(value):
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def _csv_line(values: tuple) -> str:
    output = io.StringIO(newline="")
    csv.writer(output, lineterminator="\r\n").writerow(
        [
            _safe_cell(value.isoformat() if isinstance(value, datetime) else value)
            for value in values
        ]
    )
    return output.getvalue()


async def _check_export_size(
    db: AsyncSession,
    filters: PredictionFilters,
) -> None:
    total = await count_predictions(db, prediction_statement(filters))
    if total > MAX_EXPORT_ROWS:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Export exceeds the {MAX_EXPORT_ROWS:,}-row limit",
        )


def _filename(extension: str) -> str:
    day = datetime.now(timezone.utc).date().isoformat()
    return f"predictions-{day}.{extension}"


@router.get("/predictions.csv")
async def export_predictions_csv(
    filters: PredictionFilters = Depends(prediction_filters),
    user: CurrentUser = Depends(require_role(*ANALYST_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    await _check_export_size(db, filters)
    statement = _ordered_export_statement(filters)

    async def stream_csv() -> AsyncIterator[str]:
        yield _csv_line(EXPORT_COLUMNS)
        result = await db.stream(statement)
        async for row in result:
            yield _csv_line(_export_values(row))

    return StreamingResponse(
        stream_csv(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{_filename("csv")}"'
        },
    )


@router.get("/predictions.xlsx")
async def export_predictions_xlsx(
    filters: PredictionFilters = Depends(prediction_filters),
    user: CurrentUser = Depends(require_role(*ANALYST_ROLES)),
    db: AsyncSession = Depends(get_db),
):
    await _check_export_size(db, filters)
    result = await db.execute(_ordered_export_statement(filters))

    workbook = Workbook(write_only=True)
    worksheet = workbook.create_sheet("Predictions")
    worksheet.append(EXPORT_COLUMNS)
    for row in result:
        worksheet.append([_safe_cell(value) for value in _export_values(row)])

    output = io.BytesIO()
    workbook.save(output)
    output.seek(0)
    return StreamingResponse(
        output,
        media_type=(
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        ),
        headers={
            "Content-Disposition": f'attachment; filename="{_filename("xlsx")}"'
        },
    )
