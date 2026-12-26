"""Real Postgres and ASGI. Synthetic identities and simulated runner and host."""

import asyncio
import json
import os
import socket
import time
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
import uvicorn
from app.api.dispatch import bind
from app.core.config import settings
from app.db import database
from app.main import create_app
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from test_postgres_oauth_token_lifecycle import account, pytestmark, url  # noqa: F401
from test_postgres_oauth_token_lifecycle import api as postgres_api  # noqa: F401
from workflo_schema.contracts.canonical import digest_of
from workflo_schema.contracts.dispatch import (
    ASSIGNMENT_KEY_ID_HEADER,
    ASSIGNMENT_SIGNATURE_HEADER,
    Assignment,
    assignment_signature_message,
)
from workflo_worker_host.control import ControlClient

WIRE = {"schema_version": "2"}
IMAGE = "sha256:" + "a" * 64
PROFILE = "python-pytest@1.0.0"
ASSIGNMENT_KEY_ID = "workflo-test-assignment-v1"
ASSIGNMENT_PRIVATE_KEY = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
ASSIGNMENT_PUBLIC_KEY = ASSIGNMENT_PRIVATE_KEY.public_key()


def trace(label, details):
    if os.getenv("WORKFLO_TRACE"):
        with Path(os.environ["WORKFLO_TRACE"]).open("a") as output:
            print(json.dumps([label, details]), file=output)


def public(key):
    return key.public_key().public_bytes_raw().hex()


class Workspace:
    async def prepare(self, api):
        self.api = api
        api.base_url = httpx.URL("https://control.test")
        user, self.owner, _ = await account(api)
        dev, self.dev, _ = await account(api)
        self.org = user["org_id"]
        self.pid = user["project_id"]
        self.query = {"org": self.org, "project": self.pid}
        await self.grant(dev, self.dev)
        self.pool = str(uuid4())
        policy = dict(
            WIRE,
            repository="example/finance",
            profile=PROFILE,
            image=IMAGE,
            pool=self.pool,
            queue_limit=50,
            timeout_seconds=300,
        )
        res = await api.put(
            "/v2/projects/" + self.pid + "/policy",
            headers=self.owner,
            params={"org": self.org},
            json=policy,
        )
        res.raise_for_status()
        self.spec = dict(
            WIRE,
            project_id=self.pid,
            repository=policy["repository"],
            profile=PROFILE,
            pool=self.pool,
            commit="a" * 40,
            policy_digest=res.json()["digest"],
        )
        return self

    async def grant(self, dev, headers):
        api = self.api
        root = "/v1/workspaces/" + self.org
        invite = await api.post(
            root + "/invitations",
            headers=self.owner,
            json={"role": "developer", "user_id": dev["user_id"]},
        )
        invite.raise_for_status()
        (
            await api.post(
                "/v1/workspaces/invitations/" + invite.json()["id"] + "/accept",
                headers=headers,
            )
        ).raise_for_status()
        (
            await api.put(
                root + "/projects/" + self.pid + "/members/" + dev["user_id"],
                headers=self.owner,
            )
        ).raise_for_status()

    async def submit(self, key="first", spec=None, headers=None):
        return await self.api.post(
            "/v2/runs",
            params={"org": self.org},
            headers={**(headers or self.dev), "Idempotency-Key": key},
            json=spec or self.spec,
        )

    async def runner(self, capacity=1):
        host, runner = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
        res = await self.api.post(
            "/v2/runners/registrations",
            params=self.query,
            headers={**self.owner, "Idempotency-Key": uuid4().hex},
            json=dict(WIRE, pool=self.pool, host_key=public(host), capacity=capacity),
        )
        res.raise_for_status()
        rid = res.json()["runner_id"]
        enrollment = dict(
            WIRE,
            token=res.json()["token"],
            public_key=public(runner),
            image=IMAGE,
            profile=PROFILE,
        )

        async def enroll():
            return await self.api.post(
                "/v2/runners/enroll", params={"project": self.pid}, json=enrollment
            )

        (await enroll()).raise_for_status()
        assert (await enroll()).status_code == 401
        assignment_keys = {ASSIGNMENT_KEY_ID: ASSIGNMENT_PUBLIC_KEY}
        return (
            ControlClient(
                self.api, rid, self.pid, runner,
                assignment_public_keys=assignment_keys,
            ),
            ControlClient(
                self.api, rid, self.pid, host,
                assignment_public_keys=assignment_keys,
            ),
        )


@pytest.fixture
async def workspace(postgres_api, monkeypatch):  # noqa: F811
    monkeypatch.setattr(
        settings, "runner_assignment_signing_key_id", ASSIGNMENT_KEY_ID
    )
    monkeypatch.setattr(
        settings,
        "runner_assignment_signing_private_key_hex",
        bytes(range(32)).hex(),
    )
    return await Workspace().prepare(postgres_api)


