"""Enforce append-only prediction, model, ETL, and audit records.

Revision ID: c730f6b2e8a1
Revises: 24b71bd6d6e3
"""

from typing import Sequence, Union

from alembic import op


revision: str = "c730f6b2e8a1"
down_revision: Union[str, None] = "24b71bd6d6e3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION forbid_update_delete() RETURNS trigger AS $$
        BEGIN
          RAISE EXCEPTION '% on % is not allowed: table is append-only',
            TG_OP, TG_TABLE_NAME USING ERRCODE = 'restrict_violation';
        END;
        $$ LANGUAGE plpgsql
        """
    )
    for table in ("fraud_predictions", "model_versions", "etl_runs"):
        op.execute(
            f"""
            CREATE TRIGGER {table}_append_only
            BEFORE UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION forbid_update_delete()
            """
        )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION audit_logs_guard() RETURNS trigger AS $$
        BEGIN
          IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'DELETE on audit_logs is not allowed'
              USING ERRCODE = 'restrict_violation';
          END IF;
          IF (to_jsonb(NEW) - 'review_status')
             IS DISTINCT FROM (to_jsonb(OLD) - 'review_status') THEN
            RAISE EXCEPTION 'only audit_logs.review_status may be updated'
              USING ERRCODE = 'restrict_violation';
          END IF;
          RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        """
        CREATE TRIGGER audit_logs_guard
        BEFORE UPDATE OR DELETE ON audit_logs
        FOR EACH ROW EXECUTE FUNCTION audit_logs_guard()
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER audit_logs_guard ON audit_logs")
    op.execute("DROP FUNCTION audit_logs_guard()")
    for table in ("etl_runs", "model_versions", "fraud_predictions"):
        op.execute(f"DROP TRIGGER {table}_append_only ON {table}")
    op.execute("DROP FUNCTION forbid_update_delete()")
