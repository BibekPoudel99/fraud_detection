from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.constants import WATCHLIST_STATUSES, sql_in_list
from app.models.base import Base, created_at_column, updated_at_column


class InvestigationNote(Base):
    """Working notes on a transaction. Full CRUD (README 5.13): not part of the audit trail."""

    __tablename__ = "investigation_notes"

    id: Mapped[int] = mapped_column(primary_key=True)
    transaction_id: Mapped[str] = mapped_column(
        ForeignKey("transactions.transaction_id"), nullable=False, index=True
    )
    author_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = updated_at_column()


class WatchlistEntry(Base):
    """An account under heightened scrutiny. Full CRUD (README 5.13).

    Allowed `status` values: decision D-4, `WATCHLIST_STATUSES` in app/constants.py.
    """

    __tablename__ = "watchlist"
    __table_args__ = (
        CheckConstraint(
            f"status IN {sql_in_list(WATCHLIST_STATUSES)}", name="status_valid"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    account: Mapped[str] = mapped_column(String(64), nullable=False, index=True)  # PaySim account name
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="ACTIVE")
    reason: Mapped[str | None] = mapped_column(Text)
    added_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    created_at: Mapped[datetime] = created_at_column()
    updated_at: Mapped[datetime] = updated_at_column()
