"""Owner-only migration rehearsal in an isolated schema."""

import os
import shutil
from pathlib import Path
from uuid import uuid4

import pytest

from app.db.migration_runner import migrate


@pytest.mark.asyncio
async def test_legacy_upgrade_and_recovery(tmp_path):
    if not os.getenv("WORKFLO_TEST_OWNER_DSN"):
        pytest.skip("Disposable schema owner required")
    import asyncpg

    db = await asyncpg.connect(
        os.environ["WORKFLO_TEST_OWNER_DSN"].replace("+asyncpg", "")
    )
    schema = "rehearsal_" + uuid4().hex
    directory = tmp_path / "sql"
    shutil.copytree(Path(__file__).resolve().parents[1] / "db/migrations", directory)
    try:
        await db.execute(f"CREATE SCHEMA {schema}; SET search_path TO {schema}")
        await db.execute("""
            CREATE TABLE organizations(id varchar(36) PRIMARY KEY);
            CREATE TABLE projects(id varchar(36) PRIMARY KEY, org_id varchar(36));
            CREATE TABLE test_runs(id varchar(36) PRIMARY KEY,project_id varchar(36),spec_json json);
            CREATE TABLE run_attempts(id varchar(36) PRIMARY KEY,project_id varchar(36),run_id varchar(36));
            CREATE TABLE dispatch_outbox(id varchar(36),project_id varchar(36),run_id varchar(36),
                attempt_id varchar(36),created_at timestamp,state text,event_type text);
            CREATE TABLE users(id varchar(36) PRIMARY KEY,org_id varchar(36),email text,password_hash varchar(128));
            CREATE TABLE oauth_tokens(access_token_hash varchar(255),refresh_token_hash varchar(255),
                organization_id text, revoked_at timestamp, access_token_expires_at timestamp);
            INSERT INTO oauth_tokens VALUES('old','bare',NULL,NULL,now()+interval '5 minutes'),
                ('old2','wfenc1:historical',NULL,NULL,now()+interval '5 minutes');
        """)
        await migrate(db, directory)
        await migrate(db, directory)
        assert (
            await db.fetchval(
                "SELECT count(*) FROM oauth_tokens WHERE refresh_revoked_at IS NOT NULL AND revoked_at IS NULL AND refresh_digest IS NULL"
            )
            == 2
        )
        assert await db.fetchval("SELECT legacy_count FROM token_cutover") == 2
        first = min(directory.glob("*.sql"))
        before = first.read_bytes()
        first.write_bytes(before + b"\n")
        with pytest.raises(RuntimeError, match="checksum"):
            await migrate(db, directory)
        first.write_bytes(before)
        bad = directory / "999_rollback.sql"
        bad.write_text("CREATE TABLE partial_state(id int); SELECT 1/0;")
        with pytest.raises(asyncpg.DivisionByZeroError):
            await migrate(db, directory)
        assert await db.fetchval("SELECT to_regclass('partial_state')") is None
        bad.unlink()
        await migrate(db, directory)
        assert await db.fetchval("SELECT count(*) FROM workflo_migrations") == 5
    finally:
        await db.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        await db.close()
