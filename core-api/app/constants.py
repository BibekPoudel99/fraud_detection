"""Names shared by models, dependencies and tests. One place, so nobody retypes a role string."""

from enum import StrEnum


class RoleName(StrEnum):
    """Values of roles.name. Display names (Admin, Fraud Analyst, Customer) are a UI concern."""

    ADMIN = "admin"
    FRAUD_ANALYST = "fraud_analyst"
    CUSTOMER = "customer"


SESSION_COOKIE_NAME = "session"

TRANSACTION_TYPES = ("CASH_IN", "CASH_OUT", "DEBIT", "PAYMENT", "TRANSFER")
TRANSACTION_SOURCES = ("replay", "batch_upload", "customer_submit")
RISK_TIERS = ("APPROVE", "REVIEW", "HIGH_RISK")  # same strings as shared/schemas/predict.py

# Decision D-2: allowed audit_logs.review_status values. The DB CHECK is built from this tuple.
REVIEW_STATUSES = ("PENDING", "CONFIRMED_FRAUD", "FALSE_POSITIVE")
# Decision D-4: allowed watchlist.status values. The DB CHECK is built from this tuple.
WATCHLIST_STATUSES = ("ACTIVE", "UNDER_REVIEW", "CLEARED")


def sql_in_list(values: tuple[str, ...]) -> str:
    """Render ('A','B') for a CHECK constraint. Values are our own constants, never user input."""
    return "(" + ",".join(f"'{v}'" for v in values) + ")"
