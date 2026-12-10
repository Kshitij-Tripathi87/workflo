"""FastAPI router for the Deployment Assurance vertical slice (D-AUTH-1).

Endpoints:
- POST /assurance/agents         -> register an agent identity
- POST /assurance/contracts      -> create/approve a contract
- POST /assurance/actions        -> submit an agent action (admission)
- POST /assurance/actions/{id}/observations -> record an observation
- POST /assurance/actions/{id}/reconcile    -> run reconciliation
- GET  /assurance/actions/{id}/receipt     -> obtain signed receipt
- GET  /assurance/actions/{id}/receipt/public-key -> pubkey for offline verif.

All endpoints require API key authentication using the existing
require_api_key dependency (from app.core.security). The key's project_id
is used as the tenant context.

IMPLEMENTED_UNVERIFIED until CI passes.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import require_api_key
from app.db.database import get_db
from app.db.models import ApiKey, ActionContract, Action
from app.services.agent_identity_service import (
    register_agent,
    revoke_agent,
    get_active_agent_by_key_id,
)
from app.services.action_service import admit_action, canonical_json
from app.services.reconciliation_service import (
    record_observation,
    list_observations,
    evaluate,
    record_decision,
    RULE_VERSION,
)
from app.services.signer_service import (
    sign_receipt,
    receipt_to_dict,
    public_key_b64,
    get_project_key,
)

router = APIRouter(prefix="/assurance", tags=["assurance"])


class RegisterAgentRequest(BaseModel):
    name: str
    public_key_b64: str
    scopes: list[str]
    expires_at: str | None = None  # ISO8601


class CreateContractRequest(BaseModel):
    name: str
    agent_key_id: str
    allowed_operations: list[str]
    target_scope: dict
    require_qa_evidence: bool = False


class AdmitActionRequest(BaseModel):
    agent_key_id: str
    operation: str
    target_scope: dict
    params: dict
    signature_b64: str
    nonce: str
    timestamp: str


class RecordObservationRequest(BaseModel):
    observer_id: str
    payload: dict


def _iso_to_dt(value: str) -> datetime:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(400, "Invalid ISO8601 datetime")


@router.post("/agents", status_code=201)
async def post_agent(
    req: RegisterAgentRequest,
    db: AsyncSession = Depends(get_db),
    api_key: ApiKey = Depends(require_api_key),
):
    """Register a new agent identity for the caller's project."""
    expires_dt = _iso_to_dt(req.expires_at) if req.expires_at else None
    try:
        agent = await register_agent(
            db,
            project_id=api_key.project_id,
            name=req.name,
            public_key_b64=req.public_key_b64,
            scopes=req.scopes,
            expires_at=expires_dt,
        )
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"agent_id": agent.id, "key_id": agent.key_id, "status": "active"}


@router.delete("/agents/{agent_id}")
async def delete_agent(
    agent_id: str,
    db: AsyncSession = Depends(get_db),
    api_key: ApiKey = Depends(require_api_key),
):
    """Revoke an agent identity (project-scoped)."""
    agent = await revoke_agent(db, api_key.project_id, agent_id)
    if agent is None:
        raise HTTPException(404, "Agent not found in this project")
    return {"status": "revoked", "agent_id": agent.id}


@router.post("/contracts", status_code=201)
async def post_contract(
    req: CreateContractRequest,
    db: AsyncSession = Depends(get_db),
    api_key: ApiKey = Depends(require_api_key),
):
    """Create an APPROVED action contract for the caller's project."""
    agent = await get_active_agent_by_key_id(db, api_key.project_id, req.agent_key_id)
    if agent is None:
        raise HTTPException(404, "Agent not found or inactive")
    contract = ActionContract(
        id=str(uuid.uuid4()),
        project_id=api_key.project_id,
        name=req.name,
        version=1,
        agent_identity_id=agent.id,
        allowed_operations=list(req.allowed_operations),
        target_scope=dict(req.target_scope),
        require_qa_evidence=req.require_qa_evidence,
        contract_digest="",
        status="approved",
    )
    digest_fields = {
        "project_id": contract.project_id,
        "name": contract.name,
        "version": contract.version,
        "agent_identity_id": contract.agent_identity_id,
        "allowed_operations": contract.allowed_operations,
        "target_scope": contract.target_scope,
        "require_qa_evidence": contract.require_qa_evidence,
        "status": contract.status,
    }
    contract.contract_digest = hashlib.sha256(
        canonical_json(digest_fields).encode("utf-8")
    ).hexdigest()
    db.add(contract)
    await db.commit()
    await db.refresh(contract)
    return {"contract_id": contract.id, "contract_digest": contract.contract_digest}


