"""Agent mission API and RLS integration tests on real PostgreSQL.

The mission runtime needs ``wf_dispatch_project()`` and the FORCE-RLS runtime
role, so every test here requires WORKFLO_TEST_POSTGRES_URL (CI provisions the
authoritative PostgreSQL service). A mission is a deterministic inspection of
an admitted run: it must never change the parent run's Execution, QA, Trust or
Receipt dimensions.
"""

from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.dispatch import bind
from test_postgres_oauth_token_lifecycle import (  # noqa: F401
    account,
    api,
    pytestmark,
    url,
)
from test_runner_control import Workspace


def _key() -> str:
    return uuid4().hex


async def _mission(w, key, run_id=None):
    return await w.api.post(
        "/v2/runs/" + (run_id or w.run_id) + "/missions",
        params={"org": w.org, "project": w.pid},
        headers={**w.dev, "Idempotency-Key": key},
    )


async def _admitted(workspace):
    submitted = await workspace.submit()
    assert submitted.status_code == 201, submitted.text
    body = submitted.json()
    assert body["state"] == "ADMITTED"
    workspace.run_id = body["run_id"]
    return body


@pytest.fixture
async def workspace(api):  # noqa: F811
    prepared = await Workspace().prepare(api)
    await _admitted(prepared)
    return prepared


async def test_mission_inspects_admitted_run_without_changing_it(
    workspace, monkeypatch, tmp_path
):
    from app.core.config import settings

    monkeypatch.setattr(settings, "agent_evidence_dir", str(tmp_path))
    w = workspace
    before = await w.api.get(
        "/v2/runs/" + w.run_id, params={"org": w.org, "project": w.pid}, headers=w.dev
    )
    assert before.status_code == 200, before.text

    reply = await _mission(w, "inspect-1")
    assert reply.status_code == 201, reply.text
    mission = reply.json()

    assert mission["mission_type"] == "admission_consistency_v1"
    assert mission["status"] == "completed", mission
    assert mission["failure_code"] is None
    assert mission["run_id"] == w.run_id
    assert mission["source_commit"] == "a" * 40
    assert mission["profile"]["profile_id"] == "admission-inspector"
    assert len(mission["plan_digest"]) > 0
    # No model: inference is impossible, not merely unused.
    assert mission["usage"]["inference_requests"] == 0
    assert mission["usage"]["tokens"] == 0
    # Unmeasured dimensions stay honestly unavailable.
    assert mission["usage"]["cpu_ms"] is None
    assert mission["usage"]["peak_memory_mib"] is None
    assert mission["budget"]["max_cpu_ms"] is None
    # Evidence is a bounded development artifact with a digest.
    assert mission["evidence"]["classification"] == "DEVELOPMENT_ONLY"
    assert mission["evidence"]["digest"].startswith("sha256:")
    assert mission["evidence"]["size"] > 0
    assert [t["status"] for t in mission["tasks"]] == ["completed"]

    after = await w.api.get(
        "/v2/runs/" + w.run_id, params={"org": w.org, "project": w.pid}, headers=w.dev
    )
    assert after.status_code == 200, after.text
    # The agent report is not software execution: the run is unchanged.
    assert after.json() == before.json()


async def test_mission_idempotent_replay_and_conflict(workspace, monkeypatch, tmp_path):
    from app.core.config import settings

    monkeypatch.setattr(settings, "agent_evidence_dir", str(tmp_path))
    w = workspace
    first = await _mission(w, "same-key")
    assert first.status_code == 201, first.text
    assert first.json()["status"] == "completed", (
        first.json()["status"],
        first.json()["failure_code"],
    )
    replay = await _mission(w, "same-key")
    assert replay.status_code == 201, replay.text
    assert replay.json()["id"] == first.json()["id"]

    other = await w.submit(key="second-run")
    assert other.status_code == 201, other.text
    conflict = await _mission(w, "same-key", run_id=other.json()["run_id"])
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["code"] == "IDEMPOTENCY_CONFLICT"

    short = await _mission(w, "short", run_id=other.json()["run_id"])
    assert short.status_code == 422


