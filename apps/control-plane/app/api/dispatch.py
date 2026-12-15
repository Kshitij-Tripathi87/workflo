"""PostgreSQL-only runner control. Never executes customer code or grants trust."""

import base64
import hashlib
import json
import secrets
import time
from datetime import UTC
from uuid import UUID, uuid4

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from workflo_schema.contracts.canonical import digest_of, sha256_digest
from workflo_schema.contracts.dispatch import (
    Admission,
    Admitted,
    ASSIGNMENT_KEY_ID_HEADER,
    ASSIGNMENT_SIGNATURE_HEADER,
    Assignment,
    Completion,
    Enroll,
    Failure,
    Lease,
    Observation,
    Policy,
    Problem,
    Proof,
    Register,
    Rotate,
    Stop,
    Wire,
    assignment_signature_message,
)

from app.api.v1.workspaces import actor, audit, authorize
from app.core.config import settings
from app.db.database import get_db, set_tenant_context
from app.db.models import DispatchOutbox, RunAttempt, TestRun
from app.services.dispatch_service import DispatchService


def _sign_assignment_response(response: Response, assignment: Assignment) -> Assignment:
    """Authenticate the exact assignment body before it leaves the control plane."""
    key_id = settings.runner_assignment_signing_key_id.strip()
    private_hex = settings.runner_assignment_signing_private_key_hex.strip()
    try:
        if (
            not key_id
            or len(private_hex) != 64
            or any(ch not in "0123456789abcdefABCDEF" for ch in private_hex)
        ):
            raise ValueError("assignment signer is not configured")
        private_key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(private_hex))
        signature = private_key.sign(
            assignment_signature_message(key_id, assignment)
        ).hex()
    except (TypeError, ValueError):
        # Never return an unsigned assignment, including in development.
        raise HTTPException(
            503,
            detail={
                "code": "ASSIGNMENT_SIGNING_UNAVAILABLE",
                "schema_version": "2",
            },
        ) from None

    response.headers[ASSIGNMENT_KEY_ID_HEADER] = key_id
    response.headers[ASSIGNMENT_SIGNATURE_HEADER] = signature
    response.headers["Cache-Control"] = "no-store"
    return assignment


class ControlRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def guarded(request):
            if request.method in ("POST", "PUT"):
                size = request.headers.get("content-length", "")
                if (
                    not size.isascii()
                    or not size.isdigit()
                    or len(size) > 6
                    or int(size) > 16384
                    or "transfer-encoding" in request.headers
                ):
                    raise HTTPException(
                        413, detail={"code": "SIZE_LIMIT", "schema_version": "2"}
                    )
            try:
                response = await handler(request)
            except RequestValidationError:
                # Do not echo rejected enrollment credentials in validation details.
                raise HTTPException(
                    422, detail={"code": "INVALID_INPUT", "schema_version": "2"}
                ) from None
            except HTTPException as exc:
                if isinstance(exc.detail, dict) and "code" in exc.detail:
                    raise
                code = {401: "UNAUTHENTICATED", 403: "FORBIDDEN", 404: "NOT_FOUND"}.get(
                    exc.status_code, "UNAVAILABLE"
                )
                raise HTTPException(
                    exc.status_code, detail={"code": code, "schema_version": "2"}
                ) from None
            response.headers["Cache-Control"] = "no-store"
            return response

        return guarded


router = APIRouter(prefix="/v2", tags=["runner control"], route_class=ControlRoute)
DB = Depends(get_db)
USER = Depends(actor)
KEY = Header(alias="Idempotency-Key", min_length=1, max_length=96, pattern=r"^[!-~]+$")


def require(value, code=409, reason="CONFLICT"):
    if not value:
        raise HTTPException(
            code, detail=Problem(code=reason, schema_version="2").model_dump()
        )


async def one(db, sql, **args):
    return (await db.execute(text(sql), args)).mappings().first()


async def bind(db, project):
    require(
        db.get_bind().dialect.name == "postgresql" and settings.rls_enabled,
        503,
        "POSTGRES_REQUIRED",
    )
    await set_tenant_context(db, str(project))
    await db.execute(
        text("SELECT set_config('app.dispatch_project',:p,true)"), {"p": str(project)}
    )


