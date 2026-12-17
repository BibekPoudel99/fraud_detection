-- B9: Database-level append-only protections.
-- Apply through the Alembic migration:
-- b9a7c31d2e4f_append_only_triggers.py
--
-- UPDATE and DELETE are rejected for:
--   fraud_predictions
--   model_versions
--   etl_runs
--
-- audit_logs permits UPDATE of review_status only.
-- DELETE is always rejected.
--
-- Each statement is intentionally separate for asyncpg compatibility.
--
-- Limitations:
--   - TRUNCATE is not covered by these row-level triggers.
--   - A database owner/superuser can disable or drop triggers.
--   - These controls do not replace application RBAC.

-- ---- upgrade ----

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

CREATE TRIGGER fraud_predictions_append_only
BEFORE UPDATE OR DELETE ON fraud_predictions
FOR EACH ROW EXECUTE FUNCTION forbid_update_delete();

CREATE TRIGGER model_versions_append_only
BEFORE UPDATE OR DELETE ON model_versions
FOR EACH ROW EXECUTE FUNCTION forbid_update_delete();

CREATE TRIGGER etl_runs_append_only
BEFORE UPDATE OR DELETE ON etl_runs
FOR EACH ROW EXECUTE FUNCTION forbid_update_delete();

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

CREATE TRIGGER audit_logs_guard
BEFORE UPDATE OR DELETE ON audit_logs
FOR EACH ROW EXECUTE FUNCTION audit_logs_guard();

-- ---- downgrade ----

DROP TRIGGER audit_logs_guard ON audit_logs;
DROP FUNCTION audit_logs_guard();

DROP TRIGGER etl_runs_append_only ON etl_runs;
DROP TRIGGER model_versions_append_only ON model_versions;
DROP TRIGGER fraud_predictions_append_only ON fraud_predictions;

DROP FUNCTION forbid_update_delete();
