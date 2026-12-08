"""Authentication and durable submission through the existing control plane."""
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from workflo_schema.contracts.assurance import (
    HEARTBEAT_DOMAIN,
    INTENT_DOMAIN,
    OBSERVATION_DOMAIN,
    QA_DOMAIN,
    DeploymentContract,
    DeploymentEvidence,
    Enrollment,
    SignedDeploymentIntent,
    SignedDeploymentObservation,
    SignedImageQA,
    SignedObserverHeartbeat,
    admitted,
    fresh,
    qa_matches,
    reconcile,
)
from workflo_schema.contracts.canonical import canonical_bytes
from workflo_schema.contracts.common import format_utc_ms

from app.core.config import settings
from app.core.rate_limit import check_tenant_rate_limit
from app.db.database import set_tenant_context
from app.db.deployment import (
    DeploymentAction,
    DeploymentDispatch,
    DeploymentEvent,
    DeploymentKey,
    DeploymentNonce,
    DeploymentObserverPresence,
    DeploymentPolicy,
)

TABLES = [model.__tablename__ for model in (
    DeploymentAction, DeploymentDispatch, DeploymentEvent, DeploymentKey, DeploymentNonce,
    DeploymentObserverPresence, DeploymentPolicy,
)]

class Rejected(Exception):
    def __init__(self, status: int, code: str):
        self.status = status
        self.code = code

def now() -> datetime:
    return datetime.now(UTC)

def decode(model, data):
    return model.model_validate_json(canonical_bytes(data))

async def project_context(db: AsyncSession, project: str) -> None:
    if not settings.rls_enabled or db.bind is None or db.bind.dialect.name != "postgresql":
        raise Rejected(503, "ASSURANCE_STORE_UNAVAILABLE")
    protected = await db.scalar(text("""
        SELECT count(*) FROM pg_class c
        WHERE c.relnamespace = to_regnamespace(current_schema())
          AND c.relname::text = ANY(CAST(:tables AS text[]))
          AND c.relforcerowsecurity AND row_security_active(c.oid)
          AND pg_get_userbyid(c.relowner) <> current_user
          AND EXISTS (SELECT 1 FROM pg_policy p WHERE p.polrelid = c.oid
                      AND p.polname = 'm1_project_isolation')
    """), {"tables": TABLES})
    if protected != len(TABLES):
        raise Rejected(503, "ASSURANCE_STORE_UNAVAILABLE")
    await set_tenant_context(db, project)

async def authenticate(db, project, identity, version, role, payload, domain, signature):
    row = await db.get(DeploymentKey, (project, identity, version), with_for_update={"read": True})
    if row is None or row.revoked:
        raise Rejected(401, "INVALID_ASSURANCE_CREDENTIAL")
    enrollment = decode(Enrollment, row.enrollment)
    if enrollment.role != role or not (
        datetime.fromisoformat(enrollment.created_at) <= now() < datetime.fromisoformat(enrollment.expires_at)
    ):
        raise Rejected(401, "INVALID_ASSURANCE_CREDENTIAL")
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(row.public_key_hex)).verify(
            bytes.fromhex(signature), payload.signing_bytes(domain),
        )
    except (InvalidSignature, ValueError):
        raise Rejected(401, "INVALID_ASSURANCE_CREDENTIAL") from None
    return enrollment

async def nonce(db, project, identity, value, expiry):
    await db.execute(delete(DeploymentNonce).where(
        DeploymentNonce.project_id == project, DeploymentNonce.identity_id == identity,
        DeploymentNonce.expires_at <= now(),
    ))
    added = await db.scalar(insert(DeploymentNonce).values(
        project_id=project, identity_id=identity, nonce=value, expires_at=expiry,
    ).on_conflict_do_nothing().returning(DeploymentNonce.nonce))
    if added is None:
        raise Rejected(409, "ASSURANCE_NONCE_REPLAY")

