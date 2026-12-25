"""PostgreSQL qualification for atomic organization-wide inference budgets."""

from __future__ import annotations

import asyncio
import os
from test_postgres_oauth_token_lifecycle import account, api  # noqa: F401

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
@pytest.mark.parametrize("token_limit,money_limit", [(1000, 10000), (10000, 5000)])
async def test_concurrent_projects_share_one_atomic_budget_and_scoped_usage(monkeypatch, api, token_limit, money_limit):
    """Concurrent projects cannot double-spend one organization's monthly cap."""

    monkeypatch.setattr(settings, "rls_enabled", True)
    monkeypatch.setattr(settings, "inference_monthly_token_limit", token_limit)
    monkeypatch.setattr(settings, "inference_price", dict(
        provider="test", revision="first", model="budget-test-model", input_nusd=2, output_nusd=5
    ))
    monkeypatch.setattr(settings, "inference_monthly_limit_nusd", money_limit)
    monkeypatch.setattr(settings, "inference_monthly_request_limit", 10)

    user, headers, _ = await account(api)
    organization_id = user["org_id"]
    project_a_id = user["project_id"]
    created = await api.post(
        f"/v1/workspaces/{organization_id}/projects",
        headers=headers, json={"name": "inference-budget-project-b"},
    )
    assert created.status_code == 201, created.text
    project_b_id = created.json()["id"]
    runtime_engine = create_async_engine(RUNTIME_DSN, pool_size=4, max_overflow=0)
    sessions = async_sessionmaker(runtime_engine, expire_on_commit=False)

    try:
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
        monkeypatch.setattr(settings, "inference_price", None)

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

        assert account_a.charged_nusd == 190 and account_a.reserved_nusd == 0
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


@pytest.mark.asyncio
async def test_crash_recovery_is_scoped_and_never_refunds(api, monkeypatch):
    from datetime import timedelta
    from app.services import inference_budget_service as service

    monkeypatch.setattr(settings, "inference_monthly_token_limit", 1000)
    monkeypatch.setattr(settings, "inference_price", dict(
        provider="test", revision="second", model="fixture", input_nusd=2, output_nusd=5
    ))
    monkeypatch.setattr(settings, "inference_monthly_limit_nusd", 5000)
    user, _, _ = await account(api)
    args = dict(organization_id=user["org_id"], project_id=user["project_id"])
    engine = create_async_engine(RUNTIME_DSN)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        now = service._now().replace(day=12, hour=12)
        monkeypatch.setattr(service, "_now", lambda: now)
        async with sessions() as db:
            abandoned = await reserve_inference(
                db, **args, session_id="old", model="fixture", reserved_tokens=600
            )
        now += timedelta(hours=2)
        async with sessions() as db:
            with pytest.raises(HTTPException) as exc:
                await reserve_inference(
                    db, **args, session_id="new", model="fixture", reserved_tokens=500
                )
            assert exc.value.status_code == 429
        async with sessions() as db:
            late = await settle_inference(
                db, abandoned, usage={"input_tokens": 1, "output_tokens": 1}
            )
            assert late.status == "estimated" and late.charged_tokens == 600
            snapshot = await inference_usage_snapshot(db, **args)
            assert snapshot["cost"]["charged"] == 3000
            assert snapshot["tokens_reserved"] == 0
            assert snapshot["tokens_used"] == 600
            assert snapshot["requests_used"] == 1
    finally:
        await engine.dispose()
