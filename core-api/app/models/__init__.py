"""Importing this package registers every table on Base.metadata (Alembic and tests rely on it)."""

from app.models.audit import AuditLog, EtlRun
from app.models.base import Base
from app.models.casework import InvestigationNote, WatchlistEntry
from app.models.nepse import NepseAnomalyFlag, NepseFloorsheetEvent
from app.models.prediction import FraudPrediction, ModelVersion
from app.models.transaction import Transaction
from app.models.user import Role, User

__all__ = [
    "AuditLog",
    "Base",
    "EtlRun",
    "FraudPrediction",
    "InvestigationNote",
    "ModelVersion",
    "NepseAnomalyFlag",
    "NepseFloorsheetEvent",
    "Role",
    "Transaction",
    "User",
    "WatchlistEntry",
]
