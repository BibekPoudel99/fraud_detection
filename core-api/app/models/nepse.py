"""Independent persistence models for NEPSE market activity."""

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Double,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at_column


class NepseFloorsheetEvent(Base):
    """One NEPSE floorsheet event, independent of PaySim transactions."""

    __tablename__ = "nepse_floorsheet_events"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("rate > 0", name="rate_positive"),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("buyer_broker > 0", name="buyer_broker_positive"),
        CheckConstraint("seller_broker > 0", name="seller_broker_positive"),
        Index("ix_nepse_floorsheet_symbol_timestamp", "symbol", "event_timestamp"),
    )

    event_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    data_source: Mapped[str] = mapped_column(String(32), nullable=False)
    contract_id: Mapped[str] = mapped_column(String(64), nullable=False)
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    buyer_broker: Mapped[int] = mapped_column(Integer, nullable=False)
    seller_broker: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    rate: Mapped[float] = mapped_column(Double, nullable=False)
    amount: Mapped[float] = mapped_column(Double, nullable=False)
    business_date: Mapped[date] = mapped_column(Date, nullable=False)
    event_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = created_at_column()


class NepseAnomalyFlag(Base):
    """Statistical anomaly assessment associated with one NEPSE event."""

    __tablename__ = "nepse_anomaly_flags"
    __table_args__ = (
        UniqueConstraint("event_id", name="uq_nepse_anomaly_flags_event"),
        Index("ix_nepse_anomaly_flags_is_anomaly", "is_anomaly"),
        Index("ix_nepse_anomaly_flags_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(
        ForeignKey("nepse_floorsheet_events.event_id", ondelete="CASCADE"),
        nullable=False,
    )
    is_anomaly: Mapped[bool] = mapped_column(Boolean, nullable=False)
    anomaly_reasons: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    z_scores: Mapped[dict[str, float]] = mapped_column(JSONB, nullable=False)
    baseline_count: Mapped[dict[str, int]] = mapped_column(JSONB, nullable=False)
    detection_method: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = created_at_column()
