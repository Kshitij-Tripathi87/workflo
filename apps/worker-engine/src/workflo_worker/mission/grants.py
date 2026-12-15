"""Short-lived, least-privilege capability grants for Day 3.

Grants are minted server-side and validated at the point of every tool
invocation, immediately before any side effect. The agent cannot mint,
alter, widen, refresh or sign its own grant. An unsigned grant is only
acceptable in the explicitly tagged local development mode; any strict or
production path must reject it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

from workflo_schema.contracts.agentic import (
    AgentBudgetV1,
    AgentCapabilityGrantV1,
    AgentFilesystemAccess,
    AgentFilesystemGrantV1,
    AgentFilesystemRoot,
)
from workflo_schema.contracts.canonical import digest_of
from workflo_schema.contracts.common import SCHEMA_VERSION, format_utc_ms, utc_now_ms

from workflo_worker.mission.budget import BudgetManager

LOCAL_UNSIGNED_MODE = "LOCAL_DEVELOPMENT_UNSIGNED"
NETWORK_POLICY_DIGEST = digest_of(
    {"network": "none", "egress": "loopback-control-plane-only"}
)
REQUIRED_FILESYSTEM_SCOPE = (
    AgentFilesystemRoot.WORKSPACE,
    AgentFilesystemAccess.READ,
)

# Process-local replay guard: a grant nonce is accepted once per process.
_MAX_TRACKED_NONCES = 4096
_SEEN_NONCES: set[str] = set()


def reset_replay_guard() -> None:
    _SEEN_NONCES.clear()


class GrantError(Exception):
    """A capability grant does not authorize the requested action."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


@dataclass(frozen=True)
class ExecutionBinding:
    """The exact execution context a grant must match, field by field."""

    organization_id: str
    project_id: str
    run_id: str
    attempt_id: str
    sandbox_id: str
    task_id: str
    agent_id: str
    profile_digest: str
    policy_digest: str
    tool_registry_digest: str


def _parse(timestamp: str) -> datetime:
    return datetime.fromisoformat(timestamp.replace("Z", "+00:00"))


def issue_grant(
    *,
    grant_id: str,
    binding: ExecutionBinding,
    budget: AgentBudgetV1,
    tool_ids: tuple[str, ...],
    nonce: str,
    issued_at: str,
    expires_at: str,
    mode: str,
) -> AgentCapabilityGrantV1:
    if mode != LOCAL_UNSIGNED_MODE:
        raise GrantError("SIGNED_GRANT_REQUIRED", "no signing key in the local profile")
    grant = AgentCapabilityGrantV1(
        schema_version=SCHEMA_VERSION,
        grant_id=grant_id,
        organization_id=binding.organization_id,
        project_id=binding.project_id,
        run_id=binding.run_id,
        attempt_id=binding.attempt_id,
        sandbox_id=binding.sandbox_id,
        task_id=binding.task_id,
        agent_id=binding.agent_id,
        profile_digest=binding.profile_digest,
        policy_digest=binding.policy_digest,
        tool_registry_digest=binding.tool_registry_digest,
        tool_ids=tool_ids,
        filesystem_grants=(
            AgentFilesystemGrantV1(
                root=AgentFilesystemRoot.WORKSPACE,
                access=AgentFilesystemAccess.READ,
            ),
        ),
        network_policy_digest=NETWORK_POLICY_DIGEST,
        budget=budget,
        nonce=nonce,
        issued_at=issued_at,
        expires_at=expires_at,
        signature=None,
    )
    grant.digest()  # validate the canonical digest is computable
    return grant


class GrantAuthority:
    """Validates exactly one active grant for one execution context."""

    def __init__(
        self,
        grant: AgentCapabilityGrantV1,
        binding: ExecutionBinding,
        *,
        mode: str,
        expected_digest: str,
        clock: Callable[[], datetime] = lambda: datetime.now(tz=timezone.utc),
    ):
        self.grant = grant
        self.binding = binding
        self.mode = mode
        self.expected_digest = expected_digest
        self._clock = clock
        if grant.nonce in _SEEN_NONCES:
            raise GrantError("GRANT_REPLAYED", "grant nonce already used")
        if len(_SEEN_NONCES) >= _MAX_TRACKED_NONCES:
            _SEEN_NONCES.clear()
        _SEEN_NONCES.add(grant.nonce)

    def _expected_digest(self) -> str:
        return self.expected_digest

    def authorize(self, tool_id: str, budget: BudgetManager) -> AgentCapabilityGrantV1:
        grant = self.grant
        if grant.signature is None and self.mode != LOCAL_UNSIGNED_MODE:
            raise GrantError(
                "SIGNED_GRANT_REQUIRED", "unsigned grant outside local development"
            )
        if grant.signature is not None:
            # Day 3 never mints signed grants; accepting an unchecked one
            # would imply verification that did not happen.
            raise GrantError("SIGNATURE_UNVERIFIABLE", "no verifier in the local profile")
        if (
            grant.organization_id != self.binding.organization_id
            or grant.project_id != self.binding.project_id
            or grant.run_id != self.binding.run_id
            or grant.attempt_id != self.binding.attempt_id
            or grant.sandbox_id != self.binding.sandbox_id
            or grant.task_id != self.binding.task_id
            or grant.agent_id != self.binding.agent_id
            or grant.profile_digest != self.binding.profile_digest
            or grant.policy_digest != self.binding.policy_digest
            or grant.tool_registry_digest != self.binding.tool_registry_digest
        ):
            raise GrantError("GRANT_SCOPE_MISMATCH", "grant does not match execution")
        now = self._clock()
        if now < _parse(grant.issued_at):
            raise GrantError("GRANT_NOT_YET_VALID")
        if now >= _parse(grant.expires_at):
            raise GrantError("GRANT_EXPIRED")
        if tool_id not in grant.tool_ids:
            raise GrantError("TOOL_NOT_GRANTED", tool_id)
        if grant.network_policy_digest != NETWORK_POLICY_DIGEST:
            raise GrantError("NETWORK_POLICY_DENIED")
        scopes = {(item.root, item.access) for item in grant.filesystem_grants}
        if REQUIRED_FILESYSTEM_SCOPE not in scopes:
            raise GrantError("FILESYSTEM_SCOPE_DENIED")
        budget.check_deadline()
        if self._expected_digest() != grant.digest():
            raise GrantError("GRANT_DIGEST_MISMATCH")
        return grant


def new_grant_identity(seed: str) -> tuple[str, str]:
    """Deterministic grant id/nonce pair for one mission task."""
    import uuid

    base = uuid.uuid5(uuid.NAMESPACE_URL, "workflo:grant:" + seed)
    return str(base), str(uuid.uuid5(base, "nonce"))


def grant_window(now_ms: str | None = None, ttl_seconds: int = 120) -> tuple[str, str]:
    from datetime import timedelta

    issued = datetime.fromisoformat((now_ms or utc_now_ms()).replace("Z", "+00:00"))
    return format_utc_ms(issued), format_utc_ms(issued + timedelta(seconds=ttl_seconds))
