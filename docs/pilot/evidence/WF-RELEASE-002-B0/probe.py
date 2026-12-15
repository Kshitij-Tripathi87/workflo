"""Disposable v1 PostgreSQL admission diagnostic. No execution or external traffic."""

import asyncio
import json
import os
import secrets
from collections import Counter
from uuid import uuid4

from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.db import database
from app.main import create_app
from app.services.api_key_service import ApiKeyService


async def main():
    url = make_url(os.environ["WORKFLO_TEST_POSTGRES_URL"])
    if (url.host, url.database, url.username) != (
        "127.0.0.1",
        "wfb",
        "workflo_runtime",
    ):
        raise SystemExit("Use a private disposable wfb database on loopback")
    settings.rls_enabled = True
    settings.dispatcher_enabled = True
    settings.require_idempotency_key = True
    settings.master_kek_hex = secrets.token_hex(32)
    settings.token_lookup_keys = "1:" + secrets.token_hex(32)
    engine = create_async_engine(url, hide_parameters=True)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    database.engine, database.async_session_factory = engine, factory
    await database.verify_production_database()
    project = str(uuid4())
    async with factory() as db:
        if await db.scalar(text("select count(*) from dispatch_outbox")):
            raise SystemExit("Expected empty outbox")
        key, _ = await ApiKeyService(db).create_key(project)
    # No lifespan startup. The dispatcher cannot acquire or execute synthetic work.
    barrier = asyncio.Barrier(50)
    body = {"repo_url": "https://github.com/example/repo.git", "probe_groups": ["test"]}
    async with AsyncClient(
        transport=ASGITransport(app=create_app()), base_url="http://test"
    ) as client:

        async def submit(index, payload, burst=False):
            if burst:
                await barrier.wait()
            try:
                response = await client.post(
                    "/v1/runs",
                    json=payload,
                    headers={
                        "X-Workflo-Key": key,
                        "Idempotency-Key": f"diag-{index:06d}",
                    },
                )
                return response.status_code, response.json().get("run_id"), None
            except Exception as exc:
                return (
                    500,
                    None,
                    [
                        type(exc).__name__,
                        getattr(getattr(exc, "orig", None), "sqlstate", None),
                    ],
                )

        rows = await asyncio.gather(*(submit(i, body, True) for i in range(50)))
        async with factory() as db:
            await database.set_tenant_context(db, project)
            counts = [
                await db.scalar(
                    text(f"select count(*) from {table} where project_id=:p"),
                    {"p": project},
                )
                for table in ("test_runs", "run_attempts", "dispatch_outbox")
            ]
            matches = (
                await db.execute(
                    text("""
                SELECT r.idempotency_key, r.id, a.id, o.id FROM test_runs r
                JOIN run_attempts a ON a.run_id=r.id AND a.project_id=r.project_id
                JOIN dispatch_outbox o ON o.run_id=r.id AND o.attempt_id=a.id AND o.project_id=r.project_id
                WHERE r.project_id=:p AND o.state='pending' ORDER BY 1
            """),
                    {"p": project},
                )
            ).all()
        replay = await submit(0, body)
        changed = await submit(
            0, dict(body, repo_url="https://github.com/example/other.git")
        )
    await engine.dispose()
    ledger = {k: [r, a, o] for k, r, a, o in matches}
    print(
        json.dumps(
            {
                "http": dict(Counter(x[0] for x in rows)),
                "counts": counts,
                "joined": len(matches),
                "replay": replay,
                "changed": changed,
                "entries": [
                    [i, *item, ledger.get(f"diag-{i:06d}")]
                    for i, item in enumerate(rows)
                ],
            }
        )
    )
    return int(
        counts != [50] * 3
        or len(matches) != 50
        or len(ledger) != 50
        or any(
            status != 200 or rid != ledger[f"diag-{i:06d}"][0]
            for i, (status, rid, _) in enumerate(rows)
        )
    )


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