async def test_fifty(workspace):
    w = workspace
    developers = [w.dev]
    # Model distinct client addresses for login. Keep the per-IP limiter active.
    app = create_app()
    for i in range(11):
        transport = httpx.ASGITransport(app=app, client=(f"192.0.2.{i + 1}", 12345))
        async with httpx.AsyncClient(
            transport=transport, base_url=w.api.base_url
        ) as client:
            user, headers, _ = await account(client)
        await w.grant(user, headers)
        developers.append(headers)
    assert len({h["Authorization"] for h in developers}) == 12
    barrier = asyncio.Barrier(50)
    # A real loopback HTTP burst, no retries. Lifespan off so the v1 local
    # dispatcher cannot start. Claims are pull requests using separate DB sessions.
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(
            uvicorn.Config(
                create_app(),
                lifespan="off",
                access_log=False,
                log_level="error",
                ws="none",
            )
        )
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            for _ in range(500):
                if server.started:
                    break
                await asyncio.sleep(0.01)
            assert server.started
            async with httpx.AsyncClient(
                base_url=f"http://127.0.0.1:{sock.getsockname()[1]}",
                timeout=60,
                trust_env=False,
            ) as client:

                async def submit(i):
                    await barrier.wait()
                    start = time.perf_counter()
                    response = await client.post(
                        "/v2/runs",
                        params={"org": w.org},
                        headers={
                            **developers[i % len(developers)],
                            "Idempotency-Key": f"burst-{i}",
                            "X-Request-ID": str(uuid4()),
                        },
                        json=w.spec,
                    )
                    return response, round(1000 * (time.perf_counter() - start), 2)

                results = await asyncio.gather(*(submit(i) for i in range(50)))
        finally:
            server.should_exit = True
            await task
    replies = [r for r, _ in results]
    times = sorted(t for _, t in results)
    assert len({r.headers["X-Request-ID"] for r in replies}) == 50
    assert [r.status_code for r in replies] == [201] * 50
    assert all(r.json()["state"] == "ADMITTED" for r in replies)
    ids = {(r.json()["run_id"], r.json()["attempt_id"]) for r in replies}
    assert len(ids) == 50
    # Independent engine after the burst. Compare every binding, not just counts.
    other = create_async_engine(url)
    try:
        async with async_sessionmaker(other)() as db:
            await bind(db, w.pid)
            rows = (
                await db.execute(
                    text("""
                SELECT r.id,a.id,o.id,e.id FROM test_runs r
                JOIN run_attempts a ON a.run_id=r.id
                JOIN dispatch_outbox o ON o.attempt_id=a.id AND o.run_id=r.id
                JOIN run_events e ON e.attempt_id=a.id AND e.run_id=r.id
                WHERE r.project_id=wf_dispatch_project() AND r.status='queued' AND a.state='ADMITTED'
                AND o.state='ready' AND e.kind='admitted'
            """)
                )
            ).all()
            assert len(rows) == 50 and {(r, a) for r, a, _, _ in rows} == ids
            for table in ("test_runs", "run_attempts", "dispatch_outbox", "run_events"):
                assert (
                    await db.scalar(
                        text(
                            f"SELECT count(*) FROM {table} WHERE project_id=wf_dispatch_project()"
                        )
                    )
                    == 50
                )
    finally:
        await other.dispose()
    if os.getenv("WORKFLO_LEDGER"):
        Path(os.environ["WORKFLO_LEDGER"]).write_text(
            json.dumps(
                {
                    "submitted": 50,
                    "developers_round_robin": len(developers),
                    "client_retries": 0,
                    "p50_ms": times[24],
                    "p95_ms": times[47],
                    "duplicates": 0,
                    "orphans": 0,
                    "responses": [
                        [i, r.headers["X-Request-ID"], t, r.status_code, r.json()]
                        for i, (r, t) in enumerate(results)
                    ],
                    "persisted_run_attempt_intent_event": [list(row) for row in rows],
                },
                indent=2,
            )
            + "\n"
        )
    assert (await w.submit("overflow")).status_code == 429
    replay = await w.submit("burst-0", dict(reversed(list(w.spec.items()))))
    assert replay.status_code == 200 and replay.json() == replies[0].json()
    assert (await w.submit("burst-0", dict(w.spec, commit="b" * 40))).status_code == 409
    runners = [(await w.runner(2))[0] for _ in range(3)]
    claims = await asyncio.gather(*(r.claim() for r in runners for _ in range(4)))
    active = [x for x in claims if x]
    assert len(active) == len({x.attempt_id for x in active}) == 6
    trace(
        "concurrent_claims",
        [(str(x.runner_id), str(x.attempt_id), x.generation) for x in active],
    )
    assert all(
        (str(x.run_id), str(x.attempt_id)) in ids and not x.strict_eligible
        for x in active
    )


