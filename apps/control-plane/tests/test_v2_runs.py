"""Integration coverage for the authenticated, admission-only /v2 run API.

Bearer verification is replaced with a deterministic identity fixture so
these tests exercise endpoint authorization and persistence without minting
synthetic JWTs. Live OAuth verification and PostgreSQL RLS are separate gates.
"""

import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.db import database
from app.db.models import (
    DispatchOutbox,
    Organization,
    OrganizationMembership,
    Project,
    RunAttempt,
    TestRun,
    User,
)

USER_ID = "00000000-0000-4000-8000-000000000001"
ORG_A = "00000000-0000-4000-8000-000000000002"
ORG_B = "00000000-0000-4000-8000-000000000003"
PROJECT_A = "00000000-0000-4000-8000-000000000004"
PROJECT_B = "00000000-0000-4000-8000-000000000005"
TOKEN = "Bearer phase1-test-token"


def _body(commit="a" * 40, organization_id=ORG_A, project_id=PROJECT_A):
    return {
        "organization_id": organization_id,
        "project_id": project_id,
        "source": {
            "provider": "github",
            "repository": "owner/repository",
            "commit": commit,
        },
        "profile": {"id": "python-pytest", "version": "1"},
        "policy": {"id": "m1-default", "digest": "sha256:12345678"},
        "runner_pool": "default-linux-x86_64",
    }


def _install_identity(monkeypatch, scopes=None):
    from app.api import v2

    token = SimpleNamespace(scopes=list(
        scopes if scopes is not None
        else ["workflo:runs:create", "workflo:runs:read"]
    ))
    user = SimpleNamespace(id=USER_ID)

    async def fake_verify(authorization, db):
        if authorization != TOKEN:
            raise HTTPException(status_code=401, detail="Missing or invalid Authorization header")
        return token, user

    monkeypatch.setattr(v2, "verify_bearer_token", fake_verify)


def _seed_domain(role="developer", with_membership=True):
    async def seed():
        async with database.async_session_factory() as db:
            org_a = Organization(id=ORG_A, name="Phase 1 Org A")
            org_b = Organization(id=ORG_B, name="Phase 1 Org B")
            db.add_all([org_a, org_b])
            await db.flush()

            project_a = Project(id=PROJECT_A, org_id=ORG_A, name="Project A")
            project_b = Project(id=PROJECT_B, org_id=ORG_B, name="Project B")
            db.add_all([project_a, project_b])
            await db.flush()

            user = User(
                id=USER_ID,
                email="phase1-user@example.invalid",
                password_hash="test-hash-not-used",
                org_id=ORG_A,
                project_id=PROJECT_A,
            )
            db.add(user)
            await db.flush()

            if with_membership:
                db.add(
                    OrganizationMembership(
                        id="00000000-0000-4000-8000-000000000006",
                        organization_id=ORG_A,
                        user_id=USER_ID,
                        role=role,
                        status="active",
                    )
                )
            await db.commit()

    asyncio.run(seed())


def _post_run(client, body=None, key="phase1-idempotency-key"):
    return client.post(
        "/v2/runs",
        json=body or _body(),
        headers={"Authorization": TOKEN, "Idempotency-Key": key},
    )


def test_v2_positive_submission_is_admitted_without_execution(client, monkeypatch):
    _seed_domain()
    _install_identity(monkeypatch)

    response = _post_run(client)

    assert response.status_code == 201, response.text
    data = response.json()
    assert data["run_id"]
    assert data["project_id"] == PROJECT_A
    assert data["status"] == "queued"
    assert data["replayed"] is False
    assert data["source"]["commit"] == "a" * 40

    async def verify_no_execution_work():
        async with database.async_session_factory() as db:
            run = await db.get(TestRun, data["run_id"])
            assert run is not None
            outbox_count = await db.scalar(select(func.count()).select_from(DispatchOutbox))
            attempt_count = await db.scalar(select(func.count()).select_from(RunAttempt))
            assert outbox_count == 0
            assert attempt_count == 0

    asyncio.run(verify_no_execution_work())


