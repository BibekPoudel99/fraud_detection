
"""Customer transaction submission and ownership-protected history."""

import asyncio
import math
import secrets
from datetime import datetime, timezone
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.constants import RoleName
from app.db import get_db
from app.deps import CurrentUser, require_role, require_user
from app.models.transaction import Transaction
from app.models.prediction import FraudPrediction, ModelVersion

from shared.features.core import (
    EMPTY_STATE,
    FEATURE_NAMES,
    FEATURE_SCHEMA_VERSION,
    TransactionEvent,
    compute_features,
)
from shared.schemas.predict import PredictRequest, PredictResponse

router = APIRouter(prefix="/api/transactions", tags=["transactions"])

INFERENCE_TIMEOUT_SECONDS = 2.0
INFERENCE_ATTEMPTS = 3


class TransactionSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["TRANSFER", "CASH_OUT"]
    amount: float = Field(gt=0, allow_inf_nan=False)
    name_dest: str = Field(min_length=1, max_length=64)
    oldbalance_org: float = Field(ge=0, allow_inf_nan=False)
    newbalance_orig: float = Field(ge=0, allow_inf_nan=False)
    oldbalance_dest: float = Field(ge=0, allow_inf_nan=False)
    newbalance_dest: float = Field(ge=0, allow_inf_nan=False)


class PredictionSummary(BaseModel):
    model_version: str
    fraud_probability: float
    risk_tier: str


class TransactionResponse(BaseModel):
    transaction_id: str
    type: str
    amount: float
    name_dest: str
    source: str
    created_at: datetime
    scoring_status: str
    prediction: PredictionSummary
    note: str
    disclaimer: str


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


async def _request_inference(
    payload: PredictRequest,
) -> PredictResponse:
    """Call the internal inference service with limited transient retries."""

    settings = get_settings()
    url = f"{settings.inference_service_url.rstrip('/')}/predict"
    headers = {
        "X-Internal-Token": settings.internal_api_token.get_secret_value()
    }

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(INFERENCE_TIMEOUT_SECONDS)
    ) as client:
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

            except httpx.HTTPError as exc:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Could not communicate with the inference service.",
                ) from exc

    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Inference service is temporarily unavailable.",
    )


