"""Enforce append-only audit tables.

Revision ID: b9a7c31d2e4f
Revises: 24b71bd6d6e3
"""

from typing import Sequence, Union

from alembic import op

revision: str = "b9a7c31d2e4f"
down_revision: Union[str, None] = "24b71bd6d6e3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Each statement is executed separately for asyncpg compatibility.
    op.execute("""
        CREATE OR REPLACE FUNCTION forbid_update_delete()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION
                '% on % is not allowed: table is append-only',
                TG_OP, TG_TABLE_NAME
                USING ERRCODE = 'restrict_violation';
        END;
        $$;
    """)

    op.execute("""
        CREATE TRIGGER fraud_predictions_append_only
        BEFORE UPDATE OR DELETE ON fraud_predictions
        FOR EACH ROW EXECUTE FUNCTION forbid_update_delete();
    """)

    op.execute("""
        CREATE TRIGGER model_versions_append_only
        BEFORE UPDATE OR DELETE ON model_versions
        FOR EACH ROW EXECUTE FUNCTION forbid_update_delete();
    """)

    op.execute("""
        CREATE TRIGGER etl_runs_append_only
        BEFORE UPDATE OR DELETE ON etl_runs
        FOR EACH ROW EXECUTE FUNCTION forbid_update_delete();
    """)

    op.execute("""
        CREATE OR REPLACE FUNCTION audit_logs_guard()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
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
    """)

    op.execute("""
        CREATE TRIGGER audit_logs_guard
        BEFORE UPDATE OR DELETE ON audit_logs
        FOR EACH ROW EXECUTE FUNCTION audit_logs_guard();
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER audit_logs_guard ON audit_logs;")
    op.execute("DROP FUNCTION audit_logs_guard();")

    op.execute("DROP TRIGGER etl_runs_append_only ON etl_runs;")
    op.execute("DROP TRIGGER model_versions_append_only ON model_versions;")
    op.execute("DROP TRIGGER fraud_predictions_append_only ON fraud_predictions;")

    op.execute("DROP FUNCTION forbid_update_delete();")
