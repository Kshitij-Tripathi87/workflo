"""Signed runner requests, replay prevention, and exclusive strict leases."""

from base64 import b64decode, urlsafe_b64encode
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import re
from typing import Annotated, Literal
from uuid import uuid4

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import Field
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import utc_now
from app.db.database import set_tenant_context
from app.db.models import AuditEvent, M1DispatchIntent, M1Run, M1RunAttempt, M1RunnerLease, M1RunnerNonce, M1RunnerPresence, M1WorkerProgress, Project
from app.services.m1_admission import AdmissionModel, AdmissionRejected, Digest, Identifier, require_store, timestamp
from app.services.m1_trust import M1Trust, ProjectApproval, RunnerRegistration, TrustConfig, hash_bytes
from workflo_schema.contracts import LifecycleState
from workflo_schema.contracts.canonical import canonical_bytes, digest_of
from workflo_schema.contracts.m1_lease import ASSIGNMENT_CONTEXT, CLAIM_AUDIENCE, CLAIM_PATH, WorkerCompletionRequest, WorkerHeartbeat


LEASE_SECONDS = 300
SEGMENT = re.compile(r"[A-Za-z0-9_-]+")


class RunnerRequest(AdmissionModel):
    sub: Identifier
    aud: Literal["workflo-m1-claims"]
    iat: int
    exp: int
    jti: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{16,128}$")]
    method: Literal["POST"]
    path: Annotated[str, Field(max_length=128)]
    body_digest: Digest | None = None


@dataclass(frozen=True)
class RunnerOperation:
    request: RunnerRequest
    registration: RunnerRegistration
    project: ProjectApproval
    organization: str
    now: datetime


def invalid_runner() -> AdmissionRejected:
    return AdmissionRejected(401, "UNAUTHENTICATED", "A valid signed runner request is required.")


def decode_segment(value: str) -> bytes:
    if not SEGMENT.fullmatch(value):
        raise ValueError("invalid compact JWS segment")
    return b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)


def authenticate_runner(
    header: str, config: TrustConfig, now: datetime, *, path: str, body_digest: str | None,
) -> tuple[RunnerRequest, RunnerRegistration]:
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "runner" or len(token) > 4096:
        raise invalid_runner()
    try:
        encoded_header, encoded_payload, encoded_signature = token.split(".")
        metadata = json.loads(decode_segment(encoded_header))
        if metadata != {"alg": "EdDSA", "typ": "workflo-runner+jwt"}:
            raise invalid_runner()
        request = RunnerRequest.model_validate_json(decode_segment(encoded_payload))
        registration = config.runners.get(request.sub)
        seconds = now.replace(tzinfo=timezone.utc).timestamp()
        if (
            registration is None or request.path != path or request.body_digest != body_digest
            or not (request.iat <= seconds < request.exp and 0 < request.exp - request.iat <= 300)
        ):
            raise invalid_runner()
        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(registration.public_key_hex))
        key.verify(decode_segment(encoded_signature), f"{encoded_header}.{encoded_payload}".encode("ascii"))
        return request, registration
    except (InvalidSignature, ValueError):
        raise invalid_runner() from None


async def begin_operation(
    db: AsyncSession, header: str, config: TrustConfig, *, path: str, body_digest: str | None = None,
) -> RunnerOperation:
    now = utc_now()
    request, registration = authenticate_runner(header, config, now, path=path, body_digest=body_digest)
    project_id = registration.project_id
    project = config.projects.get(project_id)
    if project is None or not registration.approved(project, now):
        raise AdmissionRejected(403, "FORBIDDEN", "Runner eligibility is unavailable or expired.")

    await require_store(db, runner_claims=True)
    await set_tenant_context(db, project_id)
    organization = await db.scalar(select(Project.org_id).where(Project.id == project_id))
    if organization is None or organization != project.policy_bundle.organization_id:
        raise invalid_runner()

    # This row also serializes admission capacity checks and parallel claims.
    presence = insert(M1RunnerPresence).values(
        project_id=project_id, runner_id=request.sub, key_digest=registration.key_digest, seen_at=now,
    )
    await db.execute(presence.on_conflict_do_update(
        index_elements=[M1RunnerPresence.project_id, M1RunnerPresence.runner_id],
        set_={"key_digest": presence.excluded.key_digest, "seen_at": presence.excluded.seen_at},
    ))
    now = utc_now()
    expires = datetime.fromtimestamp(request.exp, timezone.utc).replace(tzinfo=None)
    if now >= expires or not registration.approved(project, now):
        raise invalid_runner()
    await db.execute(delete(M1RunnerNonce).where(
        M1RunnerNonce.project_id == project_id, M1RunnerNonce.runner_id == request.sub,
        M1RunnerNonce.expires_at <= now,
    ))
    consumed = await db.scalar(insert(M1RunnerNonce).values(
        project_id=project_id, runner_id=request.sub, nonce_digest=hash_bytes(request.jti.encode()), expires_at=expires,
    ).on_conflict_do_nothing().returning(M1RunnerNonce.nonce_digest))
    if consumed is None:
        raise invalid_runner()
    return RunnerOperation(request, registration, project, organization, now)


