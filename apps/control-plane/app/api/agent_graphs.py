"""Project-scoped, pull-based advisory tasks. The parent run is read-only."""

import json
from uuid import UUID, uuid4

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from workflo_schema.contracts.agent_graph import (
    Completion,
    Graph,
    Ticket,
    evaluate,
    ticket_message,
)
from workflo_schema.contracts.canonical import digest_of, model_digest
from workflo_schema.contracts.dispatch import Digest, Wire

from app.api.dispatch import DB, RUNNER, USER, ControlRoute, one, require, scope
from app.api.v2_missions import KEY
from app.core.config import settings

router = APIRouter(prefix="/v2", route_class=ControlRoute, tags=["advisory tasks"])


def view(row):
    doc = row["document"]
    return {
        "id": row["id"],
        "run_id": row["run_id"],
        "attempt_id": row["attempt_id"],
        "classification": "DEVELOPMENT_ONLY",
        "state": doc["state"],
        "standby": doc.get("standby"),
        "graph_digest": row["spec_digest"],
        "tasks": [
            {
                **node,
                "state": task["state"],
                "generation": len(task["history"]),
                "result": task.get("result"),
                "history": [
                    {k: v for k, v in item.items() if k != "claim"}
                    for item in task["history"]
                ],
            }
            for node in doc["nodes"]
            for task in [doc["tasks"][node["name"]]]
        ],
    }


async def persist(db, row):
    await db.execute(
        text("UPDATE agent_graphs SET document=CAST(:doc AS jsonb) WHERE id=:id"),
        {"doc": json.dumps(row["document"]), "id": row["id"]},
    )
    await db.commit()


async def load(db, graph_id):
    row = await one(
        db,
        """SELECT *, floor(extract(epoch FROM created_at))::bigint AS born FROM agent_graphs
        WHERE project_id=wf_dispatch_project() AND id=:g FOR UPDATE""",
        g=graph_id,
    )
    require(row, 404, "GRAPH_UNAVAILABLE")
    doc = row["document"]
    parent = await one(
        db,
        """SELECT state, payload FROM dispatch_outbox
        WHERE project_id=wf_dispatch_project() AND attempt_id=:a
        AND event_type='runner.dispatch' FOR SHARE""",
        a=row["attempt_id"],
    )
    now = await db.scalar(
        text("SELECT floor(extract(epoch FROM clock_timestamp()))::bigint")
    )
    if doc["state"] == "active":
        if not parent or parent["state"] not in ("ready", "leased"):
            doc["state"] = "cancelled"
        for task in doc["tasks"].values():
            if task["state"] == "leased" and task["history"][-1]["expires"] <= now:
                task["history"][-1]["status"] = "expired"
                task["state"] = "pending"
                if len(task["history"]) >= 3 and doc["state"] != "cancelled":
                    doc["state"] = "failed"
                    task["state"] = "failed"
        if doc["state"] != "active":
            for task in doc["tasks"].values():
                if task["state"] in ("leased", "pending"):
                    if task["state"] == "leased":
                        task["history"][-1]["status"] = "cancelled"
                    task["state"] = "cancelled"
    return row, parent, now


def eligible(runner, policy):
    return runner["status"] == "active" and all(
        str(runner[k]) == policy[k] for k in ("profile", "image", "pool")
    )


@router.post("/runs/{run_id}/agent-graphs")
async def schedule(
    run_id: UUID,
    org: UUID,
    project: UUID,
    body: Graph,
    key: str = KEY,
    uid: str = USER,
    db: AsyncSession = DB,
):
    await scope(db, uid, org, project, "runs.submit")
    graph_digest = digest_of(body.model_dump(mode="json", exclude_none=True))
    await db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"),
        {"key": f"graph:{project}:{uid}:{key}"},
    )
    prior = await one(
        db,
        """SELECT * FROM agent_graphs WHERE project_id=wf_dispatch_project()
        AND creator=:u AND request_key=:k""",
        u=uid,
        k=key,
    )
    if prior:
        require(
            prior["run_id"] == str(run_id) and prior["spec_digest"] == graph_digest,
            409,
            "IDEMPOTENCY_CONFLICT",
        )
        row, _, _ = await load(db, prior["id"])
        return view(row)
    parent = await one(
        db,
        """SELECT attempt_id,payload FROM dispatch_outbox
        WHERE project_id=wf_dispatch_project() AND run_id=:r
        AND event_type='runner.dispatch' AND state IN ('ready','leased') FOR SHARE""",
        r=str(run_id),
    )
    require(parent, 404, "ATTEMPT_UNAVAILABLE")
    spec = parent["payload"]["spec"]
    require(spec["org"] == str(org), 403, "DENIED")
    recipients = {n.runner_id for n in body.nodes}
    if body.standby:
        recipients.add(body.standby)
    for rid in recipients:
        runner = await one(
            db,
            """SELECT * FROM enrolled_runners WHERE id=:id
            AND project_id=wf_dispatch_project()""",
            id=rid,
        )
        require(runner and eligible(runner, spec["policy"]), 403, "RUNNER_UNAVAILABLE")
    doc = {
        "state": "active",
        "standby": str(body.standby) if body.standby else None,
        "nodes": body.model_dump(mode="json")["nodes"],
        "tasks": {n.name: {"state": "pending", "history": []} for n in body.nodes},
    }
    row = await one(
        db,
        """INSERT INTO agent_graphs
        (id,project_id,run_id,attempt_id,creator,request_key,spec_digest,document)
        VALUES(:id,wf_dispatch_project(),:r,:a,:u,:k,:d,CAST(:doc AS jsonb))
        ON CONFLICT DO NOTHING RETURNING *""",
        id=uuid4(),
        r=str(run_id),
        a=parent["attempt_id"],
        u=uid,
        k=key,
        d=graph_digest,
        doc=json.dumps(doc),
    )
    require(row, 409, "GRAPH_ALREADY_SCHEDULED")
    await db.commit()
    return view(row)


