from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.constants import REVIEW_STATUSES, sql_in_list
from app.models.base import Base, created_at_column


class AuditLog(Base):
    """Analyst review trail. Insert-only, except that `review_status` may be updated and nothing
    else (README 5.13). There is no delete path.

    Allowed `review_status` values: decision D-2, `REVIEW_STATUSES` in app/constants.py.
    """

    __tablename__ = "audit_logs"
    __table_args__ = (
        CheckConstraint(
            f"review_status IN {sql_in_list(REVIEW_STATUSES)}", name="review_status_valid"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    prediction_id: Mapped[int] = mapped_column(
        ForeignKey("fraud_predictions.id"), nullable=False, index=True
    )
    actor_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    review_status: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = created_at_column()


class EtlRun(Base):
    """Insert-only record of an ETL step (batch feature build, replay priming, split).
    One row per finished run, so it never needs an UPDATE.
    """

    __tablename__ = "etl_runs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    kind: Mapped[str] = mapped_column(String(64), nullable=False)
    feature_schema_version: Mapped[str | None] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), nullable=False)  # e.g. ok / failed
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = created_at_column()
