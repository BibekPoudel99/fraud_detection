
"""Internal worker endpoint for persisting PaySim fraud decisions."""

import hmac
import math
import re
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field, StrictFloat, StrictInt, field_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_db
from app.models.prediction import FraudPrediction, ModelVersion
from app.models.transaction import Transaction
from app.ws import manager
from shared.features import FEATURE_NAMES, FEATURE_SCHEMA_VERSION


router = APIRouter(
    prefix="/internal/predictions",
    tags=["internal"],
)

FiniteNumber = StrictInt | StrictFloat

TRANSACTION_ID_PATTERN = r"^[A-Za-z0-9._:-]+$"
RISK_TIERS = ("APPROVE", "REVIEW", "HIGH_RISK")


class InternalTransaction(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    transaction_id: str = Field(
        min_length=1,
        max_length=64,
        pattern=TRANSACTION_ID_PATTERN,
    )
    step: StrictInt = Field(ge=0)
    type: Literal["CASH_IN", "CASH_OUT", "DEBIT", "PAYMENT", "TRANSFER"]
    amount: FiniteNumber = Field(ge=0, allow_inf_nan=False)
    name_orig: str = Field(min_length=1, max_length=64)
    oldbalance_org: FiniteNumber = Field(ge=0, allow_inf_nan=False)
    newbalance_orig: FiniteNumber = Field(ge=0, allow_inf_nan=False)
    name_dest: str = Field(min_length=1, max_length=64)
    oldbalance_dest: FiniteNumber = Field(ge=0, allow_inf_nan=False)
    newbalance_dest: FiniteNumber = Field(ge=0, allow_inf_nan=False)


class InternalPredictionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    transaction: InternalTransaction
    features: dict[str, FiniteNumber] = Field(min_length=1)
    model_version: str = Field(min_length=1, max_length=64)
    feature_schema_version: str = Field(min_length=1, max_length=16)
    fraud_probability: FiniteNumber = Field(ge=0, le=1, allow_inf_nan=False)
    risk_tier: Literal["APPROVE", "REVIEW", "HIGH_RISK"]
    threshold_review: FiniteNumber = Field(ge=0, le=1, allow_inf_nan=False)
    threshold_high_risk: FiniteNumber = Field(ge=0, le=1, allow_inf_nan=False)
    inference_ms: FiniteNumber = Field(ge=0, allow_inf_nan=False)
    event_ingested_at: datetime

    @field_validator("model_version")
    @classmethod
    def validate_model_version(cls, value: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9._-]+", value):
            raise ValueError("Invalid model_version format")
        return value

    @field_validator("feature_schema_version")
    @classmethod
    def validate_feature_schema_version(cls, value: str) -> str:
        if value != FEATURE_SCHEMA_VERSION:
            raise ValueError(
                f"feature_schema_version must be {FEATURE_SCHEMA_VERSION}"
            )
        return value

    @field_validator("event_ingested_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("event_ingested_at must include a timezone")
        return value

    @field_validator("features")
    @classmethod
    def validate_feature_names_and_values(
        cls, value: dict[str, FiniteNumber]
    ) -> dict[str, FiniteNumber]:
        if any(not name.strip() for name in value):
            raise ValueError("Feature names cannot be empty")
        expected = set(FEATURE_NAMES)
        supplied = set(value)
        if supplied != expected:
            missing = sorted(expected - supplied)
            unexpected = sorted(supplied - expected)
            raise ValueError(
                f"Feature names do not match schema; missing={missing}, "
                f"unexpected={unexpected}"
            )
        return value


def _prediction_matches(
    existing: FraudPrediction,
    payload: InternalPredictionRequest,
) -> bool:
    """Return whether a retry carries the exact previously stored decision."""
    incoming_features = {
        key: float(value) for key, value in payload.features.items()
    }
    return (
        existing.fraud_probability == float(payload.fraud_probability)
        and existing.risk_tier == payload.risk_tier
        and existing.threshold_review == float(payload.threshold_review)
        and existing.threshold_high_risk == float(payload.threshold_high_risk)
        and existing.features == incoming_features
        and existing.inference_ms == float(payload.inference_ms)
        and existing.event_ingested_at == payload.event_ingested_at
    )

def _risk_tier(
    probability: float,
    review_threshold: float,
    high_risk_threshold: float,
) -> str:
    if probability >= high_risk_threshold:
        return "HIGH_RISK"
    if probability >= review_threshold:
        return "REVIEW"
    return "APPROVE"


def _metadata_matches(
    request: InternalPredictionRequest,
    model: ModelVersion,
) -> bool:
    """Ensure the decision was produced using the registered model metadata."""
    return (
        request.feature_schema_version == model.feature_schema_version
        and math.isclose(
            float(request.threshold_review),
            float(model.threshold_review),
            rel_tol=0,
            abs_tol=1e-12,
        )
        and math.isclose(
            float(request.threshold_high_risk),
            float(model.threshold_high_risk),
            rel_tol=0,
            abs_tol=1e-12,
        )
    )


async def _authenticate_internal_token(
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


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_internal_prediction(
    payload: InternalPredictionRequest,
    response: Response,

    x_internal_token: str | None = Header(
        default=None,
        alias="X-Internal-Token",
    ),
    db: AsyncSession = Depends(get_db),
):
    """Persist one completed Flow A prediction.

    The endpoint is intended for trusted internal workers, not browser clients.
    """

    await _authenticate_internal_token(x_internal_token)

    # The model registry is the authoritative record of deployed model metadata.
    model_result = await db.execute(
        select(ModelVersion).where(
            ModelVersion.version == payload.model_version
        )
    )
    model = model_result.scalar_one_or_none()

    if model is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Unknown model_version",
        )

    if not _metadata_matches(payload, model):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Model feature schema or thresholds do not match the registry",
        )

    expected_tier = _risk_tier(
        float(payload.fraud_probability),
        float(payload.threshold_review),
        float(payload.threshold_high_risk),
    )

    if payload.risk_tier != expected_tier:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="risk_tier does not match fraud_probability and thresholds",
        )

    transaction_data = payload.transaction.model_dump()

    # PostgreSQL ON CONFLICT makes retries safe, including concurrent deliveries.
    transaction_statement = (
        pg_insert(Transaction)
        .values(
            **transaction_data,
            source="replay",
            owner_user_id=None,
        )
        .on_conflict_do_nothing(
            index_elements=[Transaction.transaction_id]
        )
    )

    decision_written_at = datetime.now(timezone.utc)

    prediction_statement = (
        pg_insert(FraudPrediction)
        .values(
            transaction_id=payload.transaction.transaction_id,
            model_version=payload.model_version,
            fraud_probability=float(payload.fraud_probability),
            risk_tier=payload.risk_tier,
            threshold_review=float(payload.threshold_review),
            threshold_high_risk=float(payload.threshold_high_risk),
            features={
                key: float(value)
                for key, value in payload.features.items()
            },
            inference_ms=float(payload.inference_ms),
            event_ingested_at=payload.event_ingested_at,
            decision_written_at=decision_written_at,
        )
        .on_conflict_do_nothing(
            index_elements=[
                FraudPrediction.transaction_id,
                FraudPrediction.model_version,
            ]
        )
        .returning(FraudPrediction.id)
    )

    try:
        await db.execute(transaction_statement)

        # Verify that an existing transaction ID refers to identical data.
        existing_transaction_result = await db.execute(
            select(Transaction).where(
                Transaction.transaction_id
                == payload.transaction.transaction_id
            )
        )
        existing_transaction = existing_transaction_result.scalar_one()

        for field, incoming_value in transaction_data.items():
            stored_value = getattr(existing_transaction, field)

            if stored_value != incoming_value:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        "Transaction ID already exists with different "
                        f"transaction data: {field}"
                    ),
                )

        inserted_result = await db.execute(prediction_statement)
        prediction_id = inserted_result.scalar_one_or_none()

        if prediction_id is not None:
            await db.commit()

            # Notification is best-effort and happens only after the new row
            # is committed. It must never turn a successful commit into a 500.
            event = {
                "type": "prediction",
                "id": prediction_id,
                "transaction_id": payload.transaction.transaction_id,
                "risk_tier": payload.risk_tier,
                "fraud_probability": float(payload.fraud_probability),
                "model_version": payload.model_version,
                "source": "replay",
                "decision_written_at": decision_written_at.isoformat(),
            }
            try:
                manager.broadcast(event)
            except Exception:
                # The persisted prediction remains successful even if
                # notification scheduling is unavailable.
                pass

            return {
                "prediction_id": prediction_id,
                "created": True,
            }

        # A previous delivery already stored this transaction/model pair.
        existing_result = await db.execute(
            select(FraudPrediction).where(
                FraudPrediction.transaction_id
                == payload.transaction.transaction_id,
                FraudPrediction.model_version == payload.model_version,
            )
        )
        existing_prediction = existing_result.scalar_one_or_none()

        if existing_prediction is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Prediction insert conflict but existing row was not found",
            )

        if not _prediction_matches(existing_prediction, payload):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Prediction identity already exists with different prediction data",
            )

        await db.commit()
        response.status_code = status.HTTP_200_OK

        return {
            "prediction_id": existing_prediction.id,
            "created": False,
        }

    except Exception:
        await db.rollback()
        raise