@router.get("/runs/{run_id}/agent-graphs")
async def graphs(
    run_id: UUID, org: UUID, project: UUID, uid: str = USER, db: AsyncSession = DB
):
    await scope(db, uid, org, project, "projects.read")
    ids = await db.scalars(
        text("""SELECT id FROM agent_graphs
        WHERE project_id=wf_dispatch_project() AND run_id=:run
        ORDER BY created_at DESC LIMIT 3"""),
        {"run": str(run_id)},
    )
    return {"items": [view((await load(db, gid))[0]) for gid in ids]}


class Poll(Wire):
    org_id: UUID
    policy_digest: Digest
    manifests: bool = False


@router.post("/agent-graphs/discover")
async def discover(body: Poll, runner=RUNNER, db: AsyncSession = DB):
    """Return one ready graph ID. Claim rechecks permissions and capacity under lock."""
    require(runner["status"] == "active", 403, "RUNNER_DRAINED")
    row = await one(
        db,
        """
        SELECT g.id FROM agent_graphs g
        JOIN dispatch_outbox o ON g.project_id=o.project_id AND g.attempt_id=o.attempt_id
        CROSS JOIN LATERAL jsonb_array_elements(g.document->'nodes') n
        CROSS JOIN LATERAL (SELECT g.document->'tasks'->(n->>'name') AS t) task
        WHERE g.project_id=wf_dispatch_project() AND g.document->>'state'='active'
          AND o.event_type='runner.dispatch' AND o.state IN ('ready','leased')
          AND o.payload->'spec'->>'org'=:org
          AND o.payload->'spec'->'request'->>'policy_digest'=:digest
          AND o.payload->'spec'->'policy'->>'pool'=:pool
          AND o.payload->'spec'->'policy'->>'profile'=:profile
          AND o.payload->'spec'->'policy'->>'image'=:image
          AND (:manifests OR n->>'kind'<>'json-manifest')
          AND (n->>'runner_id'=:rid OR (g.document->>'standby'=:rid AND
               (jsonb_array_length(t->'history')>0 OR g.created_at <= now()-interval '60 seconds')))
          AND (t->>'state'='pending' OR (t->>'state'='leased' AND
               CAST(t->'history'->-1->>'expires' AS bigint)<=extract(epoch FROM now())))
          AND NOT EXISTS (SELECT FROM jsonb_array_elements_text(n->'needs') d(name)
               WHERE g.document->'tasks'->d.name->>'state' IS DISTINCT FROM 'completed')
        ORDER BY g.created_at, g.id LIMIT 1""",
        rid=str(runner["id"]),
        org=str(body.org_id),
        digest=body.policy_digest,
        pool=str(runner["pool"]),
        image=runner["image"],
        profile=runner["profile"],
        manifests=body.manifests,
    )
    await db.commit()
    return {"graph_id": row["id"]} if row else Response(status_code=204)


@router.get("/agent-graphs/{graph_id}")
async def inspect(
    graph_id: UUID, org: UUID, project: UUID, uid: str = USER, db: AsyncSession = DB
):
    await scope(db, uid, org, project, "projects.read")
    row, _, _ = await load(db, graph_id)
    return view(row)


def envelope(ticket):
    kid = settings.runner_assignment_signing_key_id.strip()
    try:
        key = Ed25519PrivateKey.from_private_bytes(
            bytes.fromhex(settings.runner_assignment_signing_private_key_hex)
        )
        if not kid:
            raise ValueError
    except ValueError:
        raise HTTPException(503, "ASSIGNMENT_SIGNING_UNAVAILABLE") from None
    return {
        "ticket": ticket.model_dump(mode="json"),
        "key_id": kid,
        "signature": key.sign(ticket_message(kid, ticket)).hex(),
    }


