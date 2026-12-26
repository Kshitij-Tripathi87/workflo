"""Live PostgreSQL and independently keyed enrolled runner clients."""

import asyncio
from uuid import UUID, uuid4

import pytest
from app.api.dispatch import bind
from app.db import database
from sqlalchemy import text
from test_runner_control import postgres_api, pytestmark, workspace  # noqa: F401
from workflo_schema.contracts.agent_graph import Completion, evaluate
from workflo_schema.contracts.canonical import model_digest
from workflo_worker_host.agent_graph import run_one, verify

WIRE = {"schema_version": "2"}


async def setup(w):
    first, _ = await w.runner()
    second, _ = await w.runner()
    run = (await w.submit()).json()["run_id"]
    graph = dict(
        WIRE,
        nodes=[
            {
                "name": "join",
                "kind": "review",
                "needs": ["source", "policy"],
                "runner_id": second.runner_id,
            },
            {"name": "source", "kind": "source-binding", "runner_id": first.runner_id},
            {"name": "policy", "kind": "policy-binding", "runner_id": second.runner_id},
        ],
    )

    async def schedule(body=graph, headers=w.dev):
        return await w.api.post(
            f"/v2/runs/{run}/agent-graphs",
            params=w.query,
            json=body,
            headers={**headers, "Idempotency-Key": "schedule-test"},
        )

    return first, second, run, graph, schedule


async def test_fanout_join_and_replay(workspace):  # noqa: F811
    w = workspace
    a, b, run, graph, schedule = await setup(w)
    assert (await schedule(headers=w.owner)).status_code == 403
    cyclic = dict(graph, nodes=[dict(graph["nodes"][0], needs=["join"])])
    assert (await schedule(cyclic)).status_code == 422
    r1, r2 = await asyncio.gather(schedule(), schedule())
    assert r1.status_code == 200, r1.text
    assert r1.json() == r2.json()
    assert (await schedule(dict(graph, nodes=graph["nodes"][1:]))).status_code == 409
    gid = UUID(r1.json()["id"])
    path = f"/v2/agent-graphs/{gid}"
    first, other = await asyncio.gather(run_one(a, gid), run_one(b, gid))
    assert {first.result.task, other.result.task} == {"source", "policy"}
    assert await run_one(a, gid) is None
    reply = await b.request(path + "/claim", WIRE, "join-key")
    ticket = verify(b, gid, reply.json())
    assert list(ticket.inputs) == [first.result, other.result]
    assert (await b.request(path + "/claim", WIRE, "join-key")).json() == reply.json()
    assert await run_one(b, gid) is None
    with pytest.raises(ValueError):
        verify(a, gid, reply.json())
    forged = reply.json()
    forged["ticket"]["inputs"][0]["consistent"] = False
    with pytest.raises(ValueError):
        verify(b, gid, forged)
    result = Completion(
        **WIRE, ticket_digest=model_digest(ticket), result=evaluate(ticket)
    )
    body = result.model_dump(mode="json")
    assert (await a.request(path + "/complete", body)).status_code == 403
    altered = dict(body, result=dict(body["result"], consistent=False))
    assert (await b.request(path + "/complete", altered)).status_code == 409
    req = b.signed(path + "/complete", body)
    assert (await w.api.send(req)).status_code == 200
    assert (await w.api.send(req)).status_code == 401
    assert (await b.request(path + "/complete", body)).status_code == 200
    read = (await w.api.get(path, params=w.query, headers=w.dev)).json()
    assert read["state"] == "completed"
    assert all(t["generation"] == 1 for t in read["tasks"])
    assert (await w.api.get(f"/v2/runs/{run}", params=w.query, headers=w.dev)).json()[
        "state"
    ] == "ready"


async def test_expiry_fencing_and_withdrawal(workspace):  # noqa: F811
    w = workspace
    runner, _, run, _, schedule = await setup(w)
    gid = UUID((await schedule()).json()["id"])
    path = f"/v2/agent-graphs/{gid}"

    async def claim():
        return await runner.request(path + "/claim", WIRE)

    replies = await asyncio.gather(claim(), claim(), claim())
    assert sorted(r.status_code for r in replies) == [200, 204, 204]
    original = verify(
        runner, gid, next(r.json() for r in replies if r.status_code == 200)
    )
    async with database.async_session_factory() as db:
        await bind(db, w.pid)
        await db.execute(
            text("""UPDATE agent_graphs SET document=jsonb_set(document,
           '{tasks,source,history,0,expires}', '1') WHERE id=:id"""),
            {"id": gid},
        )
        await db.commit()
    current = verify(runner, gid, (await claim()).json())
    assert current.generation == 2 and current.lease_id != original.lease_id

    async def finish(ticket):
        body = Completion(
            **WIRE, ticket_digest=model_digest(ticket), result=evaluate(ticket)
        )
        return await runner.request(path + "/complete", body.model_dump(mode="json"))

    assert (await finish(original)).status_code == 409
    (
        await w.api.post(f"/v2/runs/{run}/cancel", params=w.query, headers=w.dev)
    ).raise_for_status()
    assert (await finish(current)).status_code == 409
    assert (await w.api.get(path, params=w.query, headers=w.dev)).json()[
        "state"
    ] == "cancelled"


