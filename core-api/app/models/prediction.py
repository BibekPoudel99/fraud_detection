from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Double,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at_column


class ModelVersion(Base):
    """Append-only. Key into every prediction; stores what is needed to reproduce a result."""

    __tablename__ = "model_versions"
    __table_args__ = (
        CheckConstraint(
            "threshold_review >= 0 AND threshold_review < threshold_high_risk "
            "AND threshold_high_risk <= 1",
            name="thresholds_ordered",
        ),
    )

    version: Mapped[str] = mapped_column(String(64), primary_key=True)
    algorithm: Mapped[str] = mapped_column(String(64), nullable=False)
    hyperparameters: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    library_versions: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    feature_schema_version: Mapped[str] = mapped_column(String(16), nullable=False)
    threshold_review: Mapped[float] = mapped_column(Double, nullable=False)
    threshold_high_risk: Mapped[float] = mapped_column(Double, nullable=False)
    metrics: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    artifact_path: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = created_at_column()


class FraudPrediction(Base):
    """Append-only audit trail of every score. Field names follow docs/API_CONTRACT.md section 5.

    Unique on (transaction_id, model_version): a retry or redelivery inserts the same row again,
    which must be a no-op (API_CONTRACT section 8, FEATURE_SPEC section 5 step 3).
    The two timestamps are the latency measurement: decision_written_at - event_ingested_at.
    """

    __tablename__ = "fraud_predictions"
    __table_args__ = (
        UniqueConstraint("transaction_id", "model_version", name="uq_fraud_predictions_txn_model"),
        CheckConstraint("fraud_probability >= 0 AND fraud_probability <= 1", name="probability_range"),
        CheckConstraint("risk_tier IN ('APPROVE','REVIEW','HIGH_RISK')", name="risk_tier_valid"),
        CheckConstraint("inference_ms >= 0", name="inference_ms_nonneg"),
        Index("ix_fraud_predictions_decision_written_at", "decision_written_at"),
        Index("ix_fraud_predictions_risk_tier", "risk_tier"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    transaction_id: Mapped[str] = mapped_column(
        ForeignKey("transactions.transaction_id"), nullable=False, index=True
    )
    model_version: Mapped[str] = mapped_column(
        ForeignKey("model_versions.version"), nullable=False
    )
    fraud_probability: Mapped[float] = mapped_column(Double, nullable=False)
    risk_tier: Mapped[str] = mapped_column(String(16), nullable=False)
    threshold_review: Mapped[float] = mapped_column(Double, nullable=False)
    threshold_high_risk: Mapped[float] = mapped_column(Double, nullable=False)
    features: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)  # the exact vector scored
    inference_ms: Mapped[float] = mapped_column(Double, nullable=False)
    event_ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    decision_written_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
