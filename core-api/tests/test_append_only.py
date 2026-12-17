"""PostgreSQL tests for B9 append-only triggers.

The db_session fixture creates a fresh schema in TEST_DATABASE_URL.
These tests install the same trigger definitions as the Alembic migration.
The migration itself is verified separately with Alembic upgrade/downgrade.
"""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.models import (
    AuditLog,
    EtlRun,
    FraudPrediction,
    ModelVersion,
    Role,
    Transaction,
    User,
)


@pytest.fixture
async def append_only_records(db_session):
    """Install B9 triggers and create one linked record for each protected table."""

    statements = [
        """
        CREATE OR REPLACE FUNCTION forbid_update_delete()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION
                '% on % is not allowed: table is append-only',
                TG_OP, TG_TABLE_NAME
                USING ERRCODE = 'restrict_violation';
        END;
        $$;
        """,
        """
        CREATE TRIGGER fraud_predictions_append_only
        BEFORE UPDATE OR DELETE ON fraud_predictions
        FOR EACH ROW EXECUTE FUNCTION forbid_update_delete();
        """,
        """
        CREATE TRIGGER model_versions_append_only
        BEFORE UPDATE OR DELETE ON model_versions
        FOR EACH ROW EXECUTE FUNCTION forbid_update_delete();
        """,
        """
        CREATE TRIGGER etl_runs_append_only
        BEFORE UPDATE OR DELETE ON etl_runs
        FOR EACH ROW EXECUTE FUNCTION forbid_update_delete();
        """,
        """
        CREATE OR REPLACE FUNCTION audit_logs_guard()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION
                    'DELETE on audit_logs is not allowed'
                    USING ERRCODE = 'restrict_violation';
            END IF;

            IF (to_jsonb(NEW) - 'review_status')
                IS DISTINCT FROM
               (to_jsonb(OLD) - 'review_status') THEN
                RAISE EXCEPTION
                    'only audit_logs.review_status may be updated'
                    USING ERRCODE = 'restrict_violation';
            END IF;

            RETURN NEW;
        END;
        $$;
        """,
        """
        CREATE TRIGGER audit_logs_guard
        BEFORE UPDATE OR DELETE ON audit_logs
        FOR EACH ROW EXECUTE FUNCTION audit_logs_guard();
        """,
    ]

    for statement in statements:
        await db_session.execute(text(statement))
    await db_session.commit()

    model = ModelVersion(
        version="append-only-test-v1",
        algorithm="test",
        hyperparameters={},
        library_versions={},
        feature_schema_version="1.0.0",
        threshold_review=0.5,
        threshold_high_risk=0.9,
        metrics={},
        artifact_path="test-only",
    )
    db_session.add(model)

    role = Role(name="fraud_analyst")
    db_session.add(role)
    await db_session.flush()

    user = User(
        email="append-only-actor@test.local",
        password_hash="test-only-password-hash",
        role_id=role.id,
    )
    db_session.add(user)

    transaction = Transaction(
        transaction_id="append-only-test-tx",
        step=1,
        type="TRANSFER",
        amount=100.0,
        name_orig="ORIGIN_TEST",
        oldbalance_org=200.0,
        newbalance_orig=100.0,
        name_dest="DEST_TEST",
        oldbalance_dest=0.0,
        newbalance_dest=100.0,
        source="replay",
        owner_user_id=None,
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
        features={"amount": 100.0},
        inference_ms=1.0,
        event_ingested_at=datetime.now(timezone.utc),
        decision_written_at=datetime.now(timezone.utc),
    )
    db_session.add(prediction)

    etl_run = EtlRun(
        kind="append_only_test",
        feature_schema_version="1.0.0",
        status="ok",
        started_at=datetime.now(timezone.utc),
        finished_at=datetime.now(timezone.utc),
        details={},
    )
    db_session.add(etl_run)
    await db_session.flush()

    audit = AuditLog(
        prediction_id=prediction.id,
        actor_user_id=user.id,
        review_status="PENDING",
    )
    db_session.add(audit)
    await db_session.commit()

    return {
        "model": model,
        "prediction": prediction,
        "etl_run": etl_run,
        "audit": audit,
        "user": user,
    }


async def assert_rejected(db_session, statement):
    with pytest.raises(DBAPIError):
        await db_session.execute(text(statement))
    await db_session.rollback()


@pytest.mark.anyio
async def test_model_versions_reject_update_and_delete(
    db_session, append_only_records
):
    await assert_rejected(
        db_session,
        """
        UPDATE model_versions
        SET algorithm = 'tampered'
        WHERE version = 'append-only-test-v1'
        """,
    )
    await assert_rejected(
        db_session,
        """
        DELETE FROM model_versions
        WHERE version = 'append-only-test-v1'
        """,
    )


@pytest.mark.anyio
async def test_etl_runs_reject_update_and_delete(
    db_session, append_only_records
):
    run_id = append_only_records["etl_run"].id

    await assert_rejected(
        db_session,
        f"UPDATE etl_runs SET status = 'failed' WHERE id = {run_id}",
    )
    await assert_rejected(
        db_session,
        f"DELETE FROM etl_runs WHERE id = {run_id}",
    )


@pytest.mark.anyio
async def test_fraud_predictions_reject_update_and_delete(
    db_session, append_only_records
):
    prediction_id = append_only_records["prediction"].id

    await assert_rejected(
        db_session,
        f"""
        UPDATE fraud_predictions
        SET risk_tier = 'REVIEW'
        WHERE id = {prediction_id}
        """,
    )
    await assert_rejected(
        db_session,
        f"DELETE FROM fraud_predictions WHERE id = {prediction_id}",
    )


@pytest.mark.anyio
async def test_audit_logs_reject_delete_and_non_status_update(
    db_session, append_only_records
):
    audit_id = append_only_records["audit"].id

    await assert_rejected(
        db_session,
        f"""
        UPDATE audit_logs
        SET created_at = created_at + interval '1 second'
        WHERE id = {audit_id}
        """,
    )
    await assert_rejected(
        db_session,
        f"DELETE FROM audit_logs WHERE id = {audit_id}",
    )


@pytest.mark.anyio
async def test_audit_logs_allow_review_status_update(
    db_session, append_only_records
):
    audit_id = append_only_records["audit"].id

    await db_session.execute(
        text("""
            UPDATE audit_logs
            SET review_status = 'CONFIRMED_FRAUD'
            WHERE id = :audit_id
        """),
        {"audit_id": audit_id},
    )
    await db_session.commit()

    status = await db_session.scalar(
        text("SELECT review_status FROM audit_logs WHERE id = :audit_id"),
        {"audit_id": audit_id},
    )
    assert status == "CONFIRMED_FRAUD"