@pytest.mark.parametrize(
    "commit",
    [
        "A" * 40,
        "g" * 40,
        "a" * 39,
        "a" * 41,
        " " + "a" * 39,
    ],
)
def test_v2_rejects_noncanonical_commit_sha(client, commit):
    response = client.post(
        "/v2/runs",
        json=_body(commit=commit),
        headers={"Authorization": TOKEN, "Idempotency-Key": "phase1-sha-invalid"},
    )
    assert response.status_code == 422


def test_v2_requires_bearer_authentication(client, monkeypatch):
    _seed_domain()
    _install_identity(monkeypatch)

    response = client.post(
        "/v2/runs",
        json=_body(),
        headers={"Idempotency-Key": "phase1-no-auth"},
    )
    assert response.status_code == 401


def test_v2_requires_run_create_scope(client, monkeypatch):
    _seed_domain()
    _install_identity(monkeypatch, scopes=["workflo:runs:read"])

    response = _post_run(client, key="phase1-missing-scope")
    assert response.status_code == 403


def test_v2_non_member_is_not_disclosed(client, monkeypatch):
    _seed_domain(with_membership=False)
    _install_identity(monkeypatch)

    response = _post_run(client, key="phase1-non-member")
    assert response.status_code == 404


def test_v2_viewer_cannot_submit_runs(client, monkeypatch):
    _seed_domain(role="viewer")
    _install_identity(monkeypatch)

    response = _post_run(client, key="phase1-viewer-denied")
    assert response.status_code == 403


def test_v2_member_cannot_select_another_organizations_project(client, monkeypatch):
    _seed_domain()
    _install_identity(monkeypatch)

    response = _post_run(
        client,
        body=_body(project_id=PROJECT_B),
        key="phase1-cross-org",
    )
    assert response.status_code == 404


def test_v2_idempotency_replays_identical_payload_and_rejects_changes(client, monkeypatch):
    _seed_domain()
    _install_identity(monkeypatch)
    key = "phase1-idempotency-race"

    first = _post_run(client, _body(), key)
    second = _post_run(client, _body(), key)
    changed = _post_run(client, _body(commit="b" * 40), key)

    assert first.status_code == 201, first.text
    assert second.status_code == 201, second.text
    assert first.json()["run_id"] == second.json()["run_id"]
    assert second.json()["replayed"] is True
    assert changed.status_code == 409
    assert changed.json()["detail"] == "IDEMPOTENCY_CONFLICT"


def test_v2_status_returns_admission_state_without_attempt_or_sandbox(client, monkeypatch):
    _seed_domain()
    _install_identity(monkeypatch)
    created = _post_run(client, key="phase1-status-read")
    assert created.status_code == 201, created.text
    run_id = created.json()["run_id"]

    response = client.get(
        f"/v2/runs/{run_id}",
        params={"organization_id": ORG_A, "project_id": PROJECT_A},
        headers={"Authorization": TOKEN},
    )

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["run_id"] == run_id
    assert data["status"] == "queued"
    assert "attempt" not in data
    assert "sandbox_id" not in data


def test_v2_status_requires_read_scope(client, monkeypatch):
    _seed_domain()
    _install_identity(monkeypatch, scopes=["workflo:runs:create"])
    created = _post_run(client, key="phase1-read-scope-setup")
    assert created.status_code == 201, created.text

    response = client.get(
        f"/v2/runs/{created.json()['run_id']}",
        params={"organization_id": ORG_A, "project_id": PROJECT_A},
        headers={"Authorization": TOKEN},
    )
    assert response.status_code == 403


@pytest.mark.parametrize(
    "path,value",
    [
        (("execution_complete",), True),
        (("source", "branch"), "main"),
        (("profile", "agent"), "default"),
    ],
)
def test_v2_rejects_undeclared_run_payload_fields(client, path, value):
    payload = _body()
    target = payload
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    response = client.post(
        "/v2/runs",
        json=payload,
        headers={"Authorization": TOKEN, "Idempotency-Key": "phase1-strict-input"},
    )
    assert response.status_code == 422
