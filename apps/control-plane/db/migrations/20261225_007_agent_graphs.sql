CREATE TABLE agent_graphs (
 id uuid PRIMARY KEY,
 project_id varchar(36) NOT NULL,
 run_id varchar(36) NOT NULL,
 attempt_id varchar(36) NOT NULL,
 creator varchar(36) NOT NULL,
 request_key text NOT NULL,
 spec_digest text NOT NULL,
 document jsonb NOT NULL,
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 UNIQUE (project_id,creator,request_key),
 UNIQUE (project_id,attempt_id),
 FOREIGN KEY(project_id,run_id,attempt_id)
   REFERENCES run_attempts(project_id,run_id,id) ON DELETE CASCADE
);
ALTER TABLE agent_graphs ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_graphs FORCE ROW LEVEL SECURITY;
CREATE POLICY dispatch_scope ON agent_graphs USING(project_id=wf_dispatch_project())
 WITH CHECK(project_id=wf_dispatch_project());
CREATE INDEX active_project_graphs ON agent_graphs(project_id,attempt_id)
 WHERE document->>'state'='active';
