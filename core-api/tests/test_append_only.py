"""Database-level append-only trigger behavior."""

import importlib.util
from datetime import datetime, timezone
from pathlib import Path

import pytest
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.models import AuditLog, EtlRun, FraudPrediction, ModelVersion, Role, Transaction, User


def _migration_module():
    path = (
        Path(__file__).resolve().parents[1]
        / "alembic"
        / "versions"
        / "c730f6b2e8a1_append_only_guards.py"
    )
    spec = importlib.util.spec_from_file_location("append_only_migration", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Could not load append-only migration")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.anyio
async def test_migration_triggers_reject_updates_and_deletes(db_session):
    module = _migration_module()

    def apply_upgrade(connection):
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            module.upgrade()

    async_connection = await db_session.connection()
    await async_connection.run_sync(apply_upgrade)

    role = Role(name="fraud_analyst")
    db_session.add(role)
    await db_session.flush()
    user = User(
        email="append-only@example.com",
        password_hash="test-only-password-hash",
        role_id=role.id,
    )
    model = ModelVersion(
        version="append-only-test-v1",
        algorithm="test",
        hyperparameters={},
        library_versions={},
        feature_schema_version="1.0.0",
        threshold_review=0.5,
        threshold_high_risk=0.9,
        artifact_path="test-only",
    )
    db_session.add_all([user, model])
    await db_session.flush()
    transaction = Transaction(
        transaction_id="append-only-tx",
        type="TRANSFER",
        amount=1,
        name_dest="DEST_1",
        source="replay",
    )
    db_session.add(transaction)
    await db_session.flush()
    prediction = FraudPrediction(
        transaction_id=transaction.transaction_id,
        model_version=model.version,
        fraud_probability=0.95,
        risk_tier="HIGH_RISK",
        threshold_review=0.5,
        threshold_high_risk=0.9,
        features={"feature": 1.0},
        inference_ms=1.0,
        event_ingested_at=datetime.now(timezone.utc),
        decision_written_at=datetime.now(timezone.utc),
    )
    etl_run = EtlRun(
        kind="test",
        status="ok",
        started_at=datetime.now(timezone.utc),
        finished_at=datetime.now(timezone.utc),
        details={},
    )
    db_session.add_all([prediction, etl_run])
    await db_session.flush()
    audit = AuditLog(
        prediction_id=prediction.id,
        actor_user_id=user.id,
        review_status="PENDING",
    )
    db_session.add(audit)
    await db_session.commit()
    audit_id = audit.id
    user_id = user.id

    statements = (
        "UPDATE fraud_predictions SET inference_ms = inference_ms + 1",
        "DELETE FROM fraud_predictions",
        "UPDATE model_versions SET algorithm = 'changed'",
        "DELETE FROM model_versions",
        "UPDATE etl_runs SET status = 'failed'",
        "DELETE FROM etl_runs",
        "UPDATE audit_logs SET actor_user_id = actor_user_id + 1",
        "DELETE FROM audit_logs",
    )
    for statement in statements:
        with pytest.raises(DBAPIError):
            await db_session.execute(text(statement))
        await db_session.rollback()

    await db_session.execute(
        text("UPDATE audit_logs SET review_status = 'FALSE_POSITIVE'")
    )
    await db_session.commit()
    updated = await db_session.get(AuditLog, audit_id)
    assert updated is not None
    await db_session.refresh(updated)
    assert updated.review_status == "FALSE_POSITIVE"
    assert updated.actor_user_id == user_id

    def apply_downgrade(connection):
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            module.downgrade()

    async_connection = await db_session.connection()
    await async_connection.run_sync(apply_downgrade)
