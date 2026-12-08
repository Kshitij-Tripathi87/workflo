"""Deployment assurance routes on the existing v2 API."""
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Annotated

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from fastapi import APIRouter, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sandbox_isolation.deployment_receipt import DeploymentTrust, verify_packet
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from workflo_schema.contracts.assurance import (
    ACTION_PATH,
    HEARTBEAT_PATH,
    OBSERVATION_PATH,
    QA_PATH,
    DeploymentContract,
    DeploymentReceipt,
    Enrollment,
    Id,
    SignedDeploymentIntent,
    SignedDeploymentObservation,
    SignedImageQA,
    SignedObserverHeartbeat,
    Version,
)
from workflo_schema.m1_files import read_regular

from app.api.v2_authorization import (
    Database,
    EvidenceReader,
    Principal,
    RunReader,
    bounded_body,
    require,
)
from app.core.config import settings
from app.core.rate_limit import check_credential_rate_limit
from app.db.deployment import (
    DeploymentAction,
    DeploymentDispatch,
    DeploymentEvent,
    DeploymentKey,
    DeploymentPolicy,
)
from app.db.models import AuditEvent
from app.services import deployment_assurance as service
from app.services.audit_service import record_event
from app.services.native_oauth import DEPLOYMENT_OPERATOR_SCOPE

router = APIRouter()
DeploymentOperator = Annotated[Principal, require(DEPLOYMENT_OPERATOR_SCOPE, operator=True)]

async def error_response(request: Request, exc: service.Rejected):
    return JSONResponse(status_code=exc.status, content={"error": {
        "code": exc.code, "correlation_id": request.state.request_id,
        "retryable": exc.status in {429, 503},
    }})

async def body(request, model):
    allowed, _ = check_credential_rate_limit(request.client.host if request.client else "unknown", "assurance")
    if not allowed:
        raise service.Rejected(429, "ASSURANCE_RATE_LIMIT")
    try:
        raw = await bounded_body(request)
        json.loads(raw, object_pairs_hook=unique_fields)
        return model.model_validate_json(raw)
    except (ValidationError, ValueError, RecursionError):
        raise service.Rejected(422, "INVALID_ASSURANCE_BODY") from None

def unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON key")
    return result

async def create_configuration(db, principal, model, resource_id, values):
    project = principal.project.id
    await service.project_context(db, project)
    created = await db.scalar(insert(model).values(
        project_id=project, **values,
    ).on_conflict_do_nothing().returning(model.project_id))
    if created is None:
        raise service.Rejected(409, "ASSURANCE_CONFIGURATION_EXISTS")
    db.add(AuditEvent(actor_type="user", actor_id=principal.user.id, organization_id=principal.project.org_id,
                      project_id=project, action="assurance.configuration.created", resource_type=model.__tablename__,
                      resource_id=resource_id, outcome="success"))
    await db.commit()

@router.put("/v2/assurance/keys/{identity}/{version}", status_code=201)
async def enroll(identity: Id, version: Version, request: Request, principal: DeploymentOperator, db: Database):
    enrollment = await body(request, Enrollment)
    timestamp = service.now()
    try:
        valid = datetime.fromisoformat(enrollment.created_at) <= timestamp < datetime.fromisoformat(enrollment.expires_at)
    except ValueError:
        valid = False
    if identity != enrollment.identity_id or version != enrollment.key_version or not valid:
        raise service.Rejected(422, "INVALID_ASSURANCE_ENROLLMENT")
    await create_configuration(db, principal, DeploymentKey, identity, {
        "identity_id": identity, "version": version, "public_key_hex": enrollment.public_key_hex,
        "enrollment": enrollment.model_dump(mode="json"),
    })
    return {"identity_id": identity, "key_version": version}

@router.put("/v2/assurance/contracts/{contract_id}/{version}", status_code=201)
async def define_contract(contract_id: Id, version: Version, request: Request, principal: DeploymentOperator, db: Database):
    contract = await body(request, DeploymentContract)
    if contract_id != contract.contract_id or version != contract.version:
        raise service.Rejected(422, "INVALID_ASSURANCE_CONTRACT")
    await create_configuration(db, principal, DeploymentPolicy, contract_id, {
        "contract_id": contract_id, "version": version, "body": contract.model_dump(mode="json"),
    })
    return {"contract_digest": contract.digest()}

@router.get("/v2/assurance/contracts/{contract_id}/{version}")
async def get_contract(contract_id: Id, version: Version, principal: RunReader, db: Database):
    project = principal.project.id
    await service.project_context(db, project)
    row = await db.get(DeploymentPolicy, (project, contract_id, version))
    if row is None:
        raise service.Rejected(404, "ASSURANCE_CONFIGURATION_NOT_FOUND")
    return {"contract": row.body, "active": not row.revoked}

@router.delete("/v2/assurance/{kind}/{identity}/{version}", status_code=204)
async def revoke(kind: str, identity: Id, version: Version, principal: DeploymentOperator, db: Database):
    model = {"keys": DeploymentKey, "contracts": DeploymentPolicy}.get(kind)
    if model is None:
        raise service.Rejected(404, "ASSURANCE_CONFIGURATION_NOT_FOUND")
    project = principal.project.id
    await service.project_context(db, project)
    row = await db.get(model, (project, identity, version), with_for_update=True)
    if row is None:
        raise service.Rejected(404, "ASSURANCE_CONFIGURATION_NOT_FOUND")
    if not row.revoked:
        row.revoked = True
        db.add(AuditEvent(actor_type="user", actor_id=principal.user.id, organization_id=principal.project.org_id,
                          project_id=project, action="assurance.configuration.revoked",
                          resource_type=model.__tablename__, resource_id=identity, outcome="success"))
    await db.commit()

