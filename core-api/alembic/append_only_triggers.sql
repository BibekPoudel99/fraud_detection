-- STRETCH goal of S1-05 (NOT wired into any migration, NOT run in the sandbox).
-- Makes the append-only claim true at the database, not just in the code.
--
-- How to use, after the initial migration exists and passes:
--   alembic revision -m "append-only triggers"
--   In that file, paste each statement below into its OWN op.execute("""...""") call.
--   (One statement per call: the asyncpg driver cannot run several commands in one execute.)
--   Then test: UPDATE/DELETE on fraud_predictions must fail; UPDATE audit_logs SET
--   review_status = 'x' must work; UPDATE audit_logs SET actor_user_id = 1 must fail.
-- Not covered: TRUNCATE, and a superuser who drops the trigger. Say so in the viva.

-- ---- upgrade ----

CREATE OR REPLACE FUNCTION forbid_update_delete() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION '% on % is not allowed: table is append-only', TG_OP, TG_TABLE_NAME
    USING ERRCODE = 'restrict_violation';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER fraud_predictions_append_only BEFORE UPDATE OR DELETE ON fraud_predictions
  FOR EACH ROW EXECUTE FUNCTION forbid_update_delete();

CREATE TRIGGER model_versions_append_only BEFORE UPDATE OR DELETE ON model_versions
  FOR EACH ROW EXECUTE FUNCTION forbid_update_delete();

CREATE TRIGGER etl_runs_append_only BEFORE UPDATE OR DELETE ON etl_runs
  FOR EACH ROW EXECUTE FUNCTION forbid_update_delete();

CREATE OR REPLACE FUNCTION audit_logs_guard() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'DELETE on audit_logs is not allowed' USING ERRCODE = 'restrict_violation';
  END IF;
  IF (to_jsonb(NEW) - 'review_status') IS DISTINCT FROM (to_jsonb(OLD) - 'review_status') THEN
    RAISE EXCEPTION 'only audit_logs.review_status may be updated'
      USING ERRCODE = 'restrict_violation';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER audit_logs_guard BEFORE UPDATE OR DELETE ON audit_logs
  FOR EACH ROW EXECUTE FUNCTION audit_logs_guard();

-- ---- downgrade (again one op.execute per statement) ----

DROP TRIGGER audit_logs_guard ON audit_logs;
DROP FUNCTION audit_logs_guard();
DROP TRIGGER etl_runs_append_only ON etl_runs;
DROP TRIGGER model_versions_append_only ON model_versions;
DROP TRIGGER fraud_predictions_append_only ON fraud_predictions;
DROP FUNCTION forbid_update_delete();
