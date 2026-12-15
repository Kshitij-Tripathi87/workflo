-- Apply once as the owner of a dedicated dashboard database.
CREATE SCHEMA dashboard;
REVOKE ALL ON SCHEMA dashboard FROM PUBLIC;
CREATE TABLE dashboard.sessions (
  slot smallint PRIMARY KEY CHECK (slot BETWEEN 1 AND 500),
  handle_hash char(64) UNIQUE NOT NULL,
  sealed bytea NOT NULL,
  expires_at timestamptz NOT NULL
);
GRANT USAGE ON SCHEMA dashboard TO wf_dashboard;
GRANT SELECT, INSERT, DELETE ON dashboard.sessions TO wf_dashboard;
