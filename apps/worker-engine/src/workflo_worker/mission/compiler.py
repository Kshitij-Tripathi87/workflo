"""Deterministic mission compiler for the Day 3 supported mission.

The compiler only understands fixed, server-side templates for
``admission_consistency_v1``. It never accepts a model-generated DAG or an
arbitrary objective as executable instructions: the mission type selects a
reviewed template, and every identifier is derived from the admitted run.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from uuid import NAMESPACE_URL, uuid5

from workflo_schema.contracts.agentic import (
    AgentBudgetV1,
    AgentPlanV1,
    AgentProfileRegistryV1,
    AgentTaskV1,
    AgenticMissionV1,
    validate_plan_against_mission,
)
from workflo_schema.contracts.common import SCHEMA_VERSION
from workflo_schema.contracts.runspec import RunCreatorV1

from workflo_worker.mission.registry import (
    MISSION_TYPE,
    TASK_TYPE,
    TOOL_ID,
    require_builtin_profile,
)

COMPILER_VERSION = "admission-mission/1"
TASK_ID = "admission-check"
MAX_TASKS = 8

_COMMIT = re.compile(r"^[0-9a-f]{40}$")

# Effective Day 3 ceilings. CPU, memory and disk are declared but NOT
# enforced by the local runtime; consumers must report them as unavailable
# rather than pretending they were measured.
MISSION_BUDGET = AgentBudgetV1(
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
)

ENFORCED_BUDGET_FIELDS = (
    "max_tool_calls",
    "max_elapsed_ms",
    "max_output_bytes",
    "max_log_bytes",
    "max_retries",
    "max_parallel_tasks",
    "max_inference_requests",
    "max_tokens",
)
UNAVAILABLE_BUDGET_FIELDS = ("max_cpu_ms", "max_memory_mib", "max_disk_mib")


def require_admitted_commit(commit: str) -> str:
    """The admitted run uses a full 40-character lowercase revision."""
    if not isinstance(commit, str) or not _COMMIT.match(commit):
        raise ValueError("admitted commit must be a full 40-character lowercase SHA")
    return commit


def _stable_id(*parts: str) -> str:
    return str(uuid5(NAMESPACE_URL, "workflo:" + ":".join(parts)))


@dataclass(frozen=True)
class MissionInputs:
    """Server-side authority for one mission; never taken from task JSON."""

    mission_id: str
    organization_id: str
    project_id: str
    run_id: str
    attempt_id: str
    source_commit: str
    policy_digest: str
    idempotency_key: str
    created_by_user_id: str
    created_at: str


def compile_admission_mission(
    inputs: MissionInputs, registry: AgentProfileRegistryV1
) -> tuple[AgenticMissionV1, AgentPlanV1]:
    """Compile the fixed admission-consistency plan, deterministically."""
    commit = require_admitted_commit(inputs.source_commit)
    profile = require_builtin_profile(registry, TASK_TYPE)
    creator = RunCreatorV1(
        user_id=inputs.created_by_user_id,
        organization_id=inputs.organization_id,
    )
    mission = AgenticMissionV1(
        schema_version=SCHEMA_VERSION,
        mission_id=inputs.mission_id,
        organization_id=inputs.organization_id,
        project_id=inputs.project_id,
        run_id=inputs.run_id,
        source_commit=commit,
        policy_digest=inputs.policy_digest,
        registry_digest=registry.digest(),
        task_type=TASK_TYPE,
        objective=(
            "Validate the admitted run's admission record for internal "
            "consistency only; never claim application execution, QA, trust "
            "or a receipt."
        ),
        profiles=(profile.reference(),),
        budget=MISSION_BUDGET,
        idempotency_key=inputs.idempotency_key,
        created_by=creator,
        created_at=inputs.created_at,
    )
    task = AgentTaskV1(
        task_id=TASK_ID,
        task_type=TASK_TYPE,
        role=profile.role,
        profile=profile.reference(),
        depends_on=(),
        input_artifact_ids=(),
        allowed_tool_ids=(TOOL_ID,),
        output_schema_digest=profile.output_schema_digest,
        budget=profile.budget,
        idempotency_key=_stable_id(inputs.mission_id, TASK_ID, "idem"),
    )
    plan = AgentPlanV1(
        schema_version=SCHEMA_VERSION,
        plan_id=_stable_id(inputs.mission_id, COMPILER_VERSION, commit),
        mission_id=mission.mission_id,
        organization_id=mission.organization_id,
        project_id=mission.project_id,
        run_id=mission.run_id,
        attempt_id=inputs.attempt_id,
        source_commit=commit,
        policy_digest=inputs.policy_digest,
        registry_digest=mission.registry_digest,
        tasks=(task,),
        max_parallel_tasks=1,
        compiler_version=COMPILER_VERSION,
        created_at=inputs.created_at,
    )
    if len(plan.tasks) > MAX_TASKS:
        raise ValueError("compiled plan exceeds the mission task ceiling")
    validate_plan_against_mission(mission, plan, registry)
    return mission, plan
