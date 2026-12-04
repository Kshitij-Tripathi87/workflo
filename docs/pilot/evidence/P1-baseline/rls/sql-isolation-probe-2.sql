BEGIN; SELECT set_config('app.current_project_id','proj-b',true) \g /dev/null
INSERT INTO projects(id,org_id,name,config_json) VALUES ('proj-b','org-b','B','{}');
INSERT INTO api_keys(id,project_id,key_hash,label,scopes,created_at) VALUES ('key-b','proj-b','hb','b','[]',now()); COMMIT;
\echo T3b tenant A sees (expect proj-a / key-a only):
BEGIN; SELECT set_config('app.current_project_id','proj-a',true) \g /dev/null
SELECT string_agg(id,',') FROM projects; SELECT string_agg(id,',') FROM api_keys; COMMIT;
\echo T3c tenant B sees (expect proj-b / key-b only):
BEGIN; SELECT set_config('app.current_project_id','proj-b',true) \g /dev/null
SELECT string_agg(id,',') FROM projects; SELECT string_agg(id,',') FROM api_keys; COMMIT;
\echo T5b tenant A updates/deletes B rows (expect UPDATE 0, DELETE 0):
BEGIN; SELECT set_config('app.current_project_id','proj-a',true) \g /dev/null
UPDATE api_keys SET label='pwn' WHERE id='key-b'; DELETE FROM projects WHERE id='proj-b'; ROLLBACK;
\echo T2b no context (expect 0 0):
SELECT count(*) FROM projects; SELECT count(*) FROM api_keys;