async def scope(db, uid, org, pid, action):
    role = await authorize(db, uid, org, action)
    # Check visibility before binding the project GUC. Binding first would
    # implicitly grant visibility through the legacy project policy.
    row = await one(
        db,
        """SELECT id FROM projects WHERE org_id=wf_org() AND id=:p AND
        (:admin OR EXISTS(SELECT 1 FROM project_memberships m WHERE m.org_id=wf_org()
        AND m.project_id=:p AND m.user_id=wf_actor()))""",
        p=str(pid),
        admin=role in ("owner", "admin"),
    )
    require(row, 404, "PROJECT_UNAVAILABLE")
    await bind(db, pid)
    return role


async def event(db, run, attempt, who, kind, payload, seq=None):
    await one_insert(
        db,
        """INSERT INTO run_events(project_id,run_id,attempt_id,actor,kind,seq,digest)
            VALUES(wf_dispatch_project(),:r,:a,:who,:kind,:seq,:digest)""",
        r=str(run),
        a=str(attempt),
        who=str(who),
        kind=kind,
        seq=seq,
        digest=digest_of(payload),
    )


async def one_insert(db, sql, **args):
    await db.execute(text(sql), args)


@router.put("/projects/{project}/policy")
async def policy(
    project: UUID, org: UUID, body: Policy, uid: str = USER, db: AsyncSession = DB
):
    await scope(db, uid, org, project, "projects.manage")
    data = body.model_dump(mode="json")
    digest = digest_of(data)
    await one_insert(
        db,
        """INSERT INTO runner_policies VALUES(wf_dispatch_project(),wf_org(),CAST(:p AS jsonb),:d)
        ON CONFLICT DO NOTHING""",
        p=json.dumps(data),
        d=digest,
    )
    saved = await one(
        db, "SELECT digest FROM runner_policies WHERE project_id=wf_dispatch_project()"
    )
    require(saved and saved["digest"] == digest, 409, "POLICY_PINNED")
    await audit(db, "dispatch.policy", digest)
    await db.commit()
    return {"digest": digest}


async def stage(db, run, n, first=False):
    a = RunAttempt(
        id=str(uuid4()),
        run_id=run.id,
        project_id=run.project_id,
        attempt_number=n,
        state="ADMITTED",
    )
    o = DispatchOutbox(
        id=str(uuid4()),
        run_id=run.id,
        attempt_id=a.id,
        project_id=run.project_id,
        state="ready",
        event_type="runner.dispatch",
        payload={"spec": run.spec_json},
        max_attempts=3,
    )
    await DispatchService(db).stage(run, a, o)
    return a.id


@router.post("/runs", status_code=201, response_model=Admitted)
async def admit(
    body: Admission,
    org: UUID,
    response: Response,
    key: str = KEY,
    uid: str = USER,
    db: AsyncSession = DB,
):
    pid = str(body.project_id)
    await scope(db, uid, org, pid, "runs.submit")
    pin = await one(
        db,
        "SELECT * FROM runner_policies WHERE project_id=wf_dispatch_project() FOR UPDATE",
    )
    require(pin, 403, "POLICY_MISSING")
    spec = body.model_dump(mode="json")
    identity = "b:" + digest_of([uid, pid, key])
    prior = await one(
        db,
        """SELECT r.id,r.spec_json,a.id AS attempt FROM test_runs r JOIN run_attempts a ON
        a.run_id=r.id WHERE r.project_id=wf_dispatch_project() AND r.idempotency_key=:k AND a.attempt_number=1""",
        k=identity,
    )
    if prior:
        require(prior["spec_json"]["request"] == spec, 409, "IDEMPOTENCY_CONFLICT")
        response.status_code = 200
        return {
            "run_id": prior["id"],
            "attempt_id": prior["attempt"],
            "state": "ADMITTED",
        }
    policy = pin["policy"]
    require(
        body.commit != "0" * 40
        and pin["digest"] == body.policy_digest
        and all(policy[k] == spec[k] for k in ("repository", "profile", "pool")),
        403,
        "POLICY_DENIED",
    )
    used = await db.scalar(
        text("""SELECT count(*) FROM dispatch_outbox WHERE project_id=wf_dispatch_project()
        AND state IN ('ready','leased','stopping','lost')""")
    )
    require(used < policy["queue_limit"], 429, "PROJECT_QUOTA")
    run = TestRun(
        id=str(uuid4()),
        project_id=pid,
        goal="verification",
        status="queued",
        idempotency_key=identity,
        spec_json={
            "channel": "runner",
            "request": spec,
            "owner": uid,
            "org": str(org),
            "policy": policy,
        },
    )
    aid = await stage(db, run, 1)
    await event(db, run.id, aid, uid, "admitted", spec)
    await db.commit()
    return {"run_id": run.id, "attempt_id": aid, "state": "ADMITTED"}


