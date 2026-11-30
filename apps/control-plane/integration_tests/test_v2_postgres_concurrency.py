"""PostgreSQL integration test for concurrent /v2 run idempotency.

This test intentionally runs outside tests/conftest.py because the regular
control-plane unit suite replaces PostgreSQL with SQLite. It exercises the
real database unique constraint and the endpoint's rollback/re-authorize path.
"""

import asyncio
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import func, select

# Set before importing the application/settings/database modules.
import os
os.environ.setdefault("RLS_ENABLED", "false")

from app.api import v2
from app.db import database
from app.db.base import Base
from app.db.models import (
    DispatchOutbox,
    Organization,
    OrganizationMembership,
    Project,
    RunAttempt,
    TestRun,
    User,
)
from app.main import create_app


USER_ID = "00000000-0000-4000-8000-000000000001"
ORG_ID = "00000000-0000-4000-8000-000000000002"
PROJECT_ID = "00000000-0000-4000-8000-000000000003"
TOKEN = "Bearer postgres-concurrency-test-token"


def _body(commit: str) -> dict:
    return {
        "organization_id": ORG_ID,
        "project_id": PROJECT_ID,
        "source": {"provider": "github", "repository": "owner/repository", "commit": commit},
        "profile": {"id": "python-pytest", "version": "1"},
        "policy": {"id": "m1-default", "digest": "sha256:12345678"},
        "runner_pool": "default-linux-x86_64",
    }


@pytest.mark.asyncio
async def test_v2_postgres_concurrent_idempotency(monkeypatch):
    assert database.engine.dialect.name == "postgresql", (
        "This integration test must run against PostgreSQL, not SQLite"
    )

    async with database.engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    async with database.async_session_factory() as db:
        db.add(Organization(id=ORG_ID, name="PostgreSQL concurrency test"))
        await db.flush()
        db.add(Project(id=PROJECT_ID, org_id=ORG_ID, name="Concurrent project"))
        await db.flush()
        db.add(
            User(
                id=USER_ID,
                email="phase1-concurrency@example.invalid",
                password_hash="not-used-by-this-test",
                org_id=ORG_ID,
                project_id=PROJECT_ID,
            )
        )
        await db.flush()
        db.add(
            OrganizationMembership(
                id="00000000-0000-4000-8000-000000000004",
                organization_id=ORG_ID,
                user_id=USER_ID,
                role="developer",
                status="active",
            )
        )
        await db.commit()

    app = create_app()
    request_count = 8
    calls = 0
    gate = asyncio.Event()
    lock = asyncio.Lock()
    token = SimpleNamespace(scopes=["workflo:runs:create", "workflo:runs:read"])
    user = SimpleNamespace(id=USER_ID)

    async def fake_verify(authorization, db):
        nonlocal calls
        if authorization != TOKEN:
            from fastapi import HTTPException
            raise HTTPException(status_code=401, detail="Invalid test token")
        async with lock:
            calls += 1
            if calls == request_count:
                gate.set()
        await gate.wait()
        return token, user

    monkeypatch.setattr(v2, "verify_bearer_token", fake_verify)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # Concurrent identical requests must converge on exactly one run.
        headers = {"Authorization": TOKEN, "Idempotency-Key": "postgres-same-payload"}
        same_payload = await asyncio.gather(*[
            client.post("/v2/runs", json=_body("a" * 40), headers=headers)
            for _ in range(request_count)
        ])
        assert all(response.status_code == 201 for response in same_payload), [
            (response.status_code, response.text) for response in same_payload
        ]
        same_ids = {response.json()["run_id"] for response in same_payload}
        assert len(same_ids) == 1
        assert sum(bool(response.json().get("replayed")) for response in same_payload) == request_count - 1

        # Concurrent different payloads with one key: exactly one fingerprint
        # wins; the other payload must receive IDEMPOTENCY_CONFLICT.
        calls = 0
        gate = asyncio.Event()
        mixed_headers = {"Authorization": TOKEN, "Idempotency-Key": "postgres-mixed-payload"}
        mixed = await asyncio.gather(*[
            client.post("/v2/runs", json=_body(commit), headers=mixed_headers)
            for commit in (["b" * 40] * 4 + ["c" * 40] * 4)
        ])
        codes = [response.status_code for response in mixed]
        assert codes.count(201) == 4, [(r.status_code, r.text) for r in mixed]
        assert codes.count(409) == 4, [(r.status_code, r.text) for r in mixed]
        for response in mixed:
            if response.status_code == 409:
                assert response.json()["detail"] == "IDEMPOTENCY_CONFLICT"

    async with database.async_session_factory() as db:
        run_count = await db.scalar(select(func.count()).select_from(TestRun))
        outbox_count = await db.scalar(select(func.count()).select_from(DispatchOutbox))
        attempt_count = await db.scalar(select(func.count()).select_from(RunAttempt))
        assert run_count == 2
        assert outbox_count == 0
        assert attempt_count == 0

    async with database.engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