def path(assignment, operation):
    return f"/v2/attempts/{assignment.attempt_id}/{operation}"


def message(assignment, sequence=1, **extra):
    return dict(
        WIRE,
        lease_id=str(assignment.lease_id),
        generation=assignment.generation,
        sequence=sequence,
        **extra,
    )


async def ack(host, assignment):
    try:
        payload = await host.acknowledge_teardown(assignment)
    except httpx.HTTPStatusError as exc:
        # Negative proof/ownership cases must remain assertable by status code.
        return exc.response
    return httpx.Response(
        200,
        json=payload,
        request=httpx.Request("POST", "https://control.test"),
    )


async def stale(client, job):
    for op, extra in (
        ("heartbeat", {}),
        ("events", {"kind": "progress", "digest": IMAGE}),
        ("artifacts", {"kind": "artifact", "digest": IMAGE}),
        ("complete", {"qa": "inconclusive"}),
        ("fail", {"reason": "network_interrupted"}),
    ):
        result = await client.request(path(job, op), message(job, **extra))
        trace(
            "stale_rejected",
            [
                str(client.runner_id),
                str(job.attempt_id),
                job.generation,
                op,
                result.status_code,
            ],
        )
        assert (
            result.status_code == 409
            and result.json()["detail"]["code"] == "LEASE_STALE"
        )


async def test_recovery_fencing_and_outcomes(workspace):
    w = workspace
    first, host = await w.runner()
    second, other = await w.runner()
    res = await w.submit()
    assert res.status_code == 201
    a = await first.claim("same")
    assert a == await first.claim("same")
    await stale(second, a)
    bad = dict(message(a), generation=2)
    assert (await first.request(path(a, "heartbeat"), bad)).status_code == 409
    ok = await first.request(path(a, "heartbeat"), message(a))
    assert ok.status_code == 200 and not ok.json()["cancel_requested"]
    assert (await first.request(path(a, "heartbeat"), message(a))).status_code == 409
    async with database.async_session_factory() as db:
        await bind(db, w.pid)
        await db.execute(
            text(
                "UPDATE dispatch_outbox SET claimed_until=clock_timestamp() AT TIME ZONE 'UTC' - interval '1 second' WHERE attempt_id=:a"
            ),
            {"a": str(a.attempt_id)},
        )
        await db.commit()
    await stale(first, a)
    assert await second.claim() is None
    assert (await ack(other, a)).status_code == 409
    assert (await ack(first, a)).status_code == 401
    assert (await ack(host, a)).json()["state"] == "ADMITTED"
    b = await second.claim()
    trace(
        "recovery",
        [
            str(a.run_id),
            str(a.attempt_id),
            a.generation,
            str(b.attempt_id),
            b.generation,
        ],
    )
    assert (
        b.attempt_id != a.attempt_id
        and b.generation == 2
        and b.run_id == a.run_id
        and b.lease_id != a.lease_id
    )
    await stale(first, a)
    assert (await ack(host, a)).status_code == 409
    event = message(b, kind="progress", digest=IMAGE)
    assert (
        await second.request(path(b, "events"), dict(event, sequence=2))
    ).status_code == 409
    assert (await second.request(path(b, "events"), event)).status_code == 200
    assert (await second.request(path(b, "events"), event)).json()["duplicate"]
    assert (
        await second.request(
            path(b, "events"), dict(event, digest="sha256:" + "c" * 64)
        )
    ).status_code == 409
    assert (
        await second.request(
            path(b, "artifacts"), message(b, 2, kind="artifact", digest=IMAGE)
        )
    ).status_code == 200
    assert (
        await second.request(path(b, "complete"), message(b, 3, qa="fail"))
    ).status_code == 200
    await stale(second, b)
    result = (await ack(other, b)).json()
    assert (
        result["qa"] == "fail"
        and result["trust"] == "unknown"
        and result["execution"] == "completed"
    )
    assert (await ack(other, b)).status_code == 409
    assert await first.claim() is None


