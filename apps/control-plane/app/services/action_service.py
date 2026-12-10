"""Action admission gate — deterministic, no LLM (D-AUTH-1 slice).

Every agent operation request goes through :func:`admit_action`. The gate
is strict and fail-closed:

a. the agent identity must exist for the project, be active, not expired
b. the Ed25519 signature over the canonical request string must verify
   against the agent's registered public key
c. an approved ActionContract must cover (agent, operation) and the
   request's target_scope must be a subset of the contract's scope
d. the (agent, nonce) pair must not already exist on a non-rejected
   action (replay rejection; the DB unique constraint backs this up)

On ANY failure the action is persisted with status='rejected' and a
truthful reason — denials are auditable. On success the action is
persisted with status='admitted'.

IMPLEMENTED_UNVERIFIED until CI accepts it (demo slice, honest label).
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Action, ActionContract, AgentIdentity
from app.services.agent_identity_service import get_active_agent_by_key_id


def canonical_json(obj) -> str:
    """Deterministic JSON: sorted keys, compact separators."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def canonical_request_string(
    project_id: str,
    operation: str,
    target_scope: dict,
    params_digest: str,
    nonce: str,
    timestamp: str,
) -> str:
    """The exact string the agent signs — both sides must agree byte for byte."""
    return (
        f"{project_id}|{operation}|{canonical_json(target_scope)}"
        f"|{params_digest}|{nonce}|{timestamp}"
    )


def digest_params(params: dict) -> str:
    return hashlib.sha256(canonical_json(params).encode("utf-8")).hexdigest()


def _scope_subset(requested: dict, allowed: dict) -> bool:
    """Every key in ``requested`` must exist in ``allowed`` with an equal
    value (string-compared). Extra allowed keys are fine; extra requested
    keys are not."""
    for key, value in requested.items():
        if key not in allowed:
            return False
        if str(allowed[key]) != str(value):
            return False
    return True


async def _reject(
    db: AsyncSession,
    project_id: str,
    agent_identity_id: str | None,
    operation: str,
    target_scope: dict,
    params_digest_value: str,
    nonce: str,
    reason: str,
    contract_id: str | None = None,
) -> tuple[Action, str]:
    action = Action(
        id=str(uuid.uuid4()),
        project_id=project_id,
        contract_id=contract_id,
        agent_identity_id=agent_identity_id or "unknown",
        operation=operation,
        target_scope=target_scope,
        params_digest=params_digest_value,
        nonce=nonce,
        status="rejected",
        admission_reason=reason,
    )
    db.add(action)
    await db.commit()
    await db.refresh(action)
    return action, reason


async def admit_action(
    db: AsyncSession,
    project_id: str,
    agent_key_id: str,
    operation: str,
    target_scope: dict,
    params: dict,
    signature_b64: str,
    nonce: str,
    timestamp: str,
) -> tuple[Action, str]:
    """Admit (or reject) one agent action request. Returns (action, reason)."""
    params_digest_value = digest_params(params)

    # a. identity exists for project, active, not expired
    agent = await get_active_agent_by_key_id(db, project_id, agent_key_id)
    if agent is None:
        return await _reject(
            db, project_id, None, operation, target_scope, params_digest_value,
            nonce, "unknown or inactive agent key id",
        )
    if agent.expires_at is not None and agent.expires_at <= datetime.utcnow():
        return await _reject(
            db, project_id, agent.id, operation, target_scope, params_digest_value,
            nonce, "agent identity expired",
        )

    # d. nonce replay rejection (checked before signature so a replayed
    # request cannot burn verification work; the DB constraint backstops).
    stmt = select(Action).where(
        Action.agent_identity_id == agent.id,
        Action.nonce == nonce,
        Action.status != "rejected",
    )
    prior = (await db.execute(stmt)).scalars().first()
    if prior is not None:
        return await _reject(
            db, project_id, agent.id, operation, target_scope, params_digest_value,
            nonce, "nonce replay: an action with this nonce already exists",
        )

    # b. Ed25519 signature verification over the canonical request string
    import base64
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    request_string = canonical_request_string(
        project_id, operation, target_scope, params_digest_value, nonce, timestamp
    )
    try:
        public_key = Ed25519PublicKey.from_public_bytes(
            base64.b64decode(agent.public_key_ed25519)
        )
        public_key.verify(
            base64.b64decode(signature_b64), request_string.encode("utf-8")
        )
    except (InvalidSignature, ValueError, TypeError):
        return await _reject(
            db, project_id, agent.id, operation, target_scope, params_digest_value,
            nonce, "signature verification failed",
        )

    # c. an approved contract must cover (agent, operation) and scope
    stmt = (
        select(ActionContract)
        .where(
            ActionContract.agent_identity_id == agent.id,
            ActionContract.status == "approved",
        )
        .order_by(ActionContract.created_at.desc())
    )
    contracts = (await db.execute(stmt)).scalars().all()
    contract = next(
        (
            c for c in contracts
            if operation in (c.allowed_operations or [])
            and _scope_subset(target_scope, c.target_scope or {})
        ),
        None,
    )
    if contract is None:
        # Distinguish the two denial reasons truthfully.
        op_covered = any(
            operation in (c.allowed_operations or []) for c in contracts
        )
        reason = (
            "operation not allowed by any approved contract"
            if op_covered
            else "no approved contract covers this operation for this agent"
        )
        return await _reject(
            db, project_id, agent.id, operation, target_scope, params_digest_value,
            nonce, reason,
        )

    action = Action(
        id=str(uuid.uuid4()),
        project_id=project_id,
        contract_id=contract.id,
        agent_identity_id=agent.id,
        operation=operation,
        target_scope=target_scope,
        params_digest=params_digest_value,
        nonce=nonce,
        status="admitted",
        admission_reason="approved by contract " + contract.contract_digest,
    )
    db.add(action)
    await db.commit()
    await db.refresh(action)
    return action, action.admission_reason
