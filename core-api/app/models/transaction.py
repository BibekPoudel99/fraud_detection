from datetime import datetime

from sqlalchemy import CheckConstraint, Double, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at_column


class Transaction(Base):
    """A transaction from PaySim replay, batch upload, or customer submission.

    PaySim-specific fields are nullable because customer submissions do not
    provide internal simulation balances or dataset-specific account details.
    Replay and batch ingestion must still validate their complete input.
    """

    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint(
            "type IN ('CASH_IN','CASH_OUT','DEBIT','PAYMENT','TRANSFER')",
            name="type_valid",
        ),
        CheckConstraint(
            "source IN ('replay','batch_upload','customer_submit')",
            name="source_valid",
        ),
    )

    transaction_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    step: Mapped[int | None] = mapped_column(Integer, nullable=True)
    type: Mapped[str] = mapped_column(String(16), nullable=False)
    amount: Mapped[float] = mapped_column(Double, nullable=False)
    name_orig: Mapped[str | None] = mapped_column(String(64), nullable=True)
    oldbalance_org: Mapped[float | None] = mapped_column(Double, nullable=True)
    newbalance_orig: Mapped[float | None] = mapped_column(Double, nullable=True)
    name_dest: Mapped[str] = mapped_column(String(64), nullable=False)
    oldbalance_dest: Mapped[float | None] = mapped_column(Double, nullable=True)
    newbalance_dest: Mapped[float | None] = mapped_column(Double, nullable=True)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    owner_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id"), index=True
    )
    created_at: Mapped[datetime] = created_at_column()
