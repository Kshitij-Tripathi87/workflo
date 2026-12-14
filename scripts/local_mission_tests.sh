#!/usr/bin/env bash
# Linux only. Run in the activated local launcher venv.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
launcher_paths() {
  python -c 'from local_workflo import ENV; print(ENV["PATH"]); print(ENV["PYTHONPATH"])'
}
mapfile -t paths < <(PYTHONPATH=scripts launcher_paths)
export PATH="${paths[0]}" PYTHONPATH="${paths[1]}"
dbdir=$(mktemp -d)
export PGHOST=127.0.0.1 PGPORT=56431 PGUSER=postgres PGDATABASE=postgres
PGPASSWORD=$(openssl rand -hex 32)
export PGPASSWORD
owner_password=$(openssl rand -hex 32)
runtime_password=$(openssl rand -hex 32)
printf '%s\n' "$PGPASSWORD" >"$dbdir/admin"
initdb -D "$dbdir/cluster" -U postgres --pwfile="$dbdir/admin" -A scram-sha-256 --no-locale -E UTF8
pg_ctl -D "$dbdir/cluster" -l "$dbdir/log" -o "-k '' -h 127.0.0.1 -p 56431" start
trap 'pg_ctl -D "$dbdir/cluster" stop' EXIT
psql -X -v ON_ERROR_STOP=1 <<SQL
CREATE ROLE wf_owner LOGIN PASSWORD '$owner_password';
CREATE ROLE workflo_runtime LOGIN PASSWORD '$runtime_password';
CREATE DATABASE wfc OWNER wf_owner;
SQL
export WORKFLO_TEST_OWNER_DSN="postgresql+asyncpg://wf_owner:$owner_password@127.0.0.1:56431/wfc"
export WORKFLO_TEST_POSTGRES_URL="postgresql+asyncpg://workflo_runtime:$runtime_password@127.0.0.1:56431/wfc"
cd apps/control-plane
DATABASE_URL=$WORKFLO_TEST_OWNER_DSN python -m app.db.bootstrap_schema
PGPASSWORD="$owner_password" psql -X -v ON_ERROR_STOP=1 -U wf_owner -d wfc -c '
GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA public TO workflo_runtime;
REVOKE ALL ON token_cutover,workflo_migrations FROM workflo_runtime;'
if (($# == 0)); then
  set -- tests/test_agent_missions.py tests/test_runner_control.py
fi
echo "Private local test directory $dbdir"
python -m pytest -q -rs --tb=short --junitxml="$dbdir/tests.xml" "$@"
