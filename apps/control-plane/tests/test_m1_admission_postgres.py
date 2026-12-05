"""Strict admission API, transaction, and isolation checks on real PostgreSQL."""

import asyncio
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from app.db.database import set_tenant_context
from app.db.durable import claim_outbox
from app.db.models import AuditEvent, M1DispatchIntent, M1Run, M1RunAttempt
from app.main import create_app
from app.services.m1_admission import AdmissionRejected, ProfileRef, StrictApproval
from test_v2_authorization_postgres import POSTGRES_URL, bearer, browser_login, native_login, postgres_api
from workflo_schema.contracts import ExecutionPolicyBundleV1, PolicyComponentId, PolicyComponentV1


pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not POSTGRES_URL, reason="requires PostgreSQL runtime database")]
REPOSITORY = "example-org/fixture"
COMMIT = "1234567890abcdef1234567890abcdef12345678"
LIMITS = {"vcpu": 2, "memory_mib": 2048, "disk_mib": 4096, "timeout_seconds": 900}


class FixtureAuthority:
    """In-process synthetic approvals for the control-plane boundary tests."""

    def __init__(self):
        self.approvals = {}

    async def approve(self, db, request, *, actor_id):
        approval = self.approvals.get((actor_id, request.project_id))
        if approval is None or request.source.repository != approval.repository or request.source.commit != approval.commit:
            raise AdmissionRejected(403, "REPOSITORY_ACCESS_DENIED", "Repository or revision is not authorized.")
        return approval

    def prepare(self, account):
        project = account["project_id"]
        org = account["org_id"]
        actor = account["user_id"]
        profile = ProfileRef(id="python-pytest", version="1.0.0")
        payloads = {
            PolicyComponentId.RESOURCE: LIMITS,
            PolicyComponentId.NETWORK: {"default": "deny", "allowed_destinations": []},
            PolicyComponentId.MODEL: {"mode": "disabled"},
        }
        bundle = ExecutionPolicyBundleV1(
            bundle_id="pilot-default", organization_id=org, version="1",
            created_by={"user_id": actor, "organization_id": org},
            created_at="2026-12-01T00:00:00.000Z",
            components=tuple(PolicyComponentV1.build(
                component=component, version="1", authority="fixture", payload=payloads.get(component, {}),
            ) for component in PolicyComponentId),
        )
        runner = f"runner-{project[:8]}"
        self.approvals[actor, project] = StrictApproval(
            project_id=project, repository=REPOSITORY, commit=COMMIT, profile=profile,
            policy_bundle=bundle, image_digest="sha256:" + "a" * 64, runner_id=runner,
            pool_id=None, valid_until=datetime.now(timezone.utc) + timedelta(minutes=5),
        )
        return {
            "schema_version": "2", "project_id": project,
            "source": {"provider": "github", "repository": REPOSITORY,
                       "clone_url": f"https://github.com/{REPOSITORY}.git", "object_format": "sha1", "commit": COMMIT},
            "profile": profile.model_dump(), "policy": {"id": bundle.bundle_id, "digest": bundle.digest()},
            "runner_selector": {"runner_id": runner}, "resources": dict(LIMITS),
            "inference": {"mode": "disabled"}, "queue_if_busy": True,
        }


@pytest.fixture
def strict_admission_authority():
    return FixtureAuthority()


async def caller(client, authority):
    account, browser = await browser_login(client)
    return account, await native_login(client, browser), authority.prepare(account)


def keyed(token, key="admission-fixture"):
    return {**bearer(token), "Idempotency-Key": key}


async def test_atomic_strict_admission_and_idempotent_replay(postgres_api, strict_admission_authority):
    client, sessions = postgres_api
    account, token, payload = await caller(client, strict_admission_authority)
    first, second = await asyncio.gather(
        client.post("/v2/runs", headers=keyed(token), json=payload),
        client.post("/v2/runs", headers=keyed(token), json=dict(reversed(list(payload.items())))),
    )
    assert sorted([first.status_code, second.status_code]) == [200, 201]
    created, replay = (first, second) if first.status_code == 201 else (second, first)
    assert replay.headers["Idempotent-Replay"] == "true"
    result = created.json()
    assert result["state"] == "ADMITTED"
    assert result["run_id"] == replay.json()["run_id"]
    assert result["attempt_id"] == replay.json()["attempt_id"]
    assert result["source"] == {"repository": REPOSITORY, "commit": COMMIT}
    assert result["idempotency_key_digest"].startswith("sha256:")

    strict_admission_authority.approvals.clear()
    no_new_approval = await client.post("/v2/runs", headers=keyed(token), json=payload)
    assert no_new_approval.status_code == 200
    changed = {**payload, "queue_if_busy": False}
    conflict = await client.post("/v2/runs", headers=keyed(token), json=changed)
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"

    async with sessions.begin() as db:
        await set_tenant_context(db, account["project_id"])
        runs = (await db.scalars(select(M1Run))).all()
        attempts = (await db.scalars(select(M1RunAttempt))).all()
        intents = (await db.scalars(select(M1DispatchIntent))).all()
        assert len(runs) == len(attempts) == len(intents) == 1
        assert runs[0].requested_by == account["user_id"]
        assert ExecutionPolicyBundleV1.model_validate(runs[0].policy_bundle).digest() == payload["policy"]["digest"]
        assert attempts[0].run_id == runs[0].id
        assert intents[0].attempt_id == attempts[0].id
        assert intents[0].runner_id == payload["runner_selector"]["runner_id"]
        audit = (await db.scalars(select(AuditEvent).where(AuditEvent.action == "run.admitted"))).one()
        assert audit.resource_id == runs[0].id and audit.actor_id == account["user_id"]
        assert not await claim_outbox(db, worker_id="compatibility-fixture", lease_seconds=30)


