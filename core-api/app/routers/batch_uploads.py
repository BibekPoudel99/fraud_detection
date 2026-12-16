
"""Authenticated PaySim CSV batch upload and fraud scoring (Flow C)."""

import asyncio
import hmac
import io
import math
import secrets
from collections import Counter
from datetime import datetime, timezone

import httpx
import pandas as pd
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.constants import RoleName
from app.db import get_db
from app.deps import CurrentUser, require_role
from app.models.prediction import FraudPrediction, ModelVersion
from app.models.transaction import Transaction

from shared.features.batch import build_feature_table
from shared.features.core import (
    FEATURE_NAMES,
    FEATURE_SCHEMA_VERSION,
    PAYSIM_COLUMN_MAP,
    TransactionEvent,
)
from shared.schemas.predict import (
    MAX_INSTANCES_PER_REQUEST,
    PredictRequest,
    PredictResponse,
)

router = APIRouter(prefix="/api/batch-uploads", tags=["batch-uploads"])

MAX_UPLOAD_BYTES = 25 * 1024 * 1024
MAX_UPLOAD_ROWS = 50_000
MAX_REJECTED_DETAILS = 100
INFERENCE_TIMEOUT_SECONDS = 2.0
INFERENCE_ATTEMPTS = 3

REQUIRED_COLUMNS = set(PAYSIM_COLUMN_MAP)
FORBIDDEN_COLUMNS = {"isFraud", "isFlaggedFraud"}


def _validate_rows(
    frame: pd.DataFrame,
) -> tuple[list[int], list[dict[str, object]], int]:
    """Validate CSV rows individually via TransactionEvent, returning valid indices and errors."""
    valid_indices: list[int] = []
    rejected_details: list[dict[str, object]] = []
    rejected_count = 0

    src_columns = list(PAYSIM_COLUMN_MAP)
    dst_columns = [PAYSIM_COLUMN_MAP[col] for col in src_columns]

    for idx, *values in frame[src_columns].itertuples(name=None):
        row_data = {
            dst: (None if pd.isna(val) else val)
            for dst, val in zip(dst_columns, values)
        }
        try:
            TransactionEvent(**row_data)
            valid_indices.append(int(idx))
        except (ValueError, ValidationError, TypeError) as exc:
            rejected_count += 1
            if len(rejected_details) < MAX_REJECTED_DETAILS:
                rejected_details.append(
                    {
                        "row": int(idx) + 1,
                        "error": str(exc).splitlines()[0][:300],
                    }
                )

    return valid_indices, rejected_details, rejected_count


def _read_csv(content: bytes) -> pd.DataFrame:
    """Parse and validate a PaySim CSV without accepting label columns."""

    try:
        frame = pd.read_csv(io.BytesIO(content))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The uploaded file is not a valid CSV.",
        ) from exc

    if frame.empty:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The CSV contains no transaction rows.",
        )

    if frame.columns.duplicated().any():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Duplicate CSV column names are not allowed.",
        )

    columns = set(frame.columns)

    forbidden = sorted(columns & FORBIDDEN_COLUMNS)
    if forbidden:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Fraud label columns are not accepted: {forbidden}",
        )

    missing = sorted(REQUIRED_COLUMNS - columns)
    if missing:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Missing required PaySim columns: {missing}",
        )

    unexpected = sorted(columns - REQUIRED_COLUMNS)
    if unexpected:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unexpected CSV columns: {unexpected}",
        )

    if len(frame) > MAX_UPLOAD_ROWS:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"CSV exceeds the {MAX_UPLOAD_ROWS:,}-row limit.",
        )

    return frame