async def test_completion_qa_summary_and_evidence_are_visible_after_teardown(workspace):
    w = workspace
    runner, host = await w.runner()
    admitted = await w.submit()
    admitted.raise_for_status()
    assignment = await runner.claim()
    assignment = await runner.preflight(
        assignment,
        org_id=w.org,
        policy_digest=w.spec["policy_digest"],
    )

    result = await runner.request(
        path(assignment, "complete"),
        message(
            assignment,
            sequence=2,
            qa="pass",
            source_digest="sha256:" + "b" * 64,
            image_digest=IMAGE,
            report_digest="sha256:" + "c" * 64,
            receipt_digest="sha256:" + "d" * 64,
            pytest_exit_code=0,
            pytest_timed_out=False,
            total=3,
            passed=3,
            failed=0,
            skipped=0,
            duration_ms=1250,
            test_results=[
                {
                    "nodeid": "tests/test_policy.py::test_allows_pinned_policy",
                    "status": "passed",
                    "duration_ms": 18,
                },
                {
                    "nodeid": "tests/test_policy.py::test_rejects_policy_drift",
                    "status": "passed",
                    "duration_ms": 42,
                },
                {
                    "nodeid": "tests/test_policy.py::test_result_is_recorded",
                    "status": "passed",
                    "duration_ms": 35,
                },
            ],
            test_results_truncated=False,
        ),
    )
    assert result.status_code == 200
    assert result.json()["teardown_required"] is True
    await host.acknowledge_teardown(assignment)

    detail = (
        await w.api.get(
            f"/v2/runs/{assignment.run_id}",
            headers=w.dev,
            params=w.query,
        )
    ).json()
    assert detail["status"] == "completed"
    assert detail["summary_json"]["qa"] == "pass"
    assert detail["summary_json"]["pytest"] == {
        "exit_code": 0,
        "timed_out": False,
        "total": 3,
        "passed": 3,
        "failed": 0,
        "skipped": 0,
        "duration_ms": 1250,
        "test_results": [
            {
                "nodeid": "tests/test_policy.py::test_allows_pinned_policy",
                "status": "passed",
                "duration_ms": 18,
            },
            {
                "nodeid": "tests/test_policy.py::test_rejects_policy_drift",
                "status": "passed",
                "duration_ms": 42,
            },
            {
                "nodeid": "tests/test_policy.py::test_result_is_recorded",
                "status": "passed",
                "duration_ms": 35,
            },
        ],
        "test_results_truncated": False,
    }
    assert detail["summary_json"]["evidence"] == {
        "source_digest": "sha256:" + "b" * 64,
        "image_digest": IMAGE,
        "report_digest": "sha256:" + "c" * 64,
        "receipt_digest": "sha256:" + "d" * 64,
    }


async def test_cancel_waits_for_host(workspace):
    w = workspace
    r, h = await w.runner()
    await w.submit()
    a = await r.claim()
    base = f"/v2/runs/{a.run_id}"

    async def read():
        return (await w.api.get(base, headers=w.dev, params=w.query)).json()

    detail = await read()
    assert detail["can_cancel"] and not detail["cancel_pending"]
    for field in ("repository", "commit", "policy_digest", "profile"):
        assert detail[field] == w.spec[field]
    assert detail["image"] == IMAGE
    cancel = await w.api.post(base + "/cancel", params=w.query, headers=w.dev)
    assert cancel.json()["state"] == "CANCEL_REQUESTED"
    stopping = await read()
    assert stopping["state"] == "stopping"
    assert stopping["cancel_pending"] and not stopping["can_cancel"]
    assert (await r.request(path(a, "heartbeat"), message(a))).json()[
        "cancel_requested"
    ]
    assert (
        await r.request(path(a, "complete"), message(a, qa="inconclusive"))
    ).status_code == 409
    assert (await ack(h, a)).json()["cancelled"]
    final = await read()
    assert final["status"] == "cancelled"
    assert not final["cancel_pending"] and not final["can_cancel"]
    assert await r.claim() is None


async def test_replay_drain_rotation_revocation(workspace):
    w = workspace
    r, h = await w.runner()
    me = "/v2/runners/me"
    signed = r.signed(me, None)
    assert (await w.api.send(signed)).status_code == 200
    assert (await w.api.send(signed)).status_code == 401
    assert (await w.api.get(me, headers=w.dev)).status_code == 401
    assert (
        await w.api.post(
            "/v2/runner/claims",
            json=WIRE,
            headers={"Authorization": r.signed(me, None).headers["Authorization"]},
        )
    ).status_code == 401
    base = "/v2/runners/" + r.runner_id
    new = Ed25519PrivateKey.generate()
    assert (
        await w.api.post(
            base + "/rotate",
            params=w.query,
            headers=w.owner,
            json=dict(WIRE, public_key=public(new)),
        )
    ).status_code == 200
    assert (await r.request(me, None)).status_code == 401
    r.key = new
    await w.submit()
    a = await r.claim()
    assert (await r.request(me + "/drain", WIRE)).status_code == 200
    assert (await r.request("/v2/runner/claims", WIRE)).status_code == 403
    assert (
        await w.api.post(base + "/revoke", params=w.query, headers=w.owner)
    ).status_code == 200
    assert (await r.request(path(a, "heartbeat"), message(a))).status_code == 401
    assert (await ack(h, a)).json()["state"] == "ADMITTED"