async def claim(db: AsyncSession, header: str, trust: M1Trust) -> dict | None:
    config, signing_key = trust.load()
    operation = await begin_operation(db, header, config, path=CLAIM_PATH)
    request, registration, project, now = operation.request, operation.registration, operation.project, operation.now
    project_id = registration.project_id

    # A lease stays exclusive even after expiry, until teardown/fencing can resolve it.
    occupied = await db.scalar(select(M1RunnerLease.attempt_id).where(
        M1RunnerLease.project_id == project_id, M1RunnerLease.runner_id == request.sub,
    ).limit(1))
    if occupied is not None:
        await db.commit()
        return None

    payload = M1Run.request_json
    candidates = (
        select(M1DispatchIntent, M1Run, M1RunAttempt)
        .join(M1RunAttempt, (M1RunAttempt.id == M1DispatchIntent.attempt_id)
              & (M1RunAttempt.project_id == M1DispatchIntent.project_id))
        .join(M1Run, (M1Run.id == M1DispatchIntent.run_id) & (M1Run.project_id == M1DispatchIntent.project_id))
        .where(
            M1DispatchIntent.project_id == project_id, M1DispatchIntent.runner_id == request.sub,
            M1RunAttempt.state == LifecycleState.ADMITTED.value,
            M1Run.image_digest == project.image_digest,
            payload["profile"]["id"].as_string() == project.profile.id,
            payload["profile"]["version"].as_string() == project.profile.version,
            payload["policy"]["id"].as_string() == project.policy_bundle.bundle_id,
            payload["policy"]["digest"].as_string() == project.policy_bundle.digest(),
            payload["source"]["repository"].as_string().in_(project.repositories),
            *(payload["resources"][field].as_integer() <= limit for field, limit in registration.capacity.model_dump().items()),
            ~select(M1RunnerLease.attempt_id).where(M1RunnerLease.attempt_id == M1DispatchIntent.attempt_id).exists(),
        )
        .order_by(M1DispatchIntent.created_at, M1DispatchIntent.attempt_id)
        .limit(1).with_for_update(of=M1DispatchIntent, skip_locked=True)
    )
    selected = (await db.execute(candidates)).one_or_none()
    if selected is None:
        await db.commit()
        return None
    _, run, attempt = selected
    verified_until = registration.verified_until.astimezone(timezone.utc).replace(tzinfo=None)
    expires_at = min(now + timedelta(seconds=LEASE_SECONDS), verified_until)
    lease = M1RunnerLease(
        attempt_id=attempt.id, run_id=run.id, project_id=project_id, runner_id=request.sub,
        sandbox_id=f"sbx_{uuid4().hex}", fencing_token=1, expires_at=expires_at,
    )
    lease_data = {"fencing_token": lease.fencing_token, "lease_expires_at": timestamp(lease.expires_at)}
    assignment = {
        "assignment_version": "m1-claim-v1", "run_id": run.id, "attempt_id": attempt.id,
        "sandbox_id": lease.sandbox_id, "project_id": project_id, "runner_id": request.sub,
        "source": run.request_json["source"], "profile": run.request_json["profile"],
        "image_digest": run.image_digest, "policy_digest": run.request_json["policy"]["digest"],
        "policy_bundle": run.policy_bundle, "resources": run.request_json["resources"],
        "issued_at": timestamp(now), "lease": lease_data,
    }
    public_key = signing_key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    signature = signing_key.sign(ASSIGNMENT_CONTEXT + canonical_bytes(assignment))
    db.add(lease)
    db.add(AuditEvent(
        actor_type="runner", actor_id=request.sub, organization_id=operation.organization, project_id=project_id,
        action="run.assigned", resource_type="m1_run", resource_id=run.id, outcome="success",
    ))
    await db.commit()
    return {"assignment": assignment, "lease": lease_data, "signature": {
        "algorithm": "Ed25519", "key_id": hash_bytes(public_key),
        "value": urlsafe_b64encode(signature).rstrip(b"=").decode("ascii"),
    }}


