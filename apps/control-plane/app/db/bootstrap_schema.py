"""One-off PostgreSQL schema bootstrap for production deployments.

Run this command with a dedicated schema-owner/migration DSN, never with the
runtime API role:

    DATABASE_URL=postgresql+asyncpg://schema_owner:.../workflo \
      python -m app.db.bootstrap_schema

This bootstraps the SQLAlchemy tables and applies the checked-in RLS policy
file. It is safe to re-run: create_all does not delete existing data and the
RLS script replaces its named policies before recreating them. The API runtime
must then use a distinct non-owner role with neither SUPERUSER nor BYPASSRLS.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from sqlalchemy import text

from app.db import models  # noqa: F401 — register all mapped tables
from app.db.base import Base
from app.db.database import engine


async def bootstrap_schema() -> None:
    if engine.dialect.name != "postgresql":
        raise RuntimeError("schema bootstrap is PostgreSQL-only")

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.execute(text("""
            ALTER TABLE deployment_actions
                ADD COLUMN IF NOT EXISTS qa_evidence json,
                ADD COLUMN IF NOT EXISTS qa_received_at timestamptz
        """))
        # Existing installs used VARCHAR(128), which cannot store the sealed
        # Argon2 value. Widen only when the old column definition is present.
        await conn.execute(text("""
            DO $$ BEGIN
                IF EXISTS (
                    SELECT 1 FROM information_schema.columns
                    WHERE table_schema = current_schema() AND table_name = 'users'
                      AND column_name = 'password_hash' AND data_type = 'character varying'
                ) THEN
                    ALTER TABLE users ALTER COLUMN password_hash TYPE TEXT;
                END IF;
            END $$;
        """))

    # In a source checkout, the SQL is next to the control-plane project.
    # In the container image, the package is installed into site-packages and
    # the SQL is copied to /app/db/rls; check the working directory first.
    sql_candidates = (
        Path.cwd() / "db" / "rls" / "001_tenant_rls.sql",
        Path(__file__).resolve().parents[2] / "db" / "rls" / "001_tenant_rls.sql",
    )
    sql_path = next((candidate for candidate in sql_candidates if candidate.is_file()), None)
    if sql_path is None:
        tried = ", ".join(str(candidate) for candidate in sql_candidates)
        raise FileNotFoundError(f"required tenant RLS SQL file missing; tried: {tried}")

    sql = sql_path.read_text(encoding="utf-8")
    # asyncpg supports executing a multi-statement SQL script when no bind
    # parameters are passed. Keep BEGIN/COMMIT from the reviewed SQL file so
    # the RLS policy changes are applied atomically.
    async with engine.connect() as conn:
        raw = await conn.get_raw_connection()
        driver = raw.driver_connection
        await driver.execute(sql)

    print("Schema bootstrap complete. Apply the runtime DATABASE_URL only after")
    print("the API role is non-owner, non-superuser, non-BYPASSRLS and has the")
    print("required tenant RLS policies. Production startup verifies those facts.")


async def _main_async() -> None:
    try:
        await bootstrap_schema()
    finally:
        await engine.dispose()


def main() -> None:
    asyncio.run(_main_async())


if __name__ == "__main__":
    main()
