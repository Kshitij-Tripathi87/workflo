"""Agent identity registration and revocation (D-AUTH-1 slice).

An agent identity is a project-scoped Ed25519 keypair registration: the
agent keeps the private key, the control plane stores only the base64
public key (must decode to exactly 32 raw bytes). Revocation is checked
at admission time by the action gate, so a revoked key stops admitting
immediately.

IMPLEMENTED_UNVERIFIED until CI accepts it (demo slice, honest label).
"""

from __future__ import annotations

import base64
import binascii
import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AgentIdentity


def generate_key_id(agent_name: str) -> str:
    """Deterministic-shaped, unique key id: name + short uuid."""
    return f"{agent_name}-{uuid.uuid4().hex[:12]}"


def validate_public_key_b64(public_key_b64: str) -> bytes:
    """Decode and validate a base64 Ed25519 public key (exactly 32 bytes).

    Raises ValueError with a truthful message on any failure.
    """
    try:
        raw = base64.b64decode(public_key_b64, validate=True)
    except (binascii.Error, ValueError) as e:
        raise ValueError(f"public key is not valid base64: {e}") from e
    if len(raw) != 32:
        raise ValueError(
            f"Ed25519 public key must be 32 raw bytes, got {len(raw)}"
        )
    return raw


async def register_agent(
    db: AsyncSession,
    project_id: str,
    name: str,
    public_key_b64: str,
    scopes: list[str],
    expires_at: datetime | None = None,
) -> AgentIdentity:
    """Register a new agent identity. Validates the key shape and rejects
    empty scope lists (an agent with no scopes is a misconfiguration,
    not a valid identity)."""
    if not name or not name.strip():
        raise ValueError("agent name is required")
    validate_public_key_b64(public_key_b64)
    if not scopes:
        raise ValueError("agent must have at least one scope")

    agent = AgentIdentity(
        id=str(uuid.uuid4()),
        project_id=project_id,
        name=name.strip(),
        key_id=generate_key_id(name.strip()),
        public_key_ed25519=public_key_b64,
        scopes=list(scopes),
        status="active",
        expires_at=expires_at,
    )
    db.add(agent)
    await db.commit()
    await db.refresh(agent)
    return agent


async def revoke_agent(
    db: AsyncSession, project_id: str, agent_id: str
) -> AgentIdentity | None:
    """Revoke an agent identity. Project-scoped: an agent belonging to a
    different project is not found (returns None), never revoked."""
    agent = await db.get(AgentIdentity, agent_id)
    if agent is None or agent.project_id != project_id:
        return None
    agent.status = "revoked"
    await db.commit()
    await db.refresh(agent)
    return agent


async def get_active_agent_by_key_id(
    db: AsyncSession, project_id: str, key_id: str
) -> AgentIdentity | None:
    """Look up an active agent identity by project + key_id."""
    stmt = select(AgentIdentity).where(
        AgentIdentity.project_id == project_id,
        AgentIdentity.key_id == key_id,
    )
    agent = (await db.execute(stmt)).scalars().first()
    if agent is None or agent.status != "active":
        return None
    return agent
