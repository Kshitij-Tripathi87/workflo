-- Day 3 agent mission persistence.
--
-- The tables themselves are created by SQLAlchemy metadata during
-- bootstrap_schema (they are ORM models). This migration adds the
-- tenant-scoped RLS contract and the append-only history rules.
--
-- agent_missions / agent_mission_tasks: project-scoped, mutable lifecycle
-- status only (no cross-project visibility).
-- agent_activity: append-only bounded summaries; UPDATE and DELETE denied.
--
-- Every statement is guarded: rehearsal/upgrade schemas may apply migrations
-- before the ORM tables exist (bootstrap creates them first in production).

DO $$
DECLARE t text;
BEGIN
 FOREACH t IN ARRAY ARRAY['agent_missions','agent_mission_tasks','agent_activity'] LOOP
   IF to_regclass(t) IS NULL THEN CONTINUE; END IF;
   EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
   EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',t);
   EXECUTE format(
     'CREATE POLICY dispatch_scope ON %I USING(project_id=wf_dispatch_project()) '
     'WITH CHECK(project_id=wf_dispatch_project())',t);
 END LOOP;

 IF to_regclass('agent_activity') IS NOT NULL THEN
   EXECUTE 'CREATE POLICY immutable_history ON agent_activity AS RESTRICTIVE FOR UPDATE USING(false)';
   EXECUTE 'CREATE POLICY retain_history ON agent_activity AS RESTRICTIVE FOR DELETE USING(false)';
   EXECUTE 'CREATE INDEX IF NOT EXISTS agent_activity_order ON agent_activity(mission_id, seq)';
 END IF;
 IF to_regclass('agent_missions') IS NOT NULL THEN
   EXECUTE 'CREATE INDEX IF NOT EXISTS agent_missions_run ON agent_missions(project_id, run_id, created_at)';
 END IF;
 IF to_regclass('agent_mission_tasks') IS NOT NULL THEN
   EXECUTE 'CREATE INDEX IF NOT EXISTS agent_mission_tasks_mission ON agent_mission_tasks(mission_id)';
 END IF;
END $$;
