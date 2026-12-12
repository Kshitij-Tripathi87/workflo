"""Only the PostgreSQL schema owner runs these additive migrations."""

from hashlib import sha256
from pathlib import Path


async def migrate(driver, directory: Path):
    async with driver.transaction():
        await driver.execute("SELECT pg_advisory_xact_lock(720261210)")
        if not await driver.fetchval(
            "SELECT relowner = current_user::regrole FROM pg_class WHERE oid='oauth_tokens'::regclass"
        ):
            raise RuntimeError("Schema owner required")
        await driver.execute("""
            CREATE TABLE IF NOT EXISTS workflo_migrations (
                version text PRIMARY KEY, checksum text NOT NULL,
                applied_at timestamptz NOT NULL DEFAULT clock_timestamp()
            )
        """)
        applied = dict(
            await driver.fetch(
                "SELECT version, checksum FROM workflo_migrations ORDER BY version"
            )
        )
        paths = sorted(directory.glob("*.sql"))
        versions = [p.name for p in paths]
        if not paths or versions[: len(applied)] != list(applied):
            raise RuntimeError("Missing or reordered migration")
        for path in paths:
            data = path.read_bytes()
            checksum = sha256(data).hexdigest()
            if path.name in applied:
                if checksum != applied[path.name]:
                    raise RuntimeError(f"Migration checksum mismatch for {path.name}")
                continue
            await driver.execute(data.decode("utf8"))
            await driver.execute(
                "INSERT INTO workflo_migrations(version,checksum) VALUES ($1,$2)",
                path.name,
                checksum,
            )