async def event(db, action, kind, data):
    sequence = await db.scalar(select(func.max(DeploymentEvent.sequence)).where(
        DeploymentEvent.project_id == action.project_id, DeploymentEvent.action_id == action.id,
    ))
    db.add(DeploymentEvent(project_id=action.project_id, action_id=action.id,
                           sequence=(sequence or 0) + 1, kind=kind, recorded_at=now(), data=data))

def view(action):
    qa = action.qa_evidence["evidence"] if action.qa_evidence else None
    return {
        "action_id": action.id, "project_id": action.project_id, "phase": action.phase,
        "request": action.request["intent"], "request_digest": action.request_digest,
        "admitted_at": action.admitted_at, "cutoff": action.cutoff,
        "execution": action.execution, "observation": action.observation,
        "decision": action.decision, "receipt": {"status": "unavailable"},
        "image_qa": ({
            "producer_id": qa["producer_id"], "image_digest": qa["image_digest"],
            "suite_digest": qa["suite_digest"], "report_digest": qa["report_digest"],
        } if qa else None),
    }

async def admit(db: AsyncSession, signed: SignedDeploymentIntent, *, request_id: str) -> tuple[dict, bool]:
    intent = signed.intent
    try:
        valid_time = fresh(intent.issued_at, intent.expires_at, now())
    except ValueError:
        valid_time = False
    if not valid_time:
        raise Rejected(401, "INVALID_ASSURANCE_CREDENTIAL")
    await project_context(db, intent.project_id)
    enrollment = await authenticate(db, intent.project_id, intent.agent_id, intent.key_version, "agent",
                                    intent, INTENT_DOMAIN, signed.signature)
    row = await db.get(DeploymentPolicy, (intent.project_id, intent.contract_id, intent.contract_version),
                       with_for_update={"read": True})
    if row is None or row.revoked or intent.contract_id not in enrollment.contract_ids:
        raise Rejected(403, "ASSURANCE_DENIED")
    contract = decode(DeploymentContract, row.body)
    if not admitted(intent, contract):
        raise Rejected(403, "ASSURANCE_DENIED")
    allowed, _ = check_tenant_rate_limit(intent.project_id, "assurance.actions")
    if not allowed:
        raise Rejected(429, "ASSURANCE_RATE_LIMIT")

    await db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                     {"key": f"workflo-deployment:{intent.project_id}:{intent.idempotency_key}"})
    timestamp = now()
    if not fresh(intent.issued_at, intent.expires_at, timestamp):
        raise Rejected(401, "INVALID_ASSURANCE_CREDENTIAL")
    digest = intent.digest()
    existing = await db.scalar(select(DeploymentAction).where(
        DeploymentAction.project_id == intent.project_id,
        DeploymentAction.idempotency_key == intent.idempotency_key,
    ))
    if existing is not None:
        if existing.request_digest != digest:
            raise Rejected(409, "ASSURANCE_IDEMPOTENCY_CONFLICT")
        return view(existing), True

    await nonce(db, intent.project_id, intent.agent_id, intent.nonce, datetime.fromisoformat(intent.expires_at))
    action = DeploymentAction(
        project_id=intent.project_id, id=f"act_{uuid4().hex}",
        idempotency_key=intent.idempotency_key, request_digest=digest, request=signed.model_dump(mode="json"),
        contract=contract.model_dump(mode="json"), phase="queued",
        admitted_at=timestamp, cutoff=timestamp + timedelta(seconds=contract.observation_seconds),
    )
    db.add(action)
    await db.flush()
    db.add(DeploymentDispatch(project_id=action.project_id, action_id=action.id, state="pending"))
    await event(db, action, "admitted", {"agent_id": intent.agent_id, "contract_digest": contract.digest(),
                                         "request_id": request_id})
    response = view(action)
    await db.commit()
    return response, False

def scopes(action):
    return decode(DeploymentContract, action.contract), decode(SignedDeploymentIntent, action.request).intent