async def update_lease(
    db: AsyncSession, header: str, trust: M1Trust, *, attempt_id: str,
    path: str, body: bytes, payload: WorkerHeartbeat,
) -> dict:
    config, _ = trust.load()
    operation = await begin_operation(db, header, config, path=path, body_digest=hash_bytes(body))
    project_id = operation.registration.project_id
    found = (await db.execute(select(M1RunnerLease, M1RunAttempt).join(
        M1RunAttempt, (M1RunAttempt.id == M1RunnerLease.attempt_id)
        & (M1RunAttempt.project_id == M1RunnerLease.project_id),
    ).where(
        M1RunnerLease.attempt_id == attempt_id, M1RunnerLease.project_id == project_id,
        M1RunnerLease.runner_id == operation.request.sub,
    ).with_for_update(of=M1RunnerLease))).one_or_none()
    if found is None:
        raise AdmissionRejected(404, "RESOURCE_NOT_FOUND", "Resource not found.")
    lease, attempt = found
    if lease.fencing_token != payload.fencing_token:
        raise AdmissionRejected(409, "LEASE_EXPIRED", "The attempt lease is no longer valid.")

    progress = await db.get(M1WorkerProgress, attempt_id)
    submission = payload if isinstance(payload, WorkerCompletionRequest) else None
    report_payload = None
    fingerprint = None
    if submission is not None:
        # Preserve the historical digest for clients whose report predates bundles.
        excluded = {"result": {"evidence"}} if submission.result.evidence is None else None
        report_payload = submission.model_dump(mode="json", exclude=excluded)
        fingerprint = digest_of(report_payload)
    if progress and progress.completion_digest is not None:
        if submission and progress.completion_digest == fingerprint:
            await db.commit()
            return {"attempt_id": attempt_id, "completion_status": "recorded"}
        raise AdmissionRejected(409, "INVALID_STATE", "Worker completion has already been recorded.")
    now = utc_now()
    if now >= lease.expires_at or not operation.registration.approved(operation.project, now):
        raise AdmissionRejected(409, "LEASE_EXPIRED", "The attempt lease is no longer valid.")
    if progress is None:
        progress = M1WorkerProgress(attempt_id=attempt_id, run_id=lease.run_id, project_id=project_id, sequence=0)
        db.add(progress)
    if payload.sequence != progress.sequence + 1:
        raise AdmissionRejected(409, "SEQUENCE_INVALID", "Unexpected runner lease sequence.")

    if submission:
        if progress.heartbeat_at is None:
            raise AdmissionRejected(409, "INVALID_STATE", "A lease heartbeat must precede completion.")
        evidence = submission.result.evidence
        if evidence is not None:
            run = await db.scalar(select(M1Run).where(M1Run.id == lease.run_id, M1Run.project_id == project_id))
            if run is None:
                raise AdmissionRejected(404, "RESOURCE_NOT_FOUND", "Resource not found.")
            source = run.request_json["source"]
            if ((evidence.organization_id, evidence.project_id, evidence.run_id, evidence.attempt_id,
                 evidence.sandbox_id, evidence.runner_id) != (operation.organization, project_id, lease.run_id,
                                                              attempt_id, lease.sandbox_id, lease.runner_id)
                or (evidence.repository, evidence.commit) != (source["repository"], source["commit"])
                or evidence.policy_digest != run.request_json["policy"]["digest"]
                or evidence.image_digest != run.image_digest or evidence.started_at < timestamp(run.created_at)
                or evidence.worker_teardown.observed_at > timestamp(now + timedelta(seconds=5))):
                raise AdmissionRejected(422, "EVIDENCE_INVALID", "Evidence does not bind the active attempt.")
        progress.sequence = payload.sequence
        progress.completion_digest = fingerprint
        progress.completion_json = report_payload["result"]
        progress.submitted_at = now
        # A worker report does not supply independent verification or a receipt.
        if submission.result.status == "blocked" and attempt.state == LifecycleState.PROVISIONING.value:
            attempt.state = LifecycleState.INFRASTRUCTURE_FAILED.value
        db.add(AuditEvent(
            actor_type="runner", actor_id=operation.request.sub, organization_id=operation.organization,
            project_id=project_id, action="run.worker_reported", resource_type="m1_run",
            resource_id=lease.run_id, outcome="success",
        ))
        await db.commit()
        return {"attempt_id": attempt_id, "completion_status": "recorded"}

    progress.sequence = payload.sequence
    progress.heartbeat_at = now
    if attempt.state == LifecycleState.ADMITTED.value:
        attempt.state = LifecycleState.PROVISIONING.value
    verified_until = operation.registration.verified_until.astimezone(timezone.utc).replace(tzinfo=None)
    lease.expires_at = min(now + timedelta(seconds=LEASE_SECONDS), verified_until)
    response = {"fencing_token": lease.fencing_token, "lease_expires_at": timestamp(lease.expires_at),
                "cancel_requested": attempt.state == LifecycleState.CANCEL_REQUESTED.value}
    await db.commit()
    return response