class Claim(Wire):
    manifests: bool = False


@router.post("/agent-graphs/{graph_id}/claim")
async def claim(
    graph_id: UUID, body: Claim, key: str = KEY, runner=RUNNER, db: AsyncSession = DB
):
    row, parent, now = await load(db, graph_id)
    doc = row["document"]
    if doc["state"] != "active":
        await persist(db, row)
        return Response(status_code=204)
    spec = parent["payload"]["spec"]
    require(eligible(runner, spec["policy"]), 403, "RUNNER_UNAVAILABLE")
    tasks = doc["tasks"]
    rid = str(runner["id"])
    identity = digest_of([rid, key, runner["public_key"]])
    for task in tasks.values():
        for item in task["history"]:
            if item["claim"] == identity:
                require(item["status"] == "leased", 409, "CLAIM_CLOSED")
                return envelope(Ticket.model_validate(task["ticket"]))
    # principal holds this runner row until commit. Racing claims on other
    # graphs cannot both observe the last free advisory slot.
    active = await db.scalar(
        text("""
        SELECT count(*) FROM agent_graphs g
        JOIN dispatch_outbox o ON o.attempt_id=g.attempt_id AND o.project_id=g.project_id
        CROSS JOIN LATERAL jsonb_each(g.document->'tasks') AS t
        WHERE g.project_id=wf_dispatch_project() AND g.document->>'state'='active'
        AND o.event_type='runner.dispatch' AND o.state IN ('ready','leased')
        AND t.value->>'state'='leased'
        AND t.value->'ticket'->'task'->>'runner_id'=:rid
        AND CAST(t.value->'history'->-1->>'expires' AS bigint)>:now
    """),
        {"rid": rid, "now": now},
    )
    for node in doc["nodes"]:
        task = tasks[node["name"]]
        if (
            active >= runner["slots"]
            or (node["kind"] == "json-manifest" and not body.manifests)
            or not (
                node["runner_id"] == rid
                or (
                    doc.get("standby") == rid
                    and (task["history"] or now >= row["born"] + 60)
                )
            )
            or task["state"] != "pending"
        ):
            continue
        if any(tasks[n]["state"] != "completed" for n in node["needs"]):
            continue
        ticket = Ticket(
            schema_version="2",
            graph_id=graph_id,
            graph_digest=row["spec_digest"],
            org_id=spec["org"],
            project_id=row["project_id"],
            run_id=row["run_id"],
            attempt_id=row["attempt_id"],
            task={**node, "runner_id": rid},
            lease_id=uuid4(),
            generation=len(task["history"]) + 1,
            expires=now + 60,
            admission=spec["request"],
            policy=spec["policy"],
            inputs=[tasks[n]["result"] for n in node["needs"]],
        )
        response = envelope(ticket)
        task.update(
            state="leased",
            ticket=response["ticket"],
            signer=digest_of(runner["public_key"]),
        )
        task["history"].append(
            {
                "status": "leased",
                "runner_id": rid,
                "claim": identity,
                "expires": ticket.expires,
                "ticket_digest": model_digest(ticket),
            }
        )
        await persist(db, row)
        return response
    await persist(db, row)
    return Response(status_code=204)


@router.post("/agent-graphs/{graph_id}/complete")
async def complete(
    graph_id: UUID, body: Completion, runner=RUNNER, db: AsyncSession = DB
):
    row, _, _ = await load(db, graph_id)
    doc = row["document"]
    tasks = doc["tasks"]
    task = tasks.get(body.result.task)
    require(
        task
        and task.get("ticket")
        and task["signer"] == digest_of(runner["public_key"]),
        403,
        "WRONG_AGENT",
    )
    ticket = Ticket.model_validate(task["ticket"])
    require(ticket.task.runner_id == runner["id"], 403, "WRONG_AGENT")
    require(body.ticket_digest == model_digest(ticket), 409, "LEASE_STALE")
    require(
        body.result == evaluate(ticket, manifest_ok=body.result.consistent),
        409,
        "ARTIFACT_MISMATCH",
    )
    ack = {"task": ticket.task.name, "artifact_digest": body.result.artifact_digest}
    if task["state"] == "completed":
        return ack
    if doc["state"] != "active" or task["state"] != "leased":
        await persist(db, row)
        raise HTTPException(409, "LEASE_STALE")
    task.update(state="completed", result=body.result.model_dump(mode="json"))
    task["history"][-1]["status"] = "completed"
    if all(t["state"] == "completed" for t in tasks.values()):
        doc["state"] = "completed"
    await persist(db, row)
    return ack
