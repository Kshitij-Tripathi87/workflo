\set ON_ERROR_STOP 0
\echo === setup as runtime role (orgs table has no RLS)
INSERT INTO organizations(id,name,plan_tier,created_at) VALUES ('org-a','A','free',now()),('org-b','B','free',now()) ON CONFLICT DO NOTHING;
BEGIN; SELECT set_config('app.current_project_id','proj-a',true);
INSERT INTO projects(id,org_id,name,config_json) VALUES ('proj-a','org-a','A','{}');
INSERT INTO api_keys(id,project_id,key_hash,label,scopes,created_at) VALUES ('key-a','proj-a','h','a','[]',now()); COMMIT;
BEGIN; SELECT set_config('app.current_project_id','proj-b',true);
INSERT INTO projects(id,org_id,name,config_json) VALUES ('proj-b','org-b','B','{}');
INSERT INTO api_keys(id,project_id,key_hash,label,scopes,created_at) VALUES ('key-b','proj-b','h','b','[]',now()); COMMIT;
\echo T1 no context sees projects (expect 0):
SELECT count(*) FROM projects;
\echo T2 no context sees api_keys (expect 0):
SELECT count(*) FROM api_keys;
\echo T3 tenant A sees only A:
BEGIN; SELECT set_config('app.current_project_id','proj-a',true) \g /dev/null
SELECT string_agg(id,',') FROM projects; SELECT string_agg(id,',') FROM api_keys; COMMIT;
\echo T4 tenant A inserting key for B (expect RLS violation):
BEGIN; SELECT set_config('app.current_project_id','proj-a',true) \g /dev/null
INSERT INTO api_keys(id,project_id,key_hash,label,scopes,created_at) VALUES ('evil','proj-b','h','x','[]',now()); ROLLBACK;
\echo T5 tenant A updating B rows (expect UPDATE 0):
BEGIN; SELECT set_config('app.current_project_id','proj-a',true) \g /dev/null
UPDATE api_keys SET label='pwn' WHERE project_id='proj-b'; ROLLBACK;
\echo T6 tenant A moving own key to B (expect RLS violation):
BEGIN; SELECT set_config('app.current_project_id','proj-a',true) \g /dev/null
UPDATE api_keys SET project_id='proj-b' WHERE id='key-a'; ROLLBACK;
\echo T7 context resets after commit (expect 0):
SELECT count(*) FROM api_keys;
\echo T8 lookup GUC set by session exposes all api_keys (defense-in-depth note):
BEGIN; SELECT set_config('app.api_key_lookup','on',true) \g /dev/null
SELECT count(*) FROM api_keys; ROLLBACK;
\echo T9 runtime can disable RLS? (expect error):
ALTER TABLE api_keys DISABLE ROW LEVEL SECURITY;
\echo T10 unprotected tenant-related tables readable without context:
SELECT 'organizations', count(*) FROM organizations UNION ALL SELECT 'org_data_keys', count(*) FROM org_data_keys UNION ALL SELECT 'users', count(*) FROM users UNION ALL SELECT 'dispatch_outbox', count(*) FROM dispatch_outbox;