@router.post(
    "",
    response_model=TransactionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def submit_transaction(
    payload: TransactionSubmission,
    user: CurrentUser = Depends(
        require_role(RoleName.ADMIN, RoleName.CUSTOMER)
    ),
    db: AsyncSession = Depends(get_db),
) -> TransactionResponse:
    """Score and persist a customer-submitted simulated PaySim transaction."""

    transaction_id = f"customer:{secrets.token_urlsafe(24)}"
    ingested_at = datetime.now(timezone.utc)

    # Independent customer simulations use step 1 and have no prior
    # recipient history. This is deliberately not a claim about real history.
    event = TransactionEvent(
        step=1,
        type=payload.type,
        amount=payload.amount,
        name_orig=f"CUSTOMER_{user.id}",
        oldbalance_org=payload.oldbalance_org,
        newbalance_orig=payload.newbalance_orig,
        name_dest=payload.name_dest,
        oldbalance_dest=payload.oldbalance_dest,
        newbalance_dest=payload.newbalance_dest,
    )

    features = compute_features(event, EMPTY_STATE)

    if not all(math.isfinite(value) for value in features.values()):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Feature engineering produced a non-finite value.",
        )

    request_payload = PredictRequest(
        feature_schema_version=FEATURE_SCHEMA_VERSION,
        instances=[
            {
                "transaction_id": transaction_id,
                "features": {
                    name: float(features[name])
                    for name in FEATURE_NAMES
                },
            }
        ],
    )

    inference_result = await _request_inference(request_payload)

    if inference_result.feature_schema_version != FEATURE_SCHEMA_VERSION:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Inference response uses an unexpected feature schema.",
        )

    if len(inference_result.predictions) != 1:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Inference response does not contain exactly one prediction.",
        )

    prediction_result = inference_result.predictions[0]

    if prediction_result.transaction_id != transaction_id:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Inference response transaction ID does not match the request.",
        )

    model = await db.scalar(
        select(ModelVersion).where(
            ModelVersion.version == inference_result.model_version
        )
    )

    if model is None or not _metadata_matches(inference_result, model):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Inference model metadata does not match the model registry.",
        )

    transaction = Transaction(
        transaction_id=transaction_id,
        step=event.step,
        type=event.type,
        amount=event.amount,
        name_orig=event.name_orig,
        oldbalance_org=event.oldbalance_org,
        newbalance_orig=event.newbalance_orig,
        name_dest=event.name_dest,
        oldbalance_dest=event.oldbalance_dest,
        newbalance_dest=event.newbalance_dest,
        source="customer_submit",
        owner_user_id=user.id,
    )

    prediction = FraudPrediction(
        transaction_id=transaction_id,
        model_version=model.version,
        fraud_probability=prediction_result.fraud_probability,
        risk_tier=prediction_result.risk_tier.value,
        threshold_review=model.threshold_review,
        threshold_high_risk=model.threshold_high_risk,
        features=features,
        inference_ms=inference_result.inference_ms,
        event_ingested_at=ingested_at,
        decision_written_at=datetime.now(timezone.utc),
    )

    try:
        db.add(transaction)
        await db.flush()
        db.add(prediction)
        await db.commit()
        await db.refresh(transaction)
    except Exception:
        await db.rollback()
        raise

    return TransactionResponse(
        transaction_id=transaction.transaction_id,
        type=transaction.type,
        amount=transaction.amount,
        name_dest=transaction.name_dest,
        source=transaction.source,
        created_at=transaction.created_at,
        scoring_status="SCORED",
        prediction=PredictionSummary(
            model_version=model.version,
            fraud_probability=prediction_result.fraud_probability,
            risk_tier=prediction_result.risk_tier.value,
        ),
        note=(
            "This simulated transaction was scored without prior recipient "
            "transaction history."
        ),
        disclaimer=(
            "This is an experimental fraud risk score from a model trained "
            "on synthetic PaySim data. It is not a verified probability of "
            "fraud in real Nepalese payment systems."
        ),
    )


@router.get("/mine")
async def list_my_transactions(
    user: CurrentUser = Depends(require_role(RoleName.CUSTOMER)),
    db: AsyncSession = Depends(get_db),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict:
    """Return customer-owned transactions with their latest prediction."""

    count_result = await db.execute(
        select(func.count())
        .select_from(Transaction)
        .where(Transaction.owner_user_id == user.id)
        .where(Transaction.source == "customer_submit")
    )
    total = count_result.scalar_one()

    result = await db.execute(
        select(Transaction)
        .where(Transaction.owner_user_id == user.id)
        .where(Transaction.source == "customer_submit")
        .order_by(Transaction.created_at.desc())
        .limit(limit)
        .offset(offset)
    )

    transactions = result.scalars().all()

    # Fetch predictions for this page in one query.
    latest_predictions = {}

    if transactions:
        transaction_ids = [item.transaction_id for item in transactions]

        prediction_result = await db.execute(
            select(FraudPrediction)
            .where(FraudPrediction.transaction_id.in_(transaction_ids))
            .order_by(
                FraudPrediction.decision_written_at.desc(),
                FraudPrediction.id.desc(),
            )
        )

        # First prediction encountered is the latest for that transaction.
        for prediction in prediction_result.scalars().all():
            latest_predictions.setdefault(
                prediction.transaction_id, prediction
            )

    return {
        "items": [
            {
                "transaction_id": item.transaction_id,
                "type": item.type,
                "amount": item.amount,
                "name_dest": item.name_dest,
                "created_at": item.created_at,
                "scoring_status": (
                    "SCORED"
                    if item.transaction_id in latest_predictions
                    else "NOT_SCORED"
                ),
                "prediction": (
                    {
                        "model_version": latest_predictions[
                            item.transaction_id
                        ].model_version,
                        "fraud_probability": latest_predictions[
                            item.transaction_id
                        ].fraud_probability,
                        "risk_tier": latest_predictions[
                            item.transaction_id
                        ].risk_tier,
                    }
                    if item.transaction_id in latest_predictions
                    else None
                ),
            }
            for item in transactions
        ],
        "limit": limit,
        "offset": offset,
        "total": total
    }