@router.post("/actions", status_code=200)
async def post_action(
    req: AdmitActionRequest,
    db: AsyncSession = Depends(get_db),
    api_key: ApiKey = Depends(require_api_key),
):
    """Submit an agent action for admission. Rejections return 200 with
    status='rejected' and the truthful admission_reason (denials are
    outcomes, not transport errors)."""
    action, reason = await admit_action(
        db,
        project_id=api_key.project_id,
        agent_key_id=req.agent_key_id,
        operation=req.operation,
        target_scope=req.target_scope,
        params=req.params,
        signature_b64=req.signature_b64,
        nonce=req.nonce,
        timestamp=req.timestamp,
    )
    return {
        "action_id": action.id,
        "status": action.status,
        "admission_reason": reason,
    }


@router.post("/actions/{action_id}/observations", status_code=201)
async def post_observation(
    action_id: str,
    req: RecordObservationRequest,
    db: AsyncSession = Depends(get_db),
    api_key: ApiKey = Depends(require_api_key),
):
    """Record one observation for an admitted action."""
    action = await db.get(Action, action_id)
    if action is None or action.project_id != api_key.project_id:
        raise HTTPException(404, "Action not found in project")
    if action.status not in ("admitted", "executing"):
        raise HTTPException(
            400, f"action status is {action.status}; observations only for admitted/executing"
        )
    obs = await record_observation(db, action_id, req.observer_id, req.payload)
    return {"observation_id": obs.id, "payload_digest": obs.payload_digest}


@router.post("/actions/{action_id}/reconcile", status_code=200)
async def post_reconcile(
    action_id: str,
    db: AsyncSession = Depends(get_db),
    api_key: ApiKey = Depends(require_api_key),
):
    """Run the deterministic reconciliation rule and record the decision."""
    action = await db.get(Action, action_id)
    if action is None or action.project_id != api_key.project_id:
        raise HTTPException(404, "Action not found in project")
    if action.status not in ("admitted", "executing"):
        raise HTTPException(400, f"action status is {action.status}; not reconcilable")
    contract = (
        await db.get(ActionContract, action.contract_id) if action.contract_id else None
    )
    if contract is None:
        raise HTTPException(400, "action has no linked contract")
    observations = await list_observations(db, action_id)
    contract_dict = {
        "image_digest": (contract.target_scope or {}).get("image_digest"),
    }
    action_dict = {
        "intended_generation": (action.target_scope or {}).get("generation"),
    }
    result = evaluate(
        RULE_VERSION,
        contract_dict,
        action_dict,
        [obs.payload for obs in observations],
        datetime.now(timezone.utc).replace(tzinfo=None),
    )
    updated = await record_decision(db, action_id, result)
    return {
        "verdict": result.verdict,
        "reason": result.reason,
        "observation_count": result.observation_count,
        "action_status": updated.status,
    }


@router.get("/actions/{action_id}/receipt")
async def get_receipt(
    action_id: str,
    db: AsyncSession = Depends(get_db),
    api_key: ApiKey = Depends(require_api_key),
):
    """Sign (once) and return the action's receipt. 409 when the action
    has no recorded decision yet."""
    action = await db.get(Action, action_id)
    if action is None or action.project_id != api_key.project_id:
        raise HTTPException(404, "Action not found in project")
    if action.status not in ("succeeded", "failed"):
        raise HTTPException(409, "action has no recorded decision; nothing to sign")
    try:
        _, receipt_dict = await sign_receipt(db, api_key.project_id, action_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return receipt_dict


@router.get("/actions/{action_id}/receipt/public-key")
async def get_receipt_public_key(
    action_id: str,
    db: AsyncSession = Depends(get_db),
    api_key: ApiKey = Depends(require_api_key),
):
    """Return the project signer's public key for offline verification
    (dev/demo: derived from the dev-stored key; production publishes the
    Vault/HSM public key)."""
    action = await db.get(Action, action_id)
    if action is None or action.project_id != api_key.project_id:
        raise HTTPException(404, "Action not found in project")
    key = await get_project_key(db, api_key.project_id)
    if key is None:
        raise HTTPException(404, "no signer key configured for project")
    return {
        "public_key_b64": public_key_b64(key),
        "key_id": f"dev-{key.key_version}",
    }