@router.get("/runs/{run_id}")
async def read(
    run_id: UUID, org: UUID, project: UUID, uid: str = USER, db: AsyncSession = DB
):
    role = await scope(db, uid, org, project, "projects.read")
    row = await one(
        db,
        """SELECT r.id,r.status,r.summary_json,a.id AS attempt_id,a.attempt_number,o.state,
        r.spec_json->'request'->>'commit' AS commit,
        r.spec_json->'request'->>'policy_digest' AS policy_digest,
        r.spec_json->'request'->>'repository' AS repository,
        r.spec_json->'request'->>'profile' AS profile,
        r.spec_json->'policy'->>'image' AS image,
        COALESCE(o.stop_reason='cancel' AND o.state='stopping',false) AS cancel_pending,
        (o.state IN ('ready','leased','lost') AND
        (:admin OR o.payload->'spec'->>'owner'=:actor)) AS can_cancel
        FROM test_runs r JOIN run_attempts a ON a.run_id=r.id JOIN dispatch_outbox o ON o.attempt_id=a.id
        WHERE r.id=:r AND r.project_id=wf_dispatch_project() ORDER BY a.attempt_number DESC LIMIT 1""",
        r=str(run_id),
        admin=role in ("owner", "admin"),
        actor=str(uid),
    )
    require(row, 404, "RUN_UNAVAILABLE")
    history = await db.execute(
        text("""SELECT id,actor,kind,attempt_id,seq,digest,occurred_at FROM run_events
        WHERE run_id=:r AND project_id=wf_dispatch_project() ORDER BY id DESC LIMIT 100"""),
        {"r": str(run_id)},
    )
    return {**row, "events": history.mappings().all()}


@router.post("/runners/registrations", status_code=201)
async def register(
    org: UUID,
    project: UUID,
    body: Register,
    key: str = KEY,
    uid: str = USER,
    db: AsyncSession = DB,
):
    await scope(db, uid, org, project, "projects.manage")
    pin = await one(
        db, "SELECT policy FROM runner_policies WHERE project_id=wf_dispatch_project()"
    )
    require(pin and pin["policy"]["pool"] == str(body.pool), 403, "POOL_DENIED")
    token = secrets.token_hex(32)
    rid = uuid4()
    row = await one(
        db,
        """INSERT INTO enrolled_runners(id,project_id,pool,slots,host_key,token_hash,token_until,status,registration)
        VALUES(:id,wf_dispatch_project(),:pool,:slots,:host,:token,clock_timestamp()+interval '15 minutes','pending',:reg)
        ON CONFLICT DO NOTHING RETURNING id""",
        id=rid,
        pool=body.pool,
        slots=body.capacity,
        host=body.host_key,
        token=hashlib.sha256(token.encode()).hexdigest(),
        reg=digest_of([uid, key]),
    )
    require(row, 409, "REGISTRATION_USED")
    await audit(db, "runner.registration", rid)
    await db.commit()
    return {"runner_id": rid, "token": token}


@router.post("/runners/enroll")
async def enroll(project: UUID, body: Enroll, db: AsyncSession = DB):
    await bind(db, project)
    row = await one(
        db,
        """UPDATE enrolled_runners SET public_key=:key,token_hash=NULL,image=:image,
        profile=:profile,status='active' WHERE token_hash=:hash AND project_id=wf_dispatch_project()
        AND token_until>clock_timestamp() AND status='pending' AND host_key<>:key RETURNING id""",
        hash=hashlib.sha256(body.token.encode()).hexdigest(),
        key=body.public_key,
        image=body.image,
        profile=body.profile,
    )
    require(row, 401, "INVALID_ENROLLMENT")
    await db.commit()
    return {"runner_id": row["id"], "strict_eligible": False}


