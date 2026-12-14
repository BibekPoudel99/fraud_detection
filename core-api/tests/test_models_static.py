"""Checks on the model definitions that need no database."""

from app.models import Base, Transaction

EXPECTED_TABLES = {
    "roles",
    "users",
    "transactions",
    "fraud_predictions",
    "model_versions",
    "audit_logs",
    "etl_runs",
    "investigation_notes",
    "watchlist",
    "nepse_floorsheet_events",
    "nepse_anomaly_flags",
}


def test_all_tables_are_registered_and_no_session_table():
    assert set(Base.metadata.tables) == EXPECTED_TABLES  # sessions live in Redis


def test_transactions_has_no_label_column():
    cols = {c.lower() for c in Transaction.__table__.columns.keys()}
    assert not cols & {"isfraud", "is_fraud", "isflaggedfraud", "is_flagged_fraud", "label"}


def test_prediction_unique_constraint_and_latency_columns_exist():
    t = Base.metadata.tables["fraud_predictions"]
    unique_sets = [
        tuple(c.name for c in con.columns)
        for con in t.constraints
        if con.__class__.__name__ == "UniqueConstraint"
    ]
    assert ("transaction_id", "model_version") in unique_sets
    assert {"event_ingested_at", "decision_written_at", "features", "inference_ms"} <= set(
        t.columns.keys()
    )


def test_prediction_field_names_match_api_contract_section_5():
    cols = set(Base.metadata.tables["fraud_predictions"].columns.keys())
    assert {"fraud_probability", "risk_tier", "model_version", "inference_ms"} <= cols