async def test_separate_processes_over_tls(workspace, tmp_path):  # noqa: F811
    """Real CLI and worker transports with disposable enrolled test credentials."""
    import json
    import os
    import socket
    import subprocess
    import sys
    from pathlib import Path

    import uvicorn
    from app.main import create_app

    w = workspace
    a, b, run, graph, _ = await setup(w)
    cert, key = tmp_path / "test.pem", tmp_path / "private.pem"
    await asyncio.to_thread(
        subprocess.run,
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-keyout",
            key,
            "-out",
            cert,
            "-days",
            "1",
            "-subj",
            "/CN=127.0.0.1",
            "-addext",
            "subjectAltName=IP:127.0.0.1",
        ],
        check=True,
        capture_output=True,
    )
    spec = tmp_path / "dag.json"
    spec.write_text(json.dumps(graph))
    root = Path(__file__).resolve().parents[3]
    paths = [
        root / p
        for p in ("apps/workflo-cli/src", "worker/src", "packages/workflo-schema/src")
    ]

    async def process(env, *args):
        child = await asyncio.create_subprocess_exec(
            sys.executable,
            *args,
            env={"PYTHONPATH": os.pathsep.join(map(str, paths)), **env},
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(child.communicate(), 30)
        finally:
            if child.returncode is None:
                child.kill()
                await child.wait()
        assert child.returncode == 0, stderr.decode()[-500:]
        return json.loads(stdout)

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        origin = f"https://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(
            uvicorn.Config(
                create_app(),
                lifespan="off",
                access_log=False,
                log_level="error",
                ws="none",
                ssl_keyfile=str(key),
                ssl_certfile=str(cert),
            )
        )
        serving = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            for _ in range(250):
                if server.started:
                    break
                await asyncio.sleep(0.02)
            assert server.started

            async def cli(*args):
                return await process(
                    {"WORKFLO_SHARED_TOKEN": w.dev["Authorization"].split()[1]},
                    "-c",
                    "from workflo_cli.shared import shared; shared()",
                    "--origin",
                    origin,
                    "--ca",
                    str(cert),
                    "--org",
                    w.org,
                    "--project",
                    w.pid,
                    *args,
                )

            args = ("schedule", run, "--graph", str(spec), "--key", str(uuid4()))
            scheduled = await cli(*args)
            gid = scheduled["id"]
            assert (await cli(*args))["id"] == gid

            async def worker(client):
                path = tmp_path / client.runner_id
                path.write_text(client.key.private_bytes_raw().hex())
                path.chmod(0o600)
                pins = {
                    k: v.public_bytes_raw().hex()
                    for k, v in client.assignment_public_keys.items()
                }
                return await process(
                    {
                        "WORKFLO_CONTROL_ORIGIN": origin,
                        "WORKFLO_CONTROL_CA_FILE": str(cert),
                        "WORKFLO_ORG_ID": w.org,
                        "WORKFLO_PROJECT_ID": w.pid,
                        "WORKFLO_POLICY_DIGEST": w.spec["policy_digest"],
                        "WORKFLO_RUNNER_ID": client.runner_id,
                        "WORKFLO_RUNNER_KEY_FILE": str(path),
                        "WORKFLO_ASSIGNMENT_PUBLIC_KEYS_JSON": json.dumps(pins),
                    },
                    "-m",
                    "workflo_worker_host.agent_graph",
                    gid,
                )

            replies = await asyncio.gather(worker(a), worker(b))
            assert {x["result"]["task"] for x in replies} == {"source", "policy"}
            assert (await worker(b))["result"]["task"] == "join"
            result = await cli("graph", gid)
            assert result["state"] == "completed"
            assert all(t["result"]["consistent"] for t in result["tasks"])
        finally:
            server.should_exit = True
            await serving