async def test_bounded_retries(workspace):
    w = workspace
    r, h = await w.runner()
    await w.submit()
    seen = set()
    for i in range(1, 4):
        job = await r.claim()
        assert job.generation == i and job.attempt_id not in seen
        seen.add(job.attempt_id)
        assert (
            await r.request(
                path(job, "fail"), message(job, reason="network_interrupted")
            )
        ).status_code == 200
        assert await r.claim() is None
        result = await ack(h, job)
        assert result.status_code == 200
    assert result.json()["execution"] == "infrastructure_failed"
    assert await r.claim() is None
    await w.submit("nonretry")
    job = await r.claim()
    assert (
        await r.request(path(job, "fail"), message(job, reason="policy_denied"))
    ).status_code == 200
    assert (await ack(h, job)).json()["execution"] == "infrastructure_failed"
    assert await r.claim() is None


async def test_atomicity_and_scope(workspace, monkeypatch):
    from app.api import dispatch

    w = workspace
    _, outsider, _ = await account(w.api)
    assert (await w.submit(headers=outsider)).status_code == 404
    assert (await w.submit(headers=w.owner)).status_code == 403
    assert (await w.submit(spec=dict(w.spec, commit="main"))).status_code == 422
    assert (await w.submit(spec=dict(w.spec, commit="0" * 40))).status_code == 403
    assert (
        await w.submit(spec=dict(w.spec, repository="wrong/repo"))
    ).status_code == 403

    async def break_event(*a, **kw):
        raise RuntimeError("injected after intent flush")

    with monkeypatch.context() as patch:
        patch.setattr(dispatch, "event", break_event)
        with pytest.raises(RuntimeError, match="injected"):
            await w.submit()
    async with database.async_session_factory() as db:
        await bind(db, w.pid)
        for table in ("test_runs", "run_attempts", "dispatch_outbox", "run_events"):
            assert (
                await db.scalar(
                    text(
                        f"SELECT count(*) FROM {table} WHERE project_id=wf_dispatch_project()"
                    )
                )
                == 0
            )
    responses = await asyncio.gather(*(w.submit() for _ in range(5)))
    assert sorted(x.status_code for x in responses) == [200, 200, 200, 200, 201]
    assert len({x.json()["run_id"] for x in responses}) == 1
    run = responses[0].json()["run_id"]
    assert (
        await w.api.get("/v2/runs/" + run, headers=outsider, params=w.query)
    ).status_code == 404
    async with database.async_session_factory() as db:
        await database.set_tenant_context(db, w.pid)
        assert not await db.scalar(
            text("SELECT count(*) FROM test_runs WHERE id=:r"), {"r": run}
        )
        assert not await db.scalar(
            text("SELECT count(*) FROM dispatch_outbox WHERE run_id=:r"), {"r": run}
        )


async def test_locked_head_is_recoverable(workspace):
    w = workspace
    first, second = (await w.runner())[0], (await w.runner())[0]
    submitted = {(await w.submit(k)).json()["attempt_id"] for k in ("one", "two")}
    async with database.async_session_factory() as db:
        await bind(db, w.pid)
        locked = await db.scalar(
            text(
                "SELECT attempt_id FROM dispatch_outbox WHERE project_id=wf_dispatch_project() "
                "AND state='ready' ORDER BY created_at,id LIMIT 1 FOR UPDATE"
            )
        )
        assert locked in submitted
        other = await asyncio.wait_for(first.claim(), timeout=5)
        assert str(other.attempt_id) in submitted - {locked}
        assert await asyncio.wait_for(second.claim(), timeout=5) is None
        await db.rollback()
    recovered = await second.claim()
    assert str(recovered.attempt_id) == locked
    trace(
        "skip_locked",
        {
            "held": locked,
            "claimed": str(other.attempt_id),
            "after_rollback": str(recovered.attempt_id),
        },
    )