async def test_admission_is_project_scoped_and_fails_closed(postgres_api, strict_admission_authority):
    client, sessions = postgres_api
    account_a, token_a, payload_a = await caller(client, strict_admission_authority)
    account_b, token_b, payload_b = await caller(client, strict_admission_authority)
    # Sharing a raw idempotency key across projects must not share an admission.
    response_a = await client.post("/v2/runs", headers=keyed(token_a), json=payload_a)
    response_b = await client.post("/v2/runs", headers=keyed(token_b), json=payload_b)
    assert response_a.status_code == response_b.status_code == 201
    run_a, run_b = response_a.json()["run_id"], response_b.json()["run_id"]
    assert run_a != run_b
    assert (await client.get(f"/v2/runs/{run_a}", headers=bearer(token_a))).json()["state"] == "ADMITTED"
    assert (await client.get(f"/v2/runs/{run_b}", headers=bearer(token_a))).status_code == 404
    assert (await client.post("/v2/runs", headers=keyed(token_a), json=payload_b)).status_code == 404
    async with sessions.begin() as db:
        await set_tenant_context(db, account_b["project_id"])
        assert await db.get(M1Run, run_a) is None
        assert await db.get(M1Run, run_b) is not None
        assert len((await db.scalars(select(M1DispatchIntent))).all()) == 1

    async with AsyncClient(transport=ASGITransport(app=create_app()), base_url="http://m1.test") as offline:
        missing = await offline.post("/v2/runs", headers=keyed(token_a, "unavailable-authority"), json=payload_a)
        assert missing.status_code == 503
        assert missing.json()["error"]["code"] == "SERVICE_UNAVAILABLE"

    invalid_commit = deepcopy(payload_a)
    invalid_commit["source"]["commit"] = "main"
    invalid = await client.post("/v2/runs", headers=keyed(token_a, "invalid-source"), json=invalid_commit)
    assert invalid.status_code == 400 and invalid.json()["error"]["code"] == "INVALID_COMMIT_ID"
    excessive = deepcopy(payload_a)
    excessive["resources"]["vcpu"] = LIMITS["vcpu"] + 1
    assert (await client.post("/v2/runs", headers=keyed(token_a, "excessive-resources"), json=excessive)).status_code == 422
    org_target = (account_a["user_id"], account_a["project_id"])
    strict_admission_authority.approvals[org_target] = replace(
        strict_admission_authority.approvals[org_target], project_id=account_b["project_id"],
    )
    assert (await client.post("/v2/runs", headers=keyed(token_a, "wrong-approval"), json=payload_a)).status_code == 422
    async with sessions.begin() as db:
        await set_tenant_context(db, account_a["project_id"])
        assert len((await db.scalars(select(M1Run))).all()) == 1


async def test_dispatch_insert_failure_rolls_back_the_entire_admission(postgres_api, strict_admission_authority):
    client, sessions = postgres_api
    account, token, payload = await caller(client, strict_admission_authority)

    def reject_intent(session, _flush_context, _instances):
        if any(isinstance(row, M1DispatchIntent) for row in session.new):
            raise RuntimeError("injected strict intent failure")

    event.listen(Session, "before_flush", reject_intent)
    try:
        with pytest.raises(RuntimeError, match="injected strict intent failure"):
            await client.post("/v2/runs", headers=keyed(token), json=payload)
    finally:
        event.remove(Session, "before_flush", reject_intent)
    async with sessions.begin() as db:
        await set_tenant_context(db, account["project_id"])
        for model in (M1Run, M1RunAttempt, M1DispatchIntent):
            assert not (await db.scalars(select(model))).all()
        assert not (await db.scalars(select(AuditEvent).where(AuditEvent.action == "run.admitted"))).all()
    assert (await client.post("/v2/runs", headers=keyed(token), json=payload)).status_code == 201