def decode(part):
    return base64.b64decode(
        part + "=" * (-len(part) % 4), altchars=b"-_", validate=True
    )


async def principal(request: Request, db: AsyncSession = DB):
    header = request.headers.get("authorization", "")
    require(
        header.startswith("Runner ") and len(header) <= 2048 and not request.url.query,
        401,
        "RUNNER_REQUIRED",
    )
    host = request.url.path.endswith("/teardown")
    try:
        head, payload, sig = header[7:].split(".")
        if json.loads(decode(head)) != {"alg": "EdDSA", "typ": "JWT"}:
            raise ValueError
        claims = Proof.model_validate_json(decode(payload))
        rid, pid = UUID(claims.sub), UUID(claims.project)
        now = int(time.time())
        if not (
            now - 60 <= claims.iat <= now + 5
            and now < claims.exp <= claims.iat + 60
            and claims.request_key == request.headers.get("Idempotency-Key")
            and claims.method == request.method
            and claims.path == request.url.path
            and claims.digest == sha256_digest(await request.body())
        ):
            raise ValueError
        await bind(db, pid)
        row = await one(
            db,
            """SELECT * FROM enrolled_runners WHERE id=:rid AND
            project_id=wf_dispatch_project() FOR UPDATE""",
            rid=rid,
        )
        if (
            not row
            or not row["public_key"]
            or (not host and row["status"] == "revoked")
        ):
            raise ValueError
        key = row["host_key" if host else "public_key"]
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(key)).verify(
            decode(sig), f"{head}.{payload}".encode()
        )
    except (InvalidSignature, ValueError, TypeError, UnicodeError, RecursionError):
        raise HTTPException(401, detail="INVALID_RUNNER_PROOF") from None
    await one_insert(
        db,
        "DELETE FROM runner_nonces WHERE runner_id=:r AND expires_at<clock_timestamp()-interval '1 minute'",
        r=rid,
    )
    nonce = await one(
        db,
        """INSERT INTO runner_nonces VALUES(wf_dispatch_project(),:r,:j,to_timestamp(:exp))
        ON CONFLICT DO NOTHING RETURNING jti""",
        r=rid,
        j=claims.jti,
        exp=claims.exp,
    )
    require(nonce, 401, "PROOF_REPLAY")
    # Nonces survive rejected stale writes and other failed operations.
    await db.commit()
    await bind(db, pid)
    locked = await one(
        db, "SELECT * FROM enrolled_runners WHERE id=:id FOR UPDATE", id=rid
    )
    require(
        locked
        and locked["host_key" if host else "public_key"] == key
        and (host or locked["status"] != "revoked")
        and time.time() < claims.exp,
        401,
        "RUNNER_REVOKED",
    )
    return locked


RUNNER = Depends(principal)


@router.get("/runners/me")
async def me(runner=RUNNER):
    return {"id": runner["id"], "status": runner["status"], "strict_eligible": False}


@router.post("/runners/me/drain")
async def drain(body: Wire, runner=RUNNER, db: AsyncSession = DB):
    await one_insert(
        db, "UPDATE enrolled_runners SET status='draining' WHERE id=:r", r=runner["id"]
    )
    await db.commit()
    return {"state": "draining"}


@router.post("/runners/{runner_id}/revoke")
async def revoke(
    runner_id: UUID, org: UUID, project: UUID, uid: str = USER, db: AsyncSession = DB
):
    await scope(db, uid, org, project, "projects.manage")
    row = await one(
        db,
        "UPDATE enrolled_runners SET status='revoked',token_hash=NULL WHERE id=:r RETURNING id",
        r=runner_id,
    )
    require(row, 404, "RUNNER_UNAVAILABLE")
    await one_insert(
        db,
        """UPDATE dispatch_outbox SET state='lost',stop_reason=coalesce(stop_reason,'worker_unavailable')
                         WHERE runner_id=:r AND state='leased'""",
        r=runner_id,
    )
    await audit(db, "runner.revoked", runner_id)
    await db.commit()
    return {"state": "revoked"}