async def test_workspace_reads_and_revocation(workspace):
    w = workspace
    root = "/v1/workspaces/" + w.org
    grants = root + "/projects/" + w.pid + "/members"
    invitations = root + "/invitations"
    policy = "/v2/projects/" + w.pid + "/policy"

    async def get(path, who=w.owner, **params):
        return await w.api.get(path, headers=who, params={**w.query, **params})

    assert (await get(policy, w.dev)).json()["digest"] == w.spec["policy_digest"]
    for key in ("first", "second"):
        assert (await w.submit(key)).status_code == 201
    page = (await get("/v2/runs", limit=1)).json()
    last = (await get("/v2/runs", limit=1, offset=1)).json()
    assert page["has_more"] and not last["has_more"]
    assert page["items"][0]["id"] != last["items"][0]["id"]
    assert page["items"][0]["commit"] == w.spec["commit"]
    assert (await get("/v2/runs", limit=51)).status_code == 422
    user, other, _ = await account(w.api)
    assert (await get("/v2/runs", other)).status_code == 404
    assert (await get(grants.replace(w.pid, user["project_id"]))).status_code == 404
    assert (await get("/v2/runs", project=user["project_id"])).status_code == 404
    assert (await get(invitations, other)).status_code == 404
    member = user["user_id"]
    for role in ("lead", "reviewer", "developer", "admin"):
        invite = await w.api.post(
            invitations, headers=w.owner, json={"user_id": member, "role": role}
        )
        assert (await get(invitations)).json() == [invite.json()]
        path = "/v1/workspaces/invitations/" + invite.json()["id"] + "/accept"
        assert (await w.api.post(path, headers=other)).status_code == 200
        assert (await get(invitations)).json() == []
        admin = role == "admin"
        for path in (invitations, grants):
            assert (await get(path, other)).status_code == (200 if admin else 403)
        for path in ("/v2/runs", policy):
            assert (await get(path, other)).status_code == (200 if admin else 404)
        grant = grants + "/" + member
        assert (await w.api.put(grant, headers=w.owner)).status_code == 204
        assert member in {x["user_id"] for x in (await get(grants)).json()}
        assert len((await get("/v2/runs", other)).json()["items"]) == (
            3 if admin else 2
        )
        detail_path = "/v2/runs/" + page["items"][0]["id"]
        assert (await get(detail_path, other)).json()["can_cancel"] is admin
        if not admin:
            denied = await w.api.post(detail_path + "/cancel", params=w.query, headers=other)
            assert denied.status_code == 403
        pin = (await get(policy, other)).json()["policy"]
        response = await w.api.put(policy, params=w.query, headers=other, json=pin)
        assert response.status_code == (200 if admin else 403)
        assert (await w.submit(role, headers=other)).status_code == (
            201 if role == "developer" else 403
        )
        assert (await w.api.delete(grant, headers=w.owner)).status_code == 204
        assert (await get(policy, other)).status_code == (200 if admin else 404)
        assert (
            await w.api.delete(root + "/members/" + member, headers=w.owner)
        ).status_code == 204
        assert (await get("/v2/runs", other)).status_code == 404


async def test_inactive_invitations_are_hidden(workspace):
    from app.api.v1.workspaces import context

    w = workspace
    path = "/v1/workspaces/" + w.org + "/invitations"
    owner = (await w.api.get("/v1/workspaces", headers=w.owner)).json()[0]["user_id"]
    user, other, _ = await account(w.api)
    body = {"role": "developer", "user_id": user["user_id"]}
    assert (
        await w.api.post(path, headers=w.owner, json={**body, "user_id": "not-a-uuid"})
    ).status_code == 422
    expired = uuid4()
    async with database.async_session_factory() as db:
        await context(db, owner, w.org)
        await db.execute(
            text("""
          INSERT INTO workspace_invitations(id,org_id,user_id,role,issuer,expires_at)
          VALUES(:id,wf_org(),:target,'developer',wf_actor(),now()-interval '1 second')
        """),
            {"id": expired, "target": user["user_id"]},
        )
        await db.commit()
    assert (await w.api.get(path, headers=w.owner)).json() == []
    assert (await w.api.get("/v1/workspaces/invitations", headers=other)).json() == []
    assert (
        await w.api.post(f"/v1/workspaces/invitations/{expired}/accept", headers=other)
    ).status_code == 404
    new = await w.api.post(path, headers=w.owner, json=body)
    assert new.status_code == 201
    i = new.json()["id"]
    assert (await w.api.delete(path + "/" + i, headers=w.owner)).status_code == 204
    assert (await w.api.get(path, headers=w.owner)).json() == []
    assert (
        await w.api.post(f"/v1/workspaces/invitations/{i}/accept", headers=other)
    ).status_code == 404


async def test_claim_rejects_invalid_assignment_before_handler(workspace, monkeypatch):
    """Mutate a real admission response at the simulated transport boundary."""
    runner, _ = await workspace.runner()
    assert (await workspace.submit()).status_code == 201
    valid = (await runner.claim()).model_dump(mode="json")

    async def reply(*args, **kwargs):
        assignment = Assignment.model_validate(payload)
        signature = ASSIGNMENT_PRIVATE_KEY.sign(
            assignment_signature_message(ASSIGNMENT_KEY_ID, assignment)
        ).hex()
        return httpx.Response(
            200,
            json=payload,
            headers={
                ASSIGNMENT_KEY_ID_HEADER: ASSIGNMENT_KEY_ID,
                ASSIGNMENT_SIGNATURE_HEADER: signature,
            },
            request=httpx.Request("POST", "https://control.test"),
        )

    monkeypatch.setattr(runner, "request", reply)
    for section, field, value in [
        (None, "expires_at", "2020-01-01T00:00:00+00:00"),
        (None, "expires_at", "2099-01-01T00:00:00"),
        (None, "expires_at", "invalid"),
        (None, "generation", 0),
        (None, "generation", 4),
        ("request", "project_id", str(uuid4())),
        ("request", "pool", str(uuid4())),
        ("request", "repository", "example/another"),
        ("request", "commit", "0" * 40),
        ("request", "policy_digest", "sha256:" + "0" * 64),
        ("policy", "image", "sha256:" + "b" * 64),
        ("policy", "timeout_seconds", 1),
    ]:
        payload = json.loads(json.dumps(valid))
        target = payload if section is None else payload[section]
        target[field] = value
        with pytest.raises(ValueError):
            await runner.claim()