async def observer_heartbeat(db: AsyncSession, signed: SignedObserverHeartbeat) -> None:
    heartbeat = signed.heartbeat
    timestamp = now()
    try:
        valid = fresh(heartbeat.issued_at, heartbeat.expires_at, timestamp)
    except ValueError:
        valid = False
    if not valid:
        raise Rejected(401, "INVALID_ASSURANCE_CREDENTIAL")
    await project_context(db, heartbeat.project_id)
    enrollment = await authenticate(db, heartbeat.project_id, heartbeat.observer_id, heartbeat.key_version,
                                    "observer", heartbeat, HEARTBEAT_DOMAIN, signed.signature)
    row = await db.get(DeploymentPolicy, (heartbeat.project_id, heartbeat.contract_id, heartbeat.contract_version),
                       with_for_update={"read": True})
    if row is None or row.revoked or heartbeat.contract_id not in enrollment.contract_ids:
        raise Rejected(403, "ASSURANCE_DENIED")
    contract = decode(DeploymentContract, row.body)
    if (contract.target != heartbeat.target or contract.digest() != heartbeat.contract_digest
            or contract.observer_id != heartbeat.observer_id):
        raise Rejected(403, "ASSURANCE_DENIED")
    await nonce(db, heartbeat.project_id, heartbeat.observer_id, heartbeat.nonce,
                datetime.fromisoformat(heartbeat.expires_at))
    statement = insert(DeploymentObserverPresence).values(
        project_id=heartbeat.project_id, contract_digest=heartbeat.contract_digest,
        observer_id=heartbeat.observer_id, last_seen_at=timestamp,
    )
    await db.execute(statement.on_conflict_do_update(
        index_elements=["project_id", "contract_digest", "observer_id"],
        set_={"last_seen_at": func.greatest(DeploymentObserverPresence.last_seen_at, timestamp)},
    ))
    await db.commit()


async def observer_status(db, action):
    contract, _ = scopes(action)
    presence = await db.get(DeploymentObserverPresence, (action.project_id, contract.digest(), contract.observer_id))
    if presence is None:
        return {"state": "unknown", "last_seen_at": None}
    elapsed = now() - presence.last_seen_at
    return {"state": "stale" if elapsed > timedelta(seconds=30) else "reachable",
            "last_seen_at": presence.last_seen_at}


def evidence_for(action):
    if (action.phase != "reconciled" or not action.decision or action.decision["result"] != "consistent"
            or action.observation_received_at is None):
        raise Rejected(409, "DEPLOYMENT_EVIDENCE_NOT_READY")
    return decode(DeploymentEvidence, {
        "action_id": action.id, "contract": action.contract, "request": action.request,
        "observation": action.observation, "admitted_at": format_utc_ms(action.admitted_at),
        "completed_at": action.execution["completed_at"],
        "received_at": format_utc_ms(action.observation_received_at), "decision": action.decision,
        "qa_evidence": action.qa_evidence,
        "qa_received_at": format_utc_ms(action.qa_received_at) if action.qa_received_at else None,
    })

async def finalize_at_cutoff(db, action):
    if action.phase != "awaiting_observation" or now() < action.cutoff:
        return
    contract, intent = scopes(action)
    signed = decode(SignedDeploymentObservation, action.observation) if action.observation else None
    decision = reconcile(contract, intent, signed.observation if signed else None, cutoff_reached=True,
                         qa_verified=action.qa_evidence is not None)
    action.phase = "reconciled"
    action.decision = decision.model_dump(mode="json")
    await event(db, action, "reconciled", action.decision)