async def test_global_advisory_slots_retry_ceiling_and_foreign_scope(workspace):  # noqa: F811
    from test_runner_control import Workspace

    w = workspace
    a, _, _, graph, schedule = await setup(w)
    first = (await schedule()).json()["id"]
    other = (await w.submit(key="next-run")).json()["run_id"]
    second = (
        await w.api.post(
            f"/v2/runs/{other}/agent-graphs",
            params=w.query,
            json=graph,
            headers={**w.dev, "Idempotency-Key": "other-schedule"},
        )
    ).json()["id"]
    foreign = await Workspace().prepare(w.api)
    assert (
        await w.api.get(
            f"/v2/agent-graphs/{first}", params=foreign.query, headers=foreign.dev
        )
    ).status_code == 404
    stranger, _ = await foreign.runner()
    assert (
        await stranger.request(f"/v2/agent-graphs/{first}/claim", WIRE)
    ).status_code == 404

    async def claim(gid):
        return await a.request(f"/v2/agent-graphs/{gid}/claim", WIRE)

    replies = await asyncio.gather(claim(first), claim(second))
    assert sorted(r.status_code for r in replies) == [200, 204]
    leased, waiting = (
        (first, second) if replies[0].status_code == 200 else (second, first)
    )
    for n in (1, 2, 3):
        async with database.async_session_factory() as db:
            await bind(db, w.pid)
            await db.execute(
                text("""UPDATE agent_graphs SET document=jsonb_set(document,
                '{tasks,source,history,-1,expires}', '1') WHERE id=:id"""),
                {"id": UUID(leased)},
            )
            await db.commit()
        reply = await claim(leased)
        if n < 3:
            assert reply.json()["ticket"]["generation"] == n + 1
        else:
            assert reply.status_code == 204
    failed = (
        await w.api.get(f"/v2/agent-graphs/{leased}", params=w.query, headers=w.dev)
    ).json()
    assert failed["state"] == "failed"
    assert (await claim(waiting)).status_code == 200


async def test_discover_manifest_and_failover(workspace, tmp_path):  # noqa: F811
    from hashlib import sha256

    from workflo_worker_host.agent_graph import discover_one

    w = workspace
    a, b, run, graph, schedule = await setup(w)
    data = b'{"package":"example"}'
    digest = sha256(data).hexdigest()
    (tmp_path / digest).write_bytes(data)
    graph.update(
        standby=b.runner_id,
        nodes=[
            {
                "name": "validate",
                "kind": "json-manifest",
                "input_digest": "sha256:" + digest,
                "runner_id": a.runner_id,
            }
        ],
    )
    gid = (await schedule()).json()["id"]
    pins = {"org": w.org, "policy": w.spec["policy_digest"], "root": tmp_path}
    assert await discover_one(a, **dict(pins, root=None)) is None
    assert await discover_one(b, **pins) is None
    assert await discover_one(a, **dict(pins, org=str(uuid4()))) is None
    assert await discover_one(a, **dict(pins, policy="sha256:" + "0" * 64)) is None
    path = f"/v2/agent-graphs/{gid}"
    old = verify(
        a,
        UUID(gid),
        (await a.request(path + "/claim", dict(WIRE, manifests=True))).json(),
    )
    assert await discover_one(b, **pins) is None
    async with database.async_session_factory() as db:
        await bind(db, w.pid)
        await db.execute(
            text("""UPDATE agent_graphs SET document=jsonb_set(document,
            '{tasks,validate,history,-1,expires}', '1') WHERE id=:id"""),
            {"id": UUID(gid)},
        )
        await db.commit()
    result = await discover_one(b, **pins)
    assert result.result.consistent and str(result.result.runner_id) == b.runner_id
    stale = Completion(
        **WIRE, ticket_digest=model_digest(old), result=evaluate(old, manifest_ok=True)
    )
    assert (
        await a.request(path + "/complete", stale.model_dump(mode="json"))
    ).status_code == 403
    url = f"/v2/runs/{run}/agent-graphs"
    listed = (await w.api.get(url, params=w.query, headers=w.owner)).json()["items"]
    assert listed[0]["state"] == "completed"
    assert [h["runner_id"] for h in listed[0]["tasks"][0]["history"]] == [
        a.runner_id,
        b.runner_id,
    ]
    assert await discover_one(b, **pins) is None


async def test_offline_primary_and_negative_review(workspace, tmp_path):  # noqa: F811
    from hashlib import sha256

    from workflo_worker_host.agent_graph import discover_one

    w = workspace
    a, b, _, graph, schedule = await setup(w)
    stranger, _ = await w.runner()
    data = b'{"bad": NaN}'
    digest = sha256(data).hexdigest()
    (tmp_path / digest).write_bytes(data)
    graph.update(
        standby=b.runner_id,
        nodes=[
            {
                "name": "validate",
                "kind": "json-manifest",
                "input_digest": "sha256:" + digest,
                "runner_id": a.runner_id,
            },
            {
                "name": "join",
                "kind": "review",
                "needs": ["validate"],
                "runner_id": a.runner_id,
            },
        ],
    )
    assert (await schedule(dict(graph, standby=str(uuid4())))).status_code == 403
    gid = (await schedule()).json()["id"]
    pins = {"org": w.org, "policy": w.spec["policy_digest"], "root": tmp_path}
    assert await discover_one(b, **pins) is None
    async with database.async_session_factory() as db:
        await bind(db, w.pid)
        await db.execute(
            text(
                "UPDATE agent_graphs SET created_at=now()-interval '61 seconds' WHERE id=:id"
            ),
            {"id": UUID(gid)},
        )
        await db.commit()
    assert await discover_one(stranger, **pins) is None
    assert await run_one(stranger, UUID(gid), root=tmp_path) is None
    for name in ("validate", "join"):
        result = await discover_one(b, **pins)
        assert result.result.task == name and not result.result.consistent
    assert await discover_one(a, **pins) is None
