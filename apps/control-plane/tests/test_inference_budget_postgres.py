"""PostgreSQL qualification for atomic organization-wide inference budgets."""

from __future__ import annotations

import asyncio
import os
import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.db.database import set_inference_org_context, set_tenant_context
from app.db.models import InferenceBudgetAccount
from app.services.inference_budget_service import (
    InferenceReservation,
    inference_usage_snapshot,
    reserve_inference,
    settle_inference,
)

OWNER_DSN = os.environ.get("WORKFLO_TEST_OWNER_DSN", "").strip()
RUNTIME_DSN = os.environ.get("WORKFLO_TEST_POSTGRES_URL", "").strip()

pytestmark = pytest.mark.skipif(
    not OWNER_DSN or not RUNTIME_DSN,
    reason="requires the disposable PostgreSQL owner and runtime DSNs from Control Plane CI",
)


@pytest.mark.asyncio
async def test_concurrent_projects_share_one_atomic_budget_and_scoped_usage(monkeypatch):
    """Concurrent projects cannot double-spend one organization's monthly cap."""
    import asyncpg

    monkeypatch.setattr(settings, "rls_enabled", True)
    monkeypatch.setattr(settings, "inference_monthly_token_limit", 1_000)
    monkeypatch.setattr(settings, "inference_monthly_request_limit", 10)

    organization_id = str(uuid.uuid4())
    project_a_id = str(uuid.uuid4())
    project_b_id = str(uuid.uuid4())
    owner_dsn = OWNER_DSN.replace("postgresql+asyncpg://", "postgresql://", 1)
    owner_dsn = owner_dsn.replace("postgres+asyncpg://", "postgres://", 1)
    owner = await asyncpg.connect(owner_dsn)
    runtime_engine = create_async_engine(RUNTIME_DSN, pool_size=4, max_overflow=0)
    sessions = async_sessionmaker(runtime_engine, expire_on_commit=False)

    try:
        await owner.execute(
            "INSERT INTO organizations (id, name) VALUES ($1, $2)",
            organization_id,
            "inference-budget-concurrency-test",
        )
        await owner.execute(
            "INSERT INTO projects (id, org_id, name, config_json) "
            "VALUES ($1, $2, $3, '{}'::json), ($4, $2, $5, '{}'::json)",
            project_a_id,
            organization_id,
            "inference-budget-project-a",
            project_b_id,
            "inference-budget-project-b",
        )

        start = asyncio.Event()

        async def attempt(project_id: str, label: str):
            async with sessions() as db:
                await start.wait()
                try:
                    result = await reserve_inference(
                        db,
                        organization_id=organization_id,
                        project_id=project_id,
                        session_id=f"concurrency-{label}",
                        model="budget-test-model",
                        reserved_tokens=600,
                    )
                    return result
                except HTTPException as exc:
                    return exc.status_code

        tasks = [
            asyncio.create_task(attempt(project_a_id, "a")),
            asyncio.create_task(attempt(project_b_id, "b")),
        ]
        await asyncio.sleep(0)
        start.set()
        results = await asyncio.gather(*tasks)

        admitted = [item for item in results if isinstance(item, InferenceReservation)]
        denied = [item for item in results if item == 429]
        assert len(admitted) == 1, results
        assert len(denied) == 1, results
        reservation = admitted[0]

        async with sessions() as db:
            settlement = await settle_inference(
                db,
                reservation,
                usage={"input_tokens": 20, "output_tokens": 30},
            )
            replay = await settle_inference(
                db,
                reservation,
                usage={"input_tokens": 500, "output_tokens": 500},
            )
        assert settlement.charged_tokens == replay.charged_tokens == 50

        async with sessions() as db:
            await set_inference_org_context(db, organization_id)
            await set_tenant_context(db, project_a_id)
            account_a = (
                await db.execute(
                    select(InferenceBudgetAccount).where(
                        InferenceBudgetAccount.org_id == organization_id
                    )
                )
            ).scalar_one()
            snapshot_a = await inference_usage_snapshot(
                db, organization_id=organization_id, project_id=project_a_id
            )
            snapshot_b = await inference_usage_snapshot(
                db, organization_id=organization_id, project_id=project_b_id
            )

        assert account_a.tokens_used == 50
        assert account_a.tokens_reserved == 0
        assert account_a.requests_used == 1
        assert snapshot_a["tokens_used"] == snapshot_b["tokens_used"] == 50
        assert snapshot_a["requests_used"] == snapshot_b["requests_used"] == 1

        visible_a = sum(item["requests"] for item in snapshot_a["project_events"])
        visible_b = sum(item["requests"] for item in snapshot_b["project_events"])
        assert (visible_a, visible_b) == (
            (1, 0) if reservation.project_id == project_a_id else (0, 1)
        )
    finally:
        await runtime_engine.dispose()
        await owner.execute("DELETE FROM organizations WHERE id = $1", organization_id)
        await owner.close()