@router.post("/runners/{runner_id}/rotate")
async def rotate(
    runner_id: UUID,
    org: UUID,
    project: UUID,
    body: Rotate,
    uid: str = USER,
    db: AsyncSession = DB,
):
    await scope(db, uid, org, project, "projects.manage")
    row = await one(
        db,
        """UPDATE enrolled_runners SET public_key=:key WHERE id=:r AND status='active'
        AND host_key<>:key AND public_key<>:key RETURNING id""",
        r=runner_id,
        key=body.public_key,
    )
    require(row)
    busy = await db.scalar(
        text(
            "SELECT count(*) FROM dispatch_outbox WHERE runner_id=:r AND state IN ('leased','stopping','lost')"
        ),
        {"r": runner_id},
    )
    require(not busy, 409, "RUNNER_BUSY")
    await audit(db, "runner.rotated", runner_id)
    await db.commit()
    return {"state": "active"}


async def reap(db):
    # Expired work retains its slot. Only the bound host can release it.
    expired = (
        (
            await db.execute(
                text("""
        UPDATE dispatch_outbox SET state='lost',stop_reason='worker_unavailable'
        WHERE state='leased' AND project_id=wf_dispatch_project()
        AND claimed_until<=clock_timestamp() AT TIME ZONE 'UTC'
        RETURNING run_id,attempt_id
    """)
            )
        )
        .mappings()
        .all()
    )
    for row in expired:
        await event(db, row["run_id"], row["attempt_id"], "scheduler", "expired", {})
    return len(expired)


@router.post("/runner/claims", response_model=Assignment)
async def claim(
    body: Wire,
    response: Response,
    key: str = KEY,
    runner=RUNNER,
    db: AsyncSession = DB,
):
    require(runner["status"] == "active", 403, "RUNNER_DRAINED")
    await reap(db)
    rid = runner["id"]
    previous = await one(
        db,
        """SELECT state,assignment,claimed_until>clock_timestamp() AT TIME ZONE 'UTC' AS live
        FROM dispatch_outbox WHERE runner_id=:r AND claim_key=:key FOR UPDATE""",
        r=rid,
        key=key,
    )
    if previous:
        require(previous["state"] == "leased" and previous["live"], 409, "LEASE_STALE")
        assignment = Assignment.model_validate(previous["assignment"])
        return _sign_assignment_response(response, assignment)
    reserved = await db.scalar(
        text("""SELECT count(*) FROM dispatch_outbox
        WHERE runner_id=:rid AND state IN ('leased','stopping','lost')"""),
        {"rid": rid},
    )
    if reserved >= runner["slots"]:
        await db.commit()
        return Response(status_code=204)
    item = await one(
        db,
        """SELECT o.*,a.attempt_number FROM dispatch_outbox o JOIN run_attempts a
        ON a.id=o.attempt_id WHERE o.project_id=wf_dispatch_project() AND o.state='ready'
        AND o.event_type='runner.dispatch' AND o.available_at<=clock_timestamp() AT TIME ZONE 'UTC'
        AND o.payload->'spec'->'policy'->>'pool'=:pool
        AND o.payload->'spec'->'policy'->>'image'=:image
        AND o.payload->'spec'->'policy'->>'profile'=:profile
        ORDER BY o.created_at,o.id LIMIT 1 FOR UPDATE OF o SKIP LOCKED""",
        pool=str(runner["pool"]),
        image=runner["image"],
        profile=runner["profile"],
    )
    if not item:
        await db.commit()
        return Response(status_code=204)
    spec = item["payload"]["spec"]
    generation = item["attempt_number"]
    lease = uuid4()
    row = await one(
        db,
        """UPDATE dispatch_outbox SET state='leased',runner_id=:rid,
        lease_id=:lease,generation=:n,claimed_by=:worker,attempts_count=attempts_count+1,
        assignment_deadline=clock_timestamp()+make_interval(secs=>:timeout),
        claimed_until=(clock_timestamp() AT TIME ZONE 'UTC')+make_interval(secs=>:duration)
        WHERE id=:id RETURNING claimed_until""",
        rid=rid,
        lease=lease,
        n=generation,
        worker=str(rid),
        id=item["id"],
        timeout=spec["policy"]["timeout_seconds"],
        duration=min(60, spec["policy"]["timeout_seconds"]),
    )
    until = row["claimed_until"]
    await one_insert(
        db,
        "UPDATE run_attempts SET worker_id=:worker,state='PROVISIONING',lease_until=:t WHERE id=:a",
        worker=str(rid),
        t=until,
        a=item["attempt_id"],
    )
    await one_insert(
        db, "UPDATE test_runs SET status='running' WHERE id=:r", r=item["run_id"]
    )
    assignment = Assignment(
        schema_version="2",
        runner_id=rid,
        project_id=item["project_id"],
        org_id=spec["org"],
        run_id=item["run_id"],
        attempt_id=item["attempt_id"],
        lease_id=lease,
        generation=generation,
        expires_at=until.replace(tzinfo=UTC).isoformat(),
        heartbeat_seconds=15,
        nonce=secrets.token_hex(32),
        request=spec["request"],
        policy=spec["policy"],
        strict_eligible=False,
    )
    await one_insert(
        db,
        "UPDATE dispatch_outbox SET claim_key=:key,assignment=CAST(:data AS jsonb) WHERE id=:id",
        key=key,
        data=assignment.model_dump_json(),
        id=item["id"],
    )
    await event(
        db,
        item["run_id"],
        item["attempt_id"],
        rid,
        "claimed",
        assignment.model_dump(mode="json"),
    )
    signed_assignment = _sign_assignment_response(response, assignment)
    await db.commit()
    return signed_assignment