async def ingest(db: AsyncSession, signed: SignedDeploymentObservation):
    observation = signed.observation
    await project_context(db, observation.project_id)
    enrollment = await authenticate(db, observation.project_id, observation.observer_id, observation.key_version,
                                    "observer", observation, OBSERVATION_DOMAIN, signed.signature)
    action = await db.get(DeploymentAction, (observation.project_id, observation.action_id), with_for_update=True)
    if action is None:
        raise Rejected(404, "ACTION_NOT_FOUND")
    contract, intent = scopes(action)
    if (contract.contract_id not in enrollment.contract_ids or observation.observer_id != contract.observer_id
            or observation.target != contract.target):
        raise Rejected(403, "ASSURANCE_DENIED")
    if action.observation == signed.model_dump(mode="json"):
        return view(action)
    timestamp = now()
    try:
        observed = datetime.fromisoformat(observation.observed_at)
    except ValueError:
        raise Rejected(422, "INVALID_OBSERVATION_TIME") from None
    if action.phase != "awaiting_observation" or timestamp >= action.cutoff:
        raise Rejected(409, "OBSERVATION_WINDOW_CLOSED")
    completed = datetime.fromisoformat(action.execution["completed_at"])
    if not max(completed, timestamp - timedelta(seconds=60)) <= observed <= min(
        timestamp + timedelta(seconds=5), action.cutoff,
    ) or (action.observed_at is not None and observed <= action.observed_at):
        raise Rejected(422, "INVALID_OBSERVATION_TIME")
    await nonce(db, observation.project_id, observation.observer_id, observation.nonce, action.cutoff)
    action.observation = signed.model_dump(mode="json")
    action.observed_at = observed
    action.observation_received_at = timestamp
    await event(db, action, "observed", {"digest": observation.digest(), "received_at": timestamp.isoformat()})
    await reconcile_open_action(db, action, contract, intent, observation)
    response = view(action)
    await db.commit()
    return response


async def reconcile_open_action(db, action, contract, intent, observation):
    decision = reconcile(contract, intent, observation, cutoff_reached=False,
                         qa_verified=action.qa_evidence is not None)
    action.decision = decision.model_dump(mode="json")
    if decision.result == "consistent":
        action.phase = "reconciled"
        await event(db, action, "reconciled", action.decision)


async def ingest_qa(db: AsyncSession, signed: SignedImageQA):
    qa = signed.evidence
    await project_context(db, qa.project_id)
    enrollment = await authenticate(db, qa.project_id, qa.producer_id, qa.key_version,
                                    "qa_producer", qa, QA_DOMAIN, signed.signature)
    action = await db.get(DeploymentAction, (qa.project_id, qa.action_id), with_for_update=True)
    if action is None:
        raise Rejected(404, "ACTION_NOT_FOUND")
    contract, intent = scopes(action)
    if contract.contract_id not in enrollment.contract_ids or not qa_matches(qa, action.id, intent, contract):
        raise Rejected(403, "QA_EVIDENCE_SCOPE_MISMATCH")
    packet = signed.model_dump(mode="json")
    if action.qa_evidence == packet:
        return view(action)
    timestamp = now()
    if action.qa_evidence is not None or action.phase not in {"queued", "executing", "awaiting_observation"} or timestamp >= action.cutoff:
        raise Rejected(409, "QA_EVIDENCE_WINDOW_CLOSED")
    try:
        start, finish = datetime.fromisoformat(qa.started_at), datetime.fromisoformat(qa.finished_at)
    except ValueError:
        raise Rejected(422, "INVALID_QA_TIME") from None
    if not max(action.admitted_at, datetime.fromisoformat(enrollment.created_at)) <= start <= finish <= timestamp:
        raise Rejected(422, "INVALID_QA_TIME")
    action.qa_evidence = packet
    action.qa_received_at = timestamp
    await event(db, action, "image_qa_verified", {"evidence_digest": qa.digest()})
    if action.phase == "awaiting_observation":
        observation = decode(SignedDeploymentObservation, action.observation).observation if action.observation else None
        await reconcile_open_action(db, action, contract, intent, observation)
    response = view(action)
    await db.commit()
    return response