async def test_claim_fails_closed_when_assignment_signer_missing(workspace, monkeypatch):
    runner, _ = await workspace.runner()
    await workspace.submit()
    monkeypatch.setattr(settings, "runner_assignment_signing_private_key_hex", "")

    response = await runner.request(
        "/v2/runner/claims", WIRE, key="missing-assignment-signer"
    )
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "ASSIGNMENT_SIGNING_UNAVAILABLE"

    # The failed response must not strand an unsigned lease in the outbox.
    monkeypatch.setattr(
        settings,
        "runner_assignment_signing_private_key_hex",
        bytes(range(32)).hex(),
    )
    assignment = await runner.claim(key="missing-assignment-signer")
    assert assignment is not None


async def test_assignment_signature_rejects_body_tampering(workspace, monkeypatch):
    runner, _ = await workspace.runner()
    await workspace.submit()
    original = await runner.claim()
    payload = original.model_dump(mode="json")
    signature = ASSIGNMENT_PRIVATE_KEY.sign(
        assignment_signature_message(ASSIGNMENT_KEY_ID, original)
    ).hex()
    payload["policy"]["image"] = "sha256:" + "b" * 64

    async def tampered_reply(*args, **kwargs):
        return httpx.Response(
            200,
            json=payload,
            headers={
                ASSIGNMENT_KEY_ID_HEADER: ASSIGNMENT_KEY_ID,
                ASSIGNMENT_SIGNATURE_HEADER: signature,
            },
            request=httpx.Request("POST", "https://control.test"),
        )

    monkeypatch.setattr(runner, "request", tampered_reply)
    with pytest.raises(ValueError, match="signature verification failed"):
        await runner.claim()


async def test_assignment_signature_required_and_key_id_pinned(workspace, monkeypatch):
    runner, _ = await workspace.runner()
    await workspace.submit()
    original = await runner.claim()
    payload = original.model_dump(mode="json")

    async def unsigned_reply(*args, **kwargs):
        return httpx.Response(
            200,
            json=payload,
            request=httpx.Request("POST", "https://control.test"),
        )

    monkeypatch.setattr(runner, "request", unsigned_reply)
    with pytest.raises(ValueError, match="Missing or unknown"):
        await runner.claim()


async def test_assignment_signature_rejects_unpinned_key_id(workspace, monkeypatch):
    runner, _ = await workspace.runner()
    await workspace.submit()
    original = await runner.claim()
    payload = original.model_dump(mode="json")
    signature = ASSIGNMENT_PRIVATE_KEY.sign(
        assignment_signature_message(ASSIGNMENT_KEY_ID, original)
    ).hex()

    async def wrong_key_id_reply(*args, **kwargs):
        return httpx.Response(
            200,
            json=payload,
            headers={
                ASSIGNMENT_KEY_ID_HEADER: "untrusted-assignment-key",
                ASSIGNMENT_SIGNATURE_HEADER: signature,
            },
            request=httpx.Request("POST", "https://control.test"),
        )

    monkeypatch.setattr(runner, "request", wrong_key_id_reply)
    with pytest.raises(ValueError, match="Missing or unknown"):
        await runner.claim()


async def test_claim_replay_returns_a_validly_signed_same_assignment(workspace):
    runner, _ = await workspace.runner()
    await workspace.submit()
    first = await runner.claim(key="replayed-claim")
    replay = await runner.claim(key="replayed-claim")
    assert first.model_dump(mode="json") == replay.model_dump(mode="json")


async def test_runner_handoff_checks_local_pins_and_live_sequence(workspace):
    w = workspace
    runner, _ = await w.runner()
    (await w.submit()).raise_for_status()
    a = await runner.claim()
    pins = {"org_id": w.org, "policy_digest": w.spec["policy_digest"]}
    with pytest.raises(ValueError, match="local"):
        await runner.preflight(a, **{**pins, "org_id": str(uuid4())})
    for change in ({"pool": str(uuid4())}, {"image": "sha256:" + "c" * 64}):
        other = digest_of({**a.policy.model_dump(mode="json"), **change})
        with pytest.raises(ValueError, match="local"):
            await runner.preflight(a, **{**pins, "policy_digest": other})
    checked = await runner.preflight(a, **pins)
    assert checked.lease_id == a.lease_id
    with pytest.raises(httpx.HTTPStatusError) as stale:
        await runner.preflight(a, **pins)
    assert stale.value.response.status_code == 409