@router.post(ACTION_PATH, status_code=201)
async def submit(request: Request, db: Database):
    signed = await body(request, SignedDeploymentIntent)
    request_id = request.state.request_id
    try:
        result, replayed = await service.admit(db, signed, request_id=request_id)
    except service.Rejected as exc:
        if exc.status in {403, 409}:
            await db.rollback()
            await record_event(action="assurance.admission", outcome="denied", actor_type="agent",
                               project_id=signed.intent.project_id, request_id=request_id,
                               detail={"agent_id": signed.intent.agent_id, "code": exc.code})
        raise
    return JSONResponse(jsonable_encoder(result), status_code=200 if replayed else 201)

@router.post(OBSERVATION_PATH)
async def record_observation(request: Request, db: Database):
    return await service.ingest(db, await body(request, SignedDeploymentObservation))


@router.post(QA_PATH)
async def record_image_qa(request: Request, db: Database):
    return await service.ingest_qa(db, await body(request, SignedImageQA))


@router.post(HEARTBEAT_PATH, status_code=204)
async def heartbeat(request: Request, db: Database):
    await service.observer_heartbeat(db, await body(request, SignedObserverHeartbeat))

@router.get(ACTION_PATH + "/{action_id}")
async def get_action(action_id: Id, principal: RunReader, db: Database, after: int = 0):
    project = principal.project.id
    await service.project_context(db, project)
    action = await db.get(DeploymentAction, (project, action_id))
    if action is None:
        raise service.Rejected(404, "ACTION_NOT_FOUND")
    events = await db.scalars(select(DeploymentEvent).where(
        DeploymentEvent.project_id == project, DeploymentEvent.action_id == action_id,
        DeploymentEvent.sequence > after,
    ).order_by(DeploymentEvent.sequence).limit(100))
    return {**service.view(action), "observer": await service.observer_status(db, action), "events": [
        {"sequence": item.sequence, "kind": item.kind, "at": item.recorded_at, "data": item.data}
        for item in events
    ]}

@router.delete(ACTION_PATH + "/{action_id}", status_code=204)
async def cancel(action_id: Id, principal: DeploymentOperator, db: Database):
    project = principal.project.id
    await service.project_context(db, project)
    action = await db.get(DeploymentAction, (project, action_id), with_for_update=True)
    if action is None:
        raise service.Rejected(404, "ACTION_NOT_FOUND")
    if action.phase == "cancelled":
        return
    if action.phase != "queued":
        raise service.Rejected(409, "ACTION_ALREADY_DISPATCHED")
    dispatch = await db.get(DeploymentDispatch, (project, action_id), with_for_update=True)
    action.phase = "cancelled"
    dispatch.state = "done"
    await service.event(db, action, "cancelled", {"operator_id": principal.user.id})
    await db.commit()


@router.get(ACTION_PATH + "/{action_id}/signing-evidence")
async def signing_evidence(action_id: Id, principal: EvidenceReader, db: Database):
    project = principal.project.id
    await service.project_context(db, project)
    action = await db.get(DeploymentAction, (project, action_id))
    if action is None:
        raise service.Rejected(404, "ACTION_NOT_FOUND")
    return service.evidence_for(action)


@router.get(ACTION_PATH + "/{action_id}/receipt")
async def get_receipt(action_id: Id, principal: EvidenceReader, db: Database):
    project = principal.project.id
    await service.project_context(db, project)
    action = await db.get(DeploymentAction, (project, action_id))
    if action is None or not re.fullmatch(r"act_[a-f0-9]{32}", action_id):
        raise service.Rejected(404, "ACTION_NOT_FOUND")
    paths = [Path(value) for value in (settings.deployment_receipt_dir, settings.deployment_receipt_trust_path,
                                       settings.deployment_receipt_public_key_path)]
    if not all(path.is_absolute() for path in paths):
        raise service.Rejected(404, "DEPLOYMENT_RECEIPT_NOT_PUBLISHED")
    directory, trust_path, key_path = paths
    try:
        packet = read_regular(directory / f"{action_id}.json", 65536)
    except FileNotFoundError:
        raise service.Rejected(404, "DEPLOYMENT_RECEIPT_NOT_PUBLISHED") from None
    except (OSError, ValueError):
        raise service.Rejected(503, "DEPLOYMENT_RECEIPT_UNAVAILABLE") from None
    evidence = service.evidence_for(action)
    try:
        trust = DeploymentTrust.model_validate_json(read_regular(trust_path, 65536))
        key = load_pem_public_key(read_regular(key_path, 16384))
        if not isinstance(key, Ed25519PublicKey):
            raise TypeError("expected Ed25519 receipt key")
        receipt = DeploymentReceipt.model_validate_json(packet)
        verify_packet(receipt, evidence, trust, key)
    except (OSError, ValueError, TypeError, InvalidSignature):
        raise service.Rejected(503, "DEPLOYMENT_RECEIPT_UNAVAILABLE") from None
    return receipt
