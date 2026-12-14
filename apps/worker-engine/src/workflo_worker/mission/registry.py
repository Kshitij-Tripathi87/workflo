"""Workflo-owned built-in agent profile registry for Day 3.

Registration means inclusion in this reviewed, versioned manifest. Agents
cannot register themselves, and no customer-supplied runtime bundle,
plugin, entrypoint, shell tool, or model provider is representable here.
Profile versions are immutable: a change produces a new version (and thus
a new digest).
"""

from __future__ import annotations

from workflo_schema.contracts.agentic import (
    AgentProfileRefV1,
    AgentProfileRegistryV1,
    AgentProfileV1,
    AgentRole,
    AgentToolDefinitionV1,
    AgentToolEffect,
)
from workflo_schema.contracts.canonical import digest_of
from workflo_schema.contracts.common import SCHEMA_VERSION
from workflo_schema.contracts.runspec import RunCreatorV1

PROFILE_ID = "admission-inspector"
PROFILE_VERSION = "1.0.0"
MISSION_TYPE = "admission_consistency_v1"
TASK_TYPE = "admission_consistency_v1"
TOOL_ID = "admission.read"
AGENT_ROLE = AgentRole.INGESTOR

# Deterministic manifest identity: a fixed timestamp keeps registry digests
# reproducible across processes and restarts.
REGISTRY_ID = "workflo-builtin-agent-registry"
REGISTRY_VERSION = "1"
REGISTRY_CREATED_AT = "2026-12-13T00:00:00.000Z"
BUILTIN_CREATOR_ID = "workflo-builtin"

REPORT_FORMAT = "workflo.agent_report.v1"

_OUTPUT_SCHEMA = {
    "format": REPORT_FORMAT,
    "mission_type": MISSION_TYPE,
    "result": "internally_consistent | inconsistent",
    "failure_code": "string|null",
    "checks": "object<bool>",
    "claims": "object<string|null>",
    "limitations": "array<string>",
}

_INPUT_SCHEMA = {
    "projection_format": "workflo.admission.v1",
    "source": "server-produced admission projection",
}

_TOOL_REQUEST_SCHEMA = {
    "tool": TOOL_ID,
    "args": {"lines": "integer 1..1 (fixed)"},
}

_TOOL_RESPONSE_SCHEMA = {
    "lines": "array<string> (bounded)",
    "line_count": "integer",
}


def _tool() -> AgentToolDefinitionV1:
    return AgentToolDefinitionV1(
        tool_id=TOOL_ID,
        version="1",
        request_schema_digest=digest_of(_TOOL_REQUEST_SCHEMA),
        response_schema_digest=digest_of(_TOOL_RESPONSE_SCHEMA),
        effect=AgentToolEffect.READ_ONLY,
        allowed_roles=(AGENT_ROLE,),
        idempotent=True,
        requires_approval=False,
    )


def _profile() -> AgentProfileV1:
    from workflo_schema.contracts.agentic import AgentBudgetV1

    return AgentProfileV1(
        profile_id=PROFILE_ID,
        version=PROFILE_VERSION,
        role=AGENT_ROLE,
        runtime_bundle_digest=digest_of(
            {"package": "workflo-worker", "module": "workflo_worker.mission", "api": "1"}
        ),
        entrypoint="workflo_worker/mission/admission_consistency.py",
        task_types=(TASK_TYPE,),
        input_schema_digest=digest_of(_INPUT_SCHEMA),
        output_schema_digest=digest_of(_OUTPUT_SCHEMA),
        tool_ids=(TOOL_ID,),
        delegatable_roles=(),
        model_profile_id=None,
        model_artifact_digests=(),
        budget=AgentBudgetV1(
            max_tokens=0,
            max_inference_requests=0,
            max_tool_calls=4,
            max_parallel_tasks=1,
            max_elapsed_ms=30_000,
            max_cpu_ms=30_000,
            max_memory_mib=512,
            max_disk_mib=0,
            max_output_bytes=65_536,
            max_log_bytes=16_384,
            max_retries=0,
        ),
        created_by=RunCreatorV1(user_id=BUILTIN_CREATOR_ID, organization_id="org_placeholder"),
        created_at=REGISTRY_CREATED_AT,
    )


def build_builtin_registry(organization_id: str) -> AgentProfileRegistryV1:
    """Materialize the tenant-scoped snapshot of the built-in manifest."""
    profile = _profile().model_copy(
        update={
            "created_by": RunCreatorV1(
                user_id=BUILTIN_CREATOR_ID, organization_id=organization_id
            )
        }
    )
    return AgentProfileRegistryV1(
        schema_version=SCHEMA_VERSION,
        registry_id=REGISTRY_ID,
        organization_id=organization_id,
        version=REGISTRY_VERSION,
        profiles=(profile,),
        tools=(_tool(),),
        revoked_profile_digests=(),
        created_by=RunCreatorV1(
            user_id=BUILTIN_CREATOR_ID, organization_id=organization_id
        ),
        created_at=REGISTRY_CREATED_AT,
    )


def builtin_profile_ref(registry: AgentProfileRegistryV1) -> AgentProfileRefV1:
    return registry.profiles[0].reference()


def require_builtin_profile(
    registry: AgentProfileRegistryV1, task_type: str
) -> AgentProfileV1:
    """Resolve exactly one approved, non-revoked built-in profile."""
    if task_type != TASK_TYPE:
        raise ValueError(f"unsupported task type: {task_type}")
    matches = [
        profile
        for profile in registry.profiles
        if profile.profile_id == PROFILE_ID
        and profile.version == PROFILE_VERSION
        and task_type in profile.task_types
        and profile.digest() not in registry.revoked_profile_digests
    ]
    if len(matches) != 1:
        raise ValueError("built-in profile is absent, duplicated, or revoked")
    profile = matches[0]
    if profile.model_profile_id is not None or profile.model_artifact_digests:
        raise ValueError("day-3 profile must not reference a model")
    if profile.role is not AGENT_ROLE:
        raise ValueError("built-in profile role mismatch")
    registered = {tool.tool_id for tool in registry.tools}
    if set(profile.tool_ids) - registered:
        raise ValueError("built-in profile references an unknown tool")
    for tool in registry.tools:
        if tool.tool_id in profile.tool_ids and profile.role not in tool.allowed_roles:
            raise ValueError("built-in tool does not permit the profile role")
    return profile
