-- 001_tenant_rls.sql — PostgreSQL Row-Level Security (defense in depth).
--
-- SOC 2 CC6.1/CC6.7: tenant isolation is enforced by application code
-- (every query is project-scoped); THESE policies are the tripwire that
-- turns an application bug into a denial instead of a data leak.
--
-- Applying:
--   psql $DATABASE_URL -f db/rls/001_tenant_rls.sql
--
-- Operating model:
--   * The application connects as a NON-owner role (e.g. workflo_api).
--     FORCE ROW LEVEL SECURITY makes the policies apply even to the table
--     owner; keep migrations on the owner role (BYPASSRLS) instead.
--   * Every request-scoped session sets the tenant before querying:
--         SELECT set_config('app.current_project_id', '<project uuid>', true);
--     (transaction-local: resets automatically; no cross-request leakage
--     possible through the connection pool.) The app does this in
--     app.db.database.set_tenant_context.
--   * When the GUC is unset/empty, NULLIF(...) is NULL and every predicate
--    `= NULL` is false — DENY BY DEFAULT. Pre-RLS bootstrap scripts run
--    as the owner role.
--
-- Verify after applying (evidence for auditors):
--   SELECT relname, relrowsecurity FROM pg_class WHERE relname IN
--     ('projects','api_keys','test_runs','test_results','artifacts','audit_events');
--   -- As workflo_api with no GUC set: SELECT * FROM test_runs; -- 0 rows

BEGIN;

ALTER TABLE projects    ENABLE ROW LEVEL SECURITY;
ALTER TABLE projects    FORCE ROW LEVEL SECURITY;
ALTER TABLE api_keys    ENABLE ROW LEVEL SECURITY;
ALTER TABLE api_keys    FORCE ROW LEVEL SECURITY;
ALTER TABLE test_runs   ENABLE ROW LEVEL SECURITY;
ALTER TABLE test_runs   FORCE ROW LEVEL SECURITY;
ALTER TABLE run_attempts ENABLE ROW LEVEL SECURITY;
ALTER TABLE run_attempts FORCE ROW LEVEL SECURITY;
ALTER TABLE test_results ENABLE ROW LEVEL SECURITY;
ALTER TABLE test_results FORCE ROW LEVEL SECURITY;
ALTER TABLE artifacts   ENABLE ROW LEVEL SECURITY;
ALTER TABLE artifacts   FORCE ROW LEVEL SECURITY;
ALTER TABLE audit_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_events FORCE ROW LEVEL SECURITY;

-- projects: the row IS the tenant.
DROP POLICY IF EXISTS tenant_isolation_projects ON projects;
CREATE POLICY tenant_isolation_projects ON projects
    USING (id = NULLIF(current_setting('app.current_project_id', true), ''))
    WITH CHECK (id = NULLIF(current_setting('app.current_project_id', true), ''));

-- api_keys: scoped by project_id.
DROP POLICY IF EXISTS tenant_isolation_api_keys ON api_keys;
CREATE POLICY tenant_isolation_api_keys ON api_keys
    USING (project_id = NULLIF(current_setting('app.current_project_id', true), ''))
    WITH CHECK (project_id = NULLIF(current_setting('app.current_project_id', true), ''));

-- The raw API key identifies a project only AFTER its hash is validated.
-- Permit SELECT during the tightly scoped transaction-local authenticator
-- lookup, then the application turns this GUC off and binds the project ID
-- before decrypting/updating any candidate key. This policy grants SELECT
-- only; all writes remain subject to tenant_isolation_api_keys WITH CHECK.
DROP POLICY IF EXISTS api_key_auth_lookup ON api_keys;
CREATE POLICY api_key_auth_lookup ON api_keys
    FOR SELECT
    USING (current_setting('app.api_key_lookup', true) = 'on');

-- test_runs: scoped by project_id.
DROP POLICY IF EXISTS tenant_isolation_test_runs ON test_runs;
CREATE POLICY tenant_isolation_test_runs ON test_runs
    USING (project_id = NULLIF(current_setting('app.current_project_id', true), ''))
    WITH CHECK (project_id = NULLIF(current_setting('app.current_project_id', true), ''));

-- run_attempts: scoped by project_id (denormalized from the parent run).
-- One attempt = one sandbox execution; a retry is a NEW attempt row.
DROP POLICY IF EXISTS tenant_isolation_run_attempts ON run_attempts;
CREATE POLICY tenant_isolation_run_attempts ON run_attempts
    USING (project_id = NULLIF(current_setting('app.current_project_id', true), ''))
    WITH CHECK (project_id = NULLIF(current_setting('app.current_project_id', true), ''));

-- test_results / artifacts: scoped through their parent run.
DROP POLICY IF EXISTS tenant_isolation_test_results ON test_results;
CREATE POLICY tenant_isolation_test_results ON test_results
    USING (run_id IN (SELECT id FROM test_runs
                      WHERE project_id = NULLIF(current_setting('app.current_project_id', true), '')))
    WITH CHECK (run_id IN (SELECT id FROM test_runs
                           WHERE project_id = NULLIF(current_setting('app.current_project_id', true), '')));

DROP POLICY IF EXISTS tenant_isolation_artifacts ON artifacts;
CREATE POLICY tenant_isolation_artifacts ON artifacts
    USING (run_id IN (SELECT id FROM test_runs
                      WHERE project_id = NULLIF(current_setting('app.current_project_id', true), '')))
    WITH CHECK (run_id IN (SELECT id FROM test_runs
                           WHERE project_id = NULLIF(current_setting('app.current_project_id', true), '')));

-- audit_events: reads are tenant-scoped; inserts are allowed from any
-- authenticated session (rows are attributed server-side, and a denied
-- cross-tenant attempt must still be writable as an audit event).
DROP POLICY IF EXISTS tenant_isolation_audit_select ON audit_events;
CREATE POLICY tenant_isolation_audit_select ON audit_events
    FOR SELECT
    USING (project_id = NULLIF(current_setting('app.current_project_id', true), ''));

DROP POLICY IF EXISTS tenant_isolation_audit_insert ON audit_events;
CREATE POLICY tenant_isolation_audit_insert ON audit_events
    FOR INSERT
    WITH CHECK (true);

-- Strict admission is project-scoped, including its private dispatch intent.
DO $$ DECLARE
    table_name text;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'm1_runs', 'm1_run_attempts', 'm1_dispatch_intents',
        'm1_runner_presence', 'm1_runner_nonces', 'm1_runner_leases', 'm1_worker_progress',
        'deployment_keys', 'deployment_policies', 'deployment_nonces',
        'deployment_actions', 'deployment_dispatch', 'deployment_events', 'deployment_observer_presence'
    ] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', table_name);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', table_name);
        EXECUTE format('DROP POLICY IF EXISTS m1_project_isolation ON %I', table_name);
        EXECUTE format(
            'CREATE POLICY m1_project_isolation ON %I ' ||
            'USING (project_id = NULLIF(current_setting(''app.current_project_id'', true), '''')) ' ||
            'WITH CHECK (project_id = NULLIF(current_setting(''app.current_project_id'', true), ''''))',
            table_name
        );
    END LOOP;
END $$;

COMMIT;