@router.post("/runs/{run_id}/cancel")
async def cancel(
    run_id: UUID, org: UUID, project: UUID, uid: str = USER, db: AsyncSession = DB
):
    role = await scope(db, uid, org, project, "projects.read")
    item = await one(
        db,
        """SELECT * FROM dispatch_outbox WHERE run_id=:r AND project_id=wf_dispatch_project()
        AND state IN ('ready','leased','stopping','lost') FOR UPDATE""",
        r=str(run_id),
    )
    require(item, 404, "RUN_UNAVAILABLE")
    require(
        role in ("owner", "admin") or item["payload"]["spec"]["owner"] == uid,
        403,
        "CANCEL_DENIED",
    )
    if item["stop_reason"] == "cancel":
        return {"state": "CANCEL_REQUESTED"}
    require(item["state"] != "stopping")
    queued = item["state"] == "ready"
    await one_insert(
        db,
        "UPDATE dispatch_outbox SET state=:s,stop_reason='cancel' WHERE id=:id",
        s="withdrawn" if queued else "stopping",
        id=item["id"],
    )
    aid = item["attempt_id"]
    await one_insert(
        db,
        "UPDATE run_attempts SET state=:s WHERE id=:a",
        a=aid,
        s="REJECTED" if queued else "CANCEL_REQUESTED",
    )
    if queued:
        await one_insert(
            db, "UPDATE test_runs SET status='withdrawn' WHERE id=:r", r=str(run_id)
        )
    await event(db, run_id, aid, uid, "withdrawn" if queued else "cancel_requested", {})
    await db.commit()
    return {"state": "WITHDRAWN" if queued else "CANCEL_REQUESTED"}


async def locked_attempt(db, runner, attempt, body):
    row = await one(
        db,
        """SELECT *,claimed_until>clock_timestamp() AT TIME ZONE 'UTC' AS live
        FROM dispatch_outbox WHERE attempt_id=:a AND runner_id=:r AND project_id=wf_dispatch_project()
        AND lease_id=:lid AND generation=:n FOR UPDATE""",
        a=str(attempt),
        r=runner["id"],
        lid=body.lease_id,
        n=body.generation,
    )
    require(row, 409, "LEASE_STALE")
    return row


