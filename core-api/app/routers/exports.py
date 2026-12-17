"""Filtered prediction exports for administrators and fraud analysts."""

import csv
import io
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response, StreamingResponse
from openpyxl import Workbook
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.constants import RoleName
from app.db import get_db
from app.deps import CurrentUser, require_role
from app.models import FraudPrediction
from app.services.prediction_queries import (
    build_prediction_statement,
    prediction_export_row,
    protect_spreadsheet_text,
)

router = APIRouter(
    prefix="/api/exports",
    tags=["exports"],
)

MAX_EXPORT_ROWS = 100_000
EXPORT_HEADERS = (
    "prediction_id",
    "transaction_id",
    "transaction_type",
    "amount",
    "risk_tier",
    "fraud_probability",
    "model_version",
    "source",
    "event_ingested_at",
    "decision_written_at",
    "review_status",
)
TEXT_COLUMN_INDICES = (1, 2, 4, 6, 7, 10)
CSV_MEDIA_TYPE = "text/csv; charset=utf-8"
XLSX_MEDIA_TYPE = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)


def _filename(extension: str) -> str:
    today = datetime.now(timezone.utc).date().isoformat()
    return f"predictions-{today}.{extension}"


def _ordered(statement):
    return statement.order_by(
        FraudPrediction.decision_written_at.desc(),
        FraudPrediction.id.desc(),
    )


async def _count_and_check(statement, db: AsyncSession) -> int:
    total = await db.scalar(
        select(func.count()).select_from(statement.order_by(None).subquery())
    )
    total = total or 0
    if total > MAX_EXPORT_ROWS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"Export contains {total} rows, exceeding the "
                f"{MAX_EXPORT_ROWS}-row limit. Narrow the filters and retry."
            ),
        )
    return total


def _csv_row(values: tuple) -> str:
    safe_values = list(values)
    for index in TEXT_COLUMN_INDICES:
        safe_values[index] = protect_spreadsheet_text(safe_values[index])
    buffer = io.StringIO(newline="")
    csv.writer(buffer, lineterminator="\r\n").writerow(safe_values)
    return buffer.getvalue()


@router.get("/predictions.csv")
async def export_predictions_csv(
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    risk_tier: str | None = Query(default=None),
    transaction_id: str | None = Query(default=None, min_length=1, max_length=64),
    account: str | None = Query(default=None, min_length=1, max_length=64),
    source: str | None = Query(default=None),
    review_status: str | None = Query(default=None),
    user: CurrentUser = Depends(require_role(RoleName.ADMIN, RoleName.FRAUD_ANALYST)),
    db: AsyncSession = Depends(get_db),
):
    """Stream the filtered prediction log as a capped CSV."""
    statement = build_prediction_statement(
        date_from=date_from,
        date_to=date_to,
        risk_tier=risk_tier,
        transaction_id=transaction_id,
        account=account,
        source=source,
        review_status=review_status,
    )
    await _count_and_check(statement, db)

    async def generate():
        yield _csv_row(EXPORT_HEADERS)
        result = await db.stream(_ordered(statement))
        try:
            async for prediction, transaction, audit in result:
                yield _csv_row(
                    prediction_export_row(prediction, transaction, audit)
                )
        finally:
            await result.close()

    return StreamingResponse(
        generate(),
        media_type=CSV_MEDIA_TYPE,
        headers={
            "Content-Disposition": f'attachment; filename="{_filename("csv")}"'
        },
    )


@router.get("/predictions.xlsx")
async def export_predictions_xlsx(
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    risk_tier: str | None = Query(default=None),
    transaction_id: str | None = Query(default=None, min_length=1, max_length=64),
    account: str | None = Query(default=None, min_length=1, max_length=64),
    source: str | None = Query(default=None),
    review_status: str | None = Query(default=None),
    user: CurrentUser = Depends(require_role(RoleName.ADMIN, RoleName.FRAUD_ANALYST)),
    db: AsyncSession = Depends(get_db),
):
    """Create a write-only, row-capped XLSX workbook."""
    statement = build_prediction_statement(
        date_from=date_from,
        date_to=date_to,
        risk_tier=risk_tier,
        transaction_id=transaction_id,
        account=account,
        source=source,
        review_status=review_status,
    )
    await _count_and_check(statement, db)

    workbook = Workbook(write_only=True)
    worksheet = workbook.create_sheet("Predictions")
    worksheet.append(EXPORT_HEADERS)

    result = await db.stream(_ordered(statement))
    try:
        async for prediction, transaction, audit in result:
            values = list(prediction_export_row(prediction, transaction, audit))
            for index in TEXT_COLUMN_INDICES:
                values[index] = protect_spreadsheet_text(values[index])
            worksheet.append(values)
    finally:
        await result.close()

    output = io.BytesIO()
    workbook.save(output)

    return Response(
        content=output.getvalue(),
        media_type=XLSX_MEDIA_TYPE,
        headers={
            "Content-Disposition": f'attachment; filename="{_filename("xlsx")}"'
        },
    )