async def _request_inference(
    client: httpx.AsyncClient,
    payload: PredictRequest,
) -> PredictResponse:
    """Call the internal inference service with limited transient retries."""

    settings = get_settings()
    url = f"{settings.inference_service_url.rstrip('/')}/predict"
    headers = {
        "X-Internal-Token": settings.internal_api_token.get_secret_value()
    }

    for attempt in range(INFERENCE_ATTEMPTS):
        try:
            response = await client.post(
                url,
                json=payload.model_dump(mode="json"),
                headers=headers,
            )

            if response.status_code in (500, 503):
                if attempt + 1 < INFERENCE_ATTEMPTS:
                    await asyncio.sleep(0.25 * (2**attempt))
                    continue

            response.raise_for_status()
            return PredictResponse.model_validate(response.json())

        except (httpx.TimeoutException, httpx.ConnectError):
            if attempt + 1 >= INFERENCE_ATTEMPTS:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Inference service is temporarily unavailable.",
                )
            await asyncio.sleep(0.25 * (2**attempt))

        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 409:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Inference service rejected the model or feature schema.",
                ) from exc

            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Inference service returned an unsuccessful response.",
            ) from exc

        except ValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Inference service returned an invalid prediction response.",
            ) from exc

    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Inference service is temporarily unavailable.",
    )


def _metadata_matches(
    result: PredictResponse,
    model: ModelVersion,
) -> bool:
    return (
        result.model_version == model.version
        and result.feature_schema_version == model.feature_schema_version
        and math.isclose(
            result.thresholds.review,
            model.threshold_review,
            rel_tol=0,
            abs_tol=1e-12,
        )
        and math.isclose(
            result.thresholds.high_risk,
            model.threshold_high_risk,
            rel_tol=0,
            abs_tol=1e-12,
        )
    )