async def mutation(db, runner, attempt, body, kind, stop=None):
    row = await locked_attempt(db, runner, attempt, body)
    if (
        kind == "heartbeat"
        and row["state"] == "stopping"
        and row["stop_reason"] == "cancel"
        and row["live"]
    ):
        return {"cancel_requested": True}
    require(row["state"] == "leased" and row["live"], 409, "LEASE_STALE")
    data = body.model_dump(mode="json")
    if body.sequence <= row["seq"] and kind in ("artifact", "progress"):
        old = await one(
            db,
            "SELECT kind,digest FROM run_events WHERE attempt_id=:a AND seq=:n",
            a=str(attempt),
            n=body.sequence,
        )
        require(
            old and old["kind"] == kind and old["digest"] == digest_of(data),
            409,
            "SEQUENCE_INVALID",
        )
        return {"duplicate": True}
    require(body.sequence == row["seq"] + 1, 409, "SEQUENCE_INVALID")
    result = await one(
        db,
        """UPDATE dispatch_outbox SET seq=:seq,
        state=CASE WHEN :stop THEN 'stopping' ELSE state END,stop_reason=:reason,
        claimed_until=CASE WHEN :beat THEN least(assignment_deadline,clock_timestamp()+interval '60 seconds')
        AT TIME ZONE 'UTC' ELSE claimed_until END
        WHERE id=:id AND claimed_until>clock_timestamp() AT TIME ZONE 'UTC' RETURNING claimed_until""",
        seq=body.sequence,
        stop=stop is not None,
        reason=stop,
        beat=kind == "heartbeat",
        id=row["id"],
    )
    require(result, 409, "LEASE_STALE")
    if kind == "heartbeat":
        await one_insert(
            db,
            """UPDATE run_attempts SET heartbeat_at=clock_timestamp() AT TIME ZONE 'UTC',
            lease_until=:t WHERE id=:a""",
            a=str(attempt),
            t=result["claimed_until"],
        )
    if stop:
        await one_insert(
            db, "UPDATE run_attempts SET state='TEARDOWN' WHERE id=:a", a=str(attempt)
        )
    await event(db, row["run_id"], attempt, runner["id"], kind, data, body.sequence)
    if kind == "complete":
        run = await db.get(TestRun, row["run_id"])
        if run is not None:
            summary = dict(run.summary_json or {})
            summary.update(
                {
                    "execution": "completed",
                    "qa": body.qa,
                    "trust": "unknown",
                    "pytest": {
                        "exit_code": body.pytest_exit_code,
                        "timed_out": body.pytest_timed_out,
                        "total": body.total,
                        "passed": body.passed,
                        "failed": body.failed,
                        "skipped": body.skipped,
                        "duration_ms": body.duration_ms,
                        "test_results": [
                            item.model_dump(mode="json") for item in body.test_results
                        ],
                        "test_results_truncated": body.test_results_truncated,
                    },
                    "evidence": {
                        "source_digest": body.source_digest,
                        "image_digest": body.image_digest,
                        "report_digest": body.report_digest,
                        "receipt_digest": body.receipt_digest,
                    },
                }
            )
            run.summary_json = summary
    await db.commit()
    return {
        "cancel_requested": False,
        "teardown_required": bool(stop),
        "lease_expires_at": result["claimed_until"].replace(tzinfo=UTC),
    }


@router.post("/attempts/{attempt}/heartbeat")
async def heartbeat(attempt: UUID, body: Lease, runner=RUNNER, db: AsyncSession = DB):
    return await mutation(db, runner, attempt, body, "heartbeat")


@router.post("/attempts/{attempt}/events")
async def observe(
    attempt: UUID, body: Observation, runner=RUNNER, db: AsyncSession = DB
):
    require(body.kind == "progress", 422, "INVALID_EVENT")
    return await mutation(db, runner, attempt, body, body.kind)


@router.post("/attempts/{attempt}/artifacts")
async def artifact(
    attempt: UUID, body: Observation, runner=RUNNER, db: AsyncSession = DB
):
    require(body.kind == "artifact", 422, "INVALID_ARTIFACT")
    return await mutation(db, runner, attempt, body, body.kind)


@router.post("/attempts/{attempt}/complete")
async def complete(
    attempt: UUID, body: Completion, runner=RUNNER, db: AsyncSession = DB
):
    return await mutation(db, runner, attempt, body, "complete", "result:" + body.qa)


