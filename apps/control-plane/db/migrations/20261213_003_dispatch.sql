-- No second queue. The legacy worker only takes 'pending' rows.
CREATE TABLE runner_policies (
 project_id varchar(36) PRIMARY KEY, org_id varchar(36) NOT NULL,
 policy jsonb NOT NULL, digest text NOT NULL,
 FOREIGN KEY (org_id,project_id) REFERENCES projects(org_id,id) ON DELETE CASCADE
);
CREATE TABLE enrolled_runners (
 id uuid PRIMARY KEY, project_id varchar(36) NOT NULL REFERENCES runner_policies ON DELETE CASCADE,
 pool uuid NOT NULL, slots integer NOT NULL CHECK(slots BETWEEN 1 AND 8),
 registration text NOT NULL, UNIQUE(project_id,registration),
 token_hash text UNIQUE, token_until timestamptz NOT NULL,
 public_key text, host_key text NOT NULL, image text, profile text,
 status text NOT NULL CHECK(status IN ('pending','active','draining','revoked')),
 CHECK (public_key IS NULL OR public_key<>host_key),
 UNIQUE(project_id,id)
);
CREATE TABLE runner_nonces (
 project_id varchar(36) NOT NULL, runner_id uuid NOT NULL,
 jti text NOT NULL, expires_at timestamptz NOT NULL,
 PRIMARY KEY(runner_id,jti),
 FOREIGN KEY(project_id,runner_id) REFERENCES enrolled_runners(project_id,id) ON DELETE CASCADE
);
ALTER TABLE test_runs ADD CONSTRAINT run_project_identity UNIQUE(project_id,id);
ALTER TABLE run_attempts ADD CONSTRAINT attempt_identity UNIQUE(project_id,run_id,id);
ALTER TABLE dispatch_outbox
 ADD COLUMN lease_id uuid,
 ADD COLUMN claim_key text,
 ADD COLUMN assignment jsonb,
 ADD COLUMN generation integer NOT NULL DEFAULT 0,
 ADD COLUMN seq integer NOT NULL DEFAULT 0,
 ADD COLUMN stop_reason text,
 ADD COLUMN runner_id uuid,
 ADD COLUMN assignment_deadline timestamptz,
 ADD CONSTRAINT dispatch_attempt_identity FOREIGN KEY(project_id,run_id,attempt_id)
 REFERENCES run_attempts(project_id,run_id,id) ON DELETE CASCADE,
 ADD CONSTRAINT dispatch_runner_identity FOREIGN KEY(project_id,runner_id)
 REFERENCES enrolled_runners(project_id,id);
CREATE UNIQUE INDEX runner_request ON dispatch_outbox(runner_id,claim_key);
CREATE UNIQUE INDEX runner_one_live_attempt ON dispatch_outbox(run_id)
 WHERE event_type='runner.dispatch' AND state IN ('ready','leased','stopping','lost');
CREATE INDEX runner_claim_order ON dispatch_outbox(project_id,created_at,id)
 WHERE event_type='runner.dispatch' AND state='ready';
CREATE TABLE run_events (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 project_id varchar(36) NOT NULL, run_id varchar(36) NOT NULL, attempt_id varchar(36) NOT NULL,
 actor text NOT NULL, kind text NOT NULL, seq integer, digest text NOT NULL,
 schema_version integer NOT NULL DEFAULT 2, occurred_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 UNIQUE(attempt_id,seq),
 FOREIGN KEY(project_id,run_id,attempt_id) REFERENCES run_attempts(project_id,run_id,id)
);
CREATE FUNCTION wf_dispatch_project() RETURNS text LANGUAGE sql STABLE AS $$
 SELECT nullif(current_setting('app.dispatch_project',true),'')
$$;
DO $$
DECLARE t text;
BEGIN
 FOREACH t IN ARRAY ARRAY['runner_policies','enrolled_runners','runner_nonces','run_events'] LOOP
   EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
   EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',t);
   EXECUTE format('CREATE POLICY dispatch_scope ON %I USING(project_id=wf_dispatch_project()) WITH CHECK(project_id=wf_dispatch_project())',t);
 END LOOP;
END $$;
CREATE POLICY immutable_history ON run_events AS RESTRICTIVE FOR UPDATE USING(false);
CREATE POLICY retain_history ON run_events AS RESTRICTIVE FOR DELETE USING(false);
ALTER TABLE dispatch_outbox ENABLE ROW LEVEL SECURITY;
ALTER TABLE dispatch_outbox FORCE ROW LEVEL SECURITY;
CREATE POLICY dispatch_scope ON dispatch_outbox USING (
 (event_type<>'runner.dispatch' AND wf_dispatch_project() IS NULL)
 OR (event_type='runner.dispatch' AND project_id=wf_dispatch_project())
);
CREATE POLICY dispatch_boundary ON test_runs AS RESTRICTIVE USING (
 CASE WHEN spec_json->>'channel'='runner' THEN project_id=wf_dispatch_project()
 ELSE wf_dispatch_project() IS NULL END
);
CREATE POLICY attempt_boundary ON run_attempts AS RESTRICTIVE USING (
 EXISTS(SELECT 1 FROM test_runs r WHERE r.id=run_attempts.run_id AND r.project_id=run_attempts.project_id)
);