async def test_runner_serve_delivers_cancelled_claim_for_host_cleanup(workspace, monkeypatch):
    w = workspace
    runner, host = await w.runner()
    (await w.submit()).raise_for_status()
    a = await runner.claim()
    stop = asyncio.Event()

    response = await w.api.post(
        f"/v2/runs/{a.run_id}/cancel", params=w.query, headers=w.dev
    )
    response.raise_for_status()
    claims = iter([a])

    async def cancelled_claim():
        claim = next(claims, None)
        if claim is None:
            stop.set()
        return claim

    handled = []

    async def cleanup_only(assignment, lease):
        assert assignment.lease_id == a.lease_id
        assert lease.cancelled
        assert lease.sequence == 1
        handled.append(assignment.attempt_id)
        assert (await host.acknowledge_teardown(assignment))["cancelled"]

    monkeypatch.setattr(runner, "claim", cancelled_claim)
    await runner.serve(
        cleanup_only, stop, org_id=w.org, policy_digest=w.spec["policy_digest"]
    )
    assert handled == [a.attempt_id]
    detail = (
        await w.api.get(f"/v2/runs/{a.run_id}", params=w.query, headers=w.dev)
    ).json()
    assert detail["status"] == "cancelled"
    assert not detail["cancel_pending"]


async def test_runner_serve_starts_handler_after_first_heartbeat(workspace):
    w = workspace
    runner, _ = await w.runner()
    admitted = (await w.submit()).json()
    stop = asyncio.Event()

    async def handle(a, lease):
        assert str(a.run_id) == admitted["run_id"]
        assert lease.sequence == 1
        beat = await lease.heartbeat()
        assert beat["cancel_requested"] is False
        assert lease.sequence == 2
        stop.set()

    async with asyncio.timeout(10):
        await runner.serve(
            handle, stop, org_id=w.org, policy_digest=w.spec["policy_digest"]
        )
    assert stop.is_set()


async def test_src_002_008_012_claim_stages_exact_git_revision(workspace, tmp_path, monkeypatch):
    """Real Git and PostgreSQL, simulated runner, no guest execution."""
    import subprocess

    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[3] / "packages/sandbox-runtime/src")
    )
    from sandbox_runtime.pinned_source import stage_assigned_source

    repo = tmp_path / "fixture"
    repo.mkdir()
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")

    def git(*args):
        return subprocess.check_output(
            ["git", "-C", str(repo), *args], text=True
        ).strip()

    git("init", "-q", "--template=", "--object-format=sha1")
    git("config", "user.name", "Test")
    git("config", "user.email", "test@example.invalid")
    original = b"def test_sum():\n    assert 2 + 2 == 4\n"
    source = repo / "test_sum.py"
    source.write_bytes(original)
    git("add", "test_sum.py")
    git("commit", "-qm", "pinned")
    commit = git("rev-parse", "HEAD")
    w = workspace
    runner, _ = await w.runner()
    admission = await w.submit(spec={**w.spec, "commit": commit})
    admission.raise_for_status()
    source.write_bytes(b"changed")
    git("commit", "-qam", "move branch")
    source.write_bytes(b"dirty")
    (repo / "untracked").touch()
    stop = asyncio.Event()

    async def inspect(a, lease):
        assert str(a.run_id) == admission.json()["run_id"]
        assert lease.sequence == 1
        with stage_assigned_source(
            a,
            repository="example/finance",
            root=repo,
            scratch=tmp_path,
            policy_digest=w.spec["policy_digest"],
        ) as (staged, snapshot):
            assert snapshot.commit == commit
            assert [entry.path for entry in snapshot.files] == ["test_sum.py"]
            assert (staged / "test_sum.py").read_bytes() == original
            assert snapshot.digest().startswith("sha256:")
        assert not staged.exists()
        assert source.read_bytes() == b"dirty"
        stop.set()

    async with asyncio.timeout(15):
        await runner.serve(
            inspect, stop, org_id=w.org, policy_digest=w.spec["policy_digest"]
        )
    assert stop.is_set()

async def test_v2_run_admission_rejects_api_key_only(workspace):
    """The v2 user API is OAuth-only; legacy API keys must not downgrade auth."""
    response = await workspace.api.post(
        "/v2/runs",
        params={"org": workspace.org},
        headers={
            "X-API-Key": "wfl_" + "1" * 32,
            "Idempotency-Key": "api-key-only-must-not-authenticate",
        },
        json=workspace.spec,
    )
    assert response.status_code == 401, response.text
    assert response.json()["detail"]["code"] == "UNAUTHENTICATED"