@router.post("/attempts/{attempt}/fail")
async def fail(attempt: UUID, body: Failure, runner=RUNNER, db: AsyncSession = DB):
    return await mutation(db, runner, attempt, body, "fail", body.reason)


@router.post("/attempts/{attempt}/teardown")
async def teardown(attempt: UUID, body: Stop, runner=RUNNER, db: AsyncSession = DB):
    # principal requires the separately pinned host key on this path.
    await reap(db)
    row = await locked_attempt(db, runner, attempt, body)
    require(row["state"] in ("lost", "stopping"), 409, "STOP_NOT_REQUESTED")
    run = await db.get(TestRun, row["run_id"])
    require(run is not None, 404, "RUN_UNAVAILABLE")
    reason = row["stop_reason"]
    cancelled = reason == "cancel"
    retry = (
        reason in ("network_interrupted", "worker_unavailable")
        and body.generation < row["max_attempts"]
    )
    result = reason.startswith("result:")
    execution = (
        "completed"
        if result
        else "execution_failed"
        if cancelled
        else "infrastructure_failed"
    )
    summary = {
        **(run.summary_json or {}),
        "execution": execution,
        "cancelled": cancelled,
        "qa": reason.split(":")[1] if result else "inconclusive",
        "trust": "unknown",
        "host_stop_confirmed": True,
    }
    await one_insert(
        db,
        """UPDATE dispatch_outbox SET state='closed',claimed_until=NULL WHERE id=:id""",
        id=row["id"],
    )
    await one_insert(
        db,
        """UPDATE run_attempts SET state=:state,execution_status=:execution,
        cancelled=:cancelled,finished_at=clock_timestamp() AT TIME ZONE 'UTC' WHERE id=:a""",
        a=str(attempt),
        state=execution.upper(),
        execution=execution,
        cancelled=cancelled,
    )
    await event(
        db,
        run.id,
        attempt,
        "host:" + str(runner["id"]),
        "teardown",
        body.model_dump(mode="json"),
    )
    if retry:
        run.status = "queued"
        new = await stage(db, run, body.generation + 1)
        await event(
            db,
            run.id,
            new,
            "scheduler",
            "retry",
            {"previous": str(attempt), "reason": reason},
        )
        answer = {"state": "ADMITTED", "attempt_id": new}
    else:
        run.status = "cancelled" if cancelled else execution
        run.summary_json = summary
        run.finished_at = await db.scalar(
            text("SELECT clock_timestamp() AT TIME ZONE 'UTC'")
        )
        answer = summary
    await db.commit()
    return answer


@router.get("/projects/{project}/policy")
async def read_policy(project: UUID, org: UUID, uid: str = USER, db: AsyncSession = DB):
    await scope(db, uid, org, project, "projects.read")
    return await one(
        db,
        "SELECT digest,policy FROM runner_policies WHERE project_id=wf_dispatch_project()",
    )


@router.get("/runs")
async def history(
    org: UUID,
    project: UUID,
    limit: int = Query(20, ge=1, le=50),
    offset: int = Query(0, ge=0, le=2147483647),
    uid: str = USER,
    db: AsyncSession = DB,
):
    await scope(db, uid, org, project, "projects.read")
    rows = (
        (
            await db.execute(
                text("""
        SELECT r.id,r.status,r.started_at AT TIME ZONE 'UTC' AS started_at,
               r.spec_json->'request'->>'commit' AS commit,
               latest.attempt_id,latest.attempt_number,latest.state
        FROM test_runs r JOIN LATERAL (
            SELECT a.id AS attempt_id,a.attempt_number,o.state
            FROM run_attempts a JOIN dispatch_outbox o ON o.attempt_id=a.id
            WHERE a.run_id=r.id AND o.run_id=r.id AND o.event_type='runner.dispatch'
              AND o.project_id=r.project_id AND a.project_id=r.project_id
            ORDER BY a.attempt_number DESC LIMIT 1
        ) latest ON true
        WHERE r.project_id=wf_dispatch_project()
        ORDER BY r.started_at DESC,r.id DESC LIMIT :take OFFSET :skip
    """),
                {"take": limit + 1, "skip": offset},
            )
        )
        .mappings()
        .all()
    )
    return {"items": rows[:limit], "has_more": len(rows) > limit}