@router.post("", status_code=status.HTTP_201_CREATED)
async def upload_and_score_csv(
    file: UploadFile = File(...),
    user: CurrentUser = Depends(
        require_role(RoleName.ADMIN, RoleName.FRAUD_ANALYST)
    ),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Validate a PaySim CSV, engineer shared features, score, and persist."""

    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Please upload a .csv file.",
        )

    content = await file.read(MAX_UPLOAD_BYTES + 1)
    await file.close()

    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="CSV exceeds the 25 MB upload limit.",
        )

    frame = _read_csv(content)

    valid_indices, rejected_details, rejected_count = _validate_rows(frame)
    if not valid_indices:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="CSV contains no valid transaction rows.",
        )

    valid_frame = frame.loc[valid_indices]

    # Preserve original CSV row indexes while sorting chronologically.
    # Stable sorting preserves the original order of rows with equal steps.
    try:
        ordered = valid_frame.sort_values("step", kind="stable")
        feature_frame, _ = build_feature_table(
            ordered,
            store=None,
            validate=False,
        )
    except (ValueError, ValidationError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"CSV transaction validation failed: {str(exc)[:300]}",
        ) from exc

    if feature_frame.empty:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The CSV contains no scored TRANSFER or CASH_OUT transactions.",
        )

    upload_id = secrets.token_hex(16)
    ingested_at = datetime.now(timezone.utc)

    # Index values refer to the original CSV row positions (zero-based).
    transaction_ids = {
        int(index): f"batch:{upload_id}:{int(index) + 1}"
        for index in feature_frame.index
    }

    settings = get_settings()
    predictions_by_id = {}
    model_metadata = None

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(INFERENCE_TIMEOUT_SECONDS)
    ) as client:
        feature_records = list(feature_frame.iterrows())

        for start in range(0, len(feature_records), MAX_INSTANCES_PER_REQUEST):
            chunk = feature_records[
                start : start + MAX_INSTANCES_PER_REQUEST
            ]

            instances = []
            for original_index, feature_row in chunk:
                features = {
                    name: float(feature_row[name])
                    for name in FEATURE_NAMES
                }

                if not all(math.isfinite(value) for value in features.values()):
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail="Feature engineering produced a non-finite value.",
                    )

                instances.append(
                    {
                        "transaction_id": transaction_ids[int(original_index)],
                        "features": features,
                    }
                )

            request_payload = PredictRequest(
                feature_schema_version=FEATURE_SCHEMA_VERSION,
                instances=instances,
            )

            result = await _request_inference(client, request_payload)

            if (
                result.feature_schema_version != FEATURE_SCHEMA_VERSION
                or len(result.predictions) != len(instances)
            ):
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Inference response does not match the submitted batch.",
                )

            returned_ids = {
                prediction.transaction_id for prediction in result.predictions
            }
            expected_ids = {item["transaction_id"] for item in instances}

            if returned_ids != expected_ids:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Inference response transaction IDs do not match the request.",
                )

            current_metadata = (
                result.model_version,
                result.feature_schema_version,
                result.thresholds.review,
                result.thresholds.high_risk,
            )

            if model_metadata is None:
                model_metadata = current_metadata
            elif current_metadata != model_metadata:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Model metadata changed during this upload.",
                )

            for prediction in result.predictions:
                predictions_by_id[prediction.transaction_id] = (
                    prediction,
                    result,
                )

    # Confirm the returned model is registered before writing any records.
    model_result = await db.execute(
        select(ModelVersion).where(
            ModelVersion.version == model_metadata[0]
        )
    )
    model = model_result.scalar_one_or_none()

    if model is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Inference returned a model version not found in the model registry.",
        )

    # Check every response's metadata against the registered model.
    for _, result in predictions_by_id.values():
        if not _metadata_matches(result, model):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Inference model metadata does not match the model registry.",
            )

    tier_counts = Counter()
    transaction_objects = []
    prediction_objects = []

    try:
        # First prepare all transaction records.
        for original_index, feature_row in feature_frame.iterrows():
            transaction_id = transaction_ids[int(original_index)]
            prediction, inference_result = predictions_by_id[transaction_id]
            source_row = frame.loc[original_index]

            transaction_objects.append(
                Transaction(
                    transaction_id=transaction_id,
                    step=int(source_row["step"]),
                    type=str(source_row["type"]),
                    amount=float(source_row["amount"]),
                    name_orig=str(source_row["nameOrig"]),
                    oldbalance_org=float(source_row["oldbalanceOrg"]),
                    newbalance_orig=float(source_row["newbalanceOrig"]),
                    name_dest=str(source_row["nameDest"]),
                    oldbalance_dest=float(source_row["oldbalanceDest"]),
                    newbalance_dest=float(source_row["newbalanceDest"]),
                    source="batch_upload",
                    owner_user_id=user.id,
                )
            )

            prediction_objects.append(
                FraudPrediction(
                    transaction_id=transaction_id,
                    model_version=model.version,
                    fraud_probability=prediction.fraud_probability,
                    risk_tier=prediction.risk_tier.value,
                    threshold_review=model.threshold_review,
                    threshold_high_risk=model.threshold_high_risk,
                    features={
                        name: float(feature_row[name])
                        for name in FEATURE_NAMES
                    },
                    inference_ms=inference_result.inference_ms,
                    event_ingested_at=ingested_at,
                    decision_written_at=datetime.now(timezone.utc),
                )
            )

            tier_counts[prediction.risk_tier.value] += 1

        # Insert transactions first so prediction foreign keys exist.
        db.add_all(transaction_objects)
        await db.flush()

        # Now insert predictions referencing those transactions.
        db.add_all(prediction_objects)

        # Commit both sets atomically.
        await db.commit()

    except Exception:
        await db.rollback()
        raise

    scored_rows = len(feature_frame)

    return {
        "upload_id": upload_id,
        "filename": file.filename,
        "total_rows": len(frame),
        "scored_rows": scored_rows,
        "skipped_rows": len(valid_frame) - scored_rows,
        "rejected_rows": rejected_count,
        "rejected": rejected_details,
        "model_version": model.version,
        "feature_schema_version": model.feature_schema_version,
        "risk_tier_counts": {
            "APPROVE": tier_counts["APPROVE"],
            "REVIEW": tier_counts["REVIEW"],
            "HIGH_RISK": tier_counts["HIGH_RISK"],
        },
        "status": "completed",
    }