async def test_mission_reads_and_cross_workspace_denial(workspace, monkeypatch, tmp_path):
    from app.core.config import settings

    monkeypatch.setattr(settings, "agent_evidence_dir", str(tmp_path))
    w = workspace
    created = (await _mission(w, "mission-read-1")).json()
    assert created["status"] == "completed", (
        created["status"],
        created["failure_code"],
    )

    registry = await w.api.get(
        "/v2/agent/registry", params={"org": w.org}, headers=w.dev
    )
    assert registry.status_code == 200, registry.text
    assert registry.json()["profiles"][0]["profile_id"] == "admission-inspector"
    assert registry.json()["tools"][0]["tool_id"] == "admission.read"

    listed = await w.api.get(
        "/v2/runs/" + w.run_id + "/missions",
        params={"org": w.org, "project": w.pid},
        headers=w.dev,
    )
    assert listed.status_code == 200, listed.text
    assert [m["id"] for m in listed.json()["items"]] == [created["id"]]

    detail = await w.api.get(
        "/v2/missions/" + created["id"],
        params={"org": w.org, "project": w.pid},
        headers=w.dev,
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["evidence"]["digest"] == created["evidence"]["digest"]

    activity = await w.api.get(
        "/v2/missions/" + created["id"] + "/activity",
        params={
            "org": w.org,
            "project": w.pid,
            "after_seq": 0,
            "limit": 100,
        },
        headers=w.dev,
    )
    assert activity.status_code == 200, activity.text
    events = activity.json()["items"]
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
    assert {e["action"] for e in events} >= {
        "mission.created",
        "task.started",
        "tool.executed",
        "mission.finished",
    }
    assert all(e["digest"] for e in events)

    # Another workspace's org/project cannot read this mission.
    outsider, other, _ = await account(w.api)
    denied = await w.api.get(
        "/v2/missions/" + created["id"],
        params={"org": outsider["org_id"], "project": outsider["project_id"]},
        headers=other,
    )
    assert denied.status_code == 404
    denied_activity = await w.api.get(
        "/v2/missions/" + created["id"] + "/activity",
        params={
            "org": outsider["org_id"],
            "project": outsider["project_id"],
            "after_seq": 0,
            "limit": 100,
        },
        headers=other,
    )
    assert denied_activity.status_code == 404


async def test_activity_append_only_invisible_cross_project_and_durable(
    workspace, monkeypatch, tmp_path
):
    from app.core.config import settings

    monkeypatch.setattr(settings, "agent_evidence_dir", str(tmp_path))
    w = workspace
    mission = (await _mission(w, "mission-rls-1")).json()

    engine = create_async_engine(url, pool_size=1)
    try:
        async with async_sessionmaker(engine)() as db:
            await bind(db, w.pid)
            visible = (
                await db.execute(
                    text("SELECT count(*) FROM agent_activity WHERE mission_id=:m"),
                    {"m": mission["id"]},
                )
            ).scalar()
            assert visible > 0
            updated = await db.execute(
                text("UPDATE agent_activity SET summary='forged' WHERE mission_id=:m"),
                {"m": mission["id"]},
            )
            assert updated.rowcount == 0
            deleted = await db.execute(
                text("DELETE FROM agent_activity WHERE mission_id=:m"),
                {"m": mission["id"]},
            )
            assert deleted.rowcount == 0
            await db.rollback()

        # Cross-project: a different bound project sees nothing.
        async with async_sessionmaker(engine)() as db:
            await bind(db, str(uuid4()))
            hidden = (
                await db.execute(
                    text("SELECT count(*) FROM agent_missions WHERE id=:m"),
                    {"m": mission["id"]},
                )
            ).scalar()
            assert hidden == 0
    finally:
        await engine.dispose()

    # Restart: a brand-new engine still reads the persisted mission.
    restart = create_async_engine(url, pool_size=1)
    try:
        async with async_sessionmaker(restart)() as db:
            await bind(db, w.pid)
            row = (
                await db.execute(
                    text(
                        "SELECT status,evidence_digest FROM agent_missions WHERE id=:m"
                    ),
                    {"m": mission["id"]},
                )
            ).one()
            assert row[0] == "completed"
            assert row[1].startswith("sha256:")
    finally:
        await restart.dispose()
