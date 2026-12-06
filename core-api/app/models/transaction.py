from datetime import datetime

from sqlalchemy import CheckConstraint, Double, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at_column


class Transaction(Base):
    """One PaySim-shaped event. There is deliberately NO label column (isFraud / isFlaggedFraud):
    the label cannot leak into the live path if the live database cannot hold it.

    Money columns are double precision (SQLAlchemy `Double`), not NUMERIC: the feature function
    computes on Python floats, and parity (FEATURE_SPEC section 6.2) needs the same values back.
    """

    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint(
            "type IN ('CASH_IN','CASH_OUT','DEBIT','PAYMENT','TRANSFER')", name="type_valid"
        ),
        CheckConstraint(
            "source IN ('replay','batch_upload','customer_submit')", name="source_valid"
        ),
    )

    transaction_id: Mapped[str] = mapped_column(String(64), primary_key=True)  # API_CONTRACT: 1-64
    step: Mapped[int] = mapped_column(Integer, nullable=False)
    type: Mapped[str] = mapped_column(String(16), nullable=False)
    amount: Mapped[float] = mapped_column(Double, nullable=False)
    name_orig: Mapped[str] = mapped_column(String(64), nullable=False)
    oldbalance_org: Mapped[float] = mapped_column(Double, nullable=False)
    newbalance_orig: Mapped[float] = mapped_column(Double, nullable=False)
    name_dest: Mapped[str] = mapped_column(String(64), nullable=False)
    oldbalance_dest: Mapped[float] = mapped_column(Double, nullable=False)
    newbalance_dest: Mapped[float] = mapped_column(Double, nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    owner_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = created_at_column()
