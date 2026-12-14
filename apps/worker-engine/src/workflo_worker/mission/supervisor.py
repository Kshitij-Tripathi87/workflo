"""Deterministic mission supervisor for the Day 3 supported mission.

Not a model, planner prompt or general-purpose orchestrator: the mission
type selects a fixed template, tasks run sequentially in stable order with
parallelism one, and every lifecycle transition is owned here. Guest/agent
output is an observation only; it cannot complete a run, change a policy,
approve a profile, assign tools, mark a finding verified, sign a receipt,
or change the run's QA/trust state.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from workflo_schema.contracts.agentic import (
    AgentActionEventV1,
    AgentExecutionStatus,
    AgenticMissionV1,
    AgentPlanV1,
    AgentProfileRegistryV1,
    AgentTaskStatus,
)

from workflo_worker.agent_tools import ToolGateway
from workflo_worker.mission.admission_consistency import (
    AdmissionAuthority,
    MissionCheckFailed,
    run_admission_task,
)
from workflo_worker.mission.budget import (
    BudgetExceeded,
    BudgetManager,
    effective_budget,
)
from workflo_worker.mission.compiler import (
    MissionInputs,
    compile_admission_mission,
    require_admitted_commit,
)
from workflo_worker.mission.gateway import (
    GatewayCancelled,
    GrantAwareGateway,
)
from workflo_worker.mission.grants import (
    ExecutionBinding,
    GrantAuthority,
    GrantError,
    LOCAL_UNSIGNED_MODE,
    grant_window,
    issue_grant,
    new_grant_identity,
)
from workflo_worker.mission.registry import build_builtin_registry, require_builtin_profile

EVIDENCE_MEDIA_TYPE = "application/json"
EVIDENCE_CLASSIFICATION = "DEVELOPMENT_ONLY"


@dataclass(frozen=True)
class MissionRequest:
    """Server-side inputs; nothing here comes from task JSON."""

    mission_id: str
    organization_id: str
    project_id: str
    run_id: str
    attempt_id: str
    attempt_number: int
    source_commit: str
    policy: dict
    policy_digest: str
    recorded_event_digest: str
    recorded_event_attempt_id: str
    recorded_event_occurred_at: str
    state: str
    executed_by_user_id: str
    idempotency_key: str
    created_at: str
    sandbox_id: str = "local-development"
    agent_id: str = "admission-inspector"


@dataclass
class TaskRecord:
    task_id: str
    status: AgentTaskStatus
    started_at: str | None = None
    finished_at: str | None = None
    failure_code: str | None = None
    usage: dict = field(default_factory=dict)


@dataclass
class MissionOutcome:
    status: AgentExecutionStatus
    failure_code: str | None
    mission: AgenticMissionV1 | None
    plan: AgentPlanV1 | None
    registry: AgentProfileRegistryV1 | None
    task: TaskRecord | None
    events: list[AgentActionEventV1]
    report: dict | None
    evidence_bytes: bytes | None
    evidence_digest: str | None
    evidence_size: int | None
    usage: dict
    ceilings: dict


def _canonical_timestamp(value: datetime) -> str:
    from workflo_schema.contracts.common import format_utc_ms

    return format_utc_ms(value)


def _grant_code(code: str) -> str:
    return code if code.startswith("GRANT_") else f"GRANT_{code}"


def run_mission(
    request: MissionRequest,
    *,
    workspace: Path | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(tz=timezone.utc),
    monotonic: Callable[[], float] = time.monotonic,
    is_cancelled: Callable[[], bool] = lambda: False,
) -> MissionOutcome:
    """Execute exactly one deterministic mission, sequentially."""
    empty = MissionOutcome(
        status=AgentExecutionStatus.BLOCKED,
        failure_code=None,
        mission=None,
        plan=None,
        registry=None,
        task=None,
        events=[],
        report=None,
        evidence_bytes=None,
        evidence_digest=None,
        evidence_size=None,
        usage={},
        ceilings={},
    )

    if is_cancelled():
        return MissionOutcome(**{**empty.__dict__, "status": AgentExecutionStatus.CANCELLED, "failure_code": "CANCELLED"})

    try:
        commit = require_admitted_commit(request.source_commit)
        registry = build_builtin_registry(request.organization_id)
        inputs = MissionInputs(
            mission_id=request.mission_id,
            organization_id=request.organization_id,
            project_id=request.project_id,
            run_id=request.run_id,
            attempt_id=request.attempt_id,
            source_commit=commit,
            policy_digest=request.policy_digest,
            idempotency_key=request.idempotency_key,
            created_by_user_id=request.executed_by_user_id,
            created_at=request.created_at,
        )
        mission, plan = compile_admission_mission(inputs, registry)
        profile = require_builtin_profile(registry, mission.task_type)
        task = plan.tasks[0]
        effective = effective_budget(mission.budget, profile.budget, task.budget)
        budget = BudgetManager(effective, clock=monotonic)
    except (ValueError, KeyError) as exc:
        return MissionOutcome(
            **{**empty.__dict__, "status": AgentExecutionStatus.BLOCKED, "failure_code": "PLAN_INVALID"}
        )

    now_dt = now()
    issued_at, expires_at = grant_window(_canonical_timestamp(now_dt))
    grant_id, nonce = new_grant_identity(f"{request.mission_id}:{task.task_id}")
    binding = ExecutionBinding(
        organization_id=request.organization_id,
        project_id=request.project_id,
        run_id=request.run_id,
        attempt_id=request.attempt_id,
        sandbox_id=request.sandbox_id,
        task_id=task.task_id,
        agent_id=request.agent_id,
        profile_digest=profile.digest(),
        policy_digest=request.policy_digest,
        tool_registry_digest=registry.digest(),
    )
    try:
        grant = issue_grant(
            grant_id=grant_id,
            binding=binding,
            budget=task.budget,
            tool_ids=task.allowed_tool_ids,
            nonce=nonce,
            issued_at=issued_at,
            expires_at=expires_at,
            mode=LOCAL_UNSIGNED_MODE,
        )
        authority = GrantAuthority(
            grant,
            binding,
            mode=LOCAL_UNSIGNED_MODE,
            expected_digest=grant.digest(),
            clock=now,
        )
    except GrantError as exc:
        return MissionOutcome(
            **{**empty.__dict__, "status": AgentExecutionStatus.BLOCKED, "failure_code": _grant_code(exc.code)}
        )

    task_record = TaskRecord(
        task_id=task.task_id,
        status=AgentTaskStatus.RUNNING,
        started_at=_canonical_timestamp(now_dt),
    )
    events: list[AgentActionEventV1] = []
    report: dict | None = None
    temporary = workspace is None
    workdir = Path(workspace) if workspace else Path(tempfile.mkdtemp(prefix="wf-mission-"))
    try:
        inner = ToolGateway(
            workdir / "tool-calls.jsonl",
            app_log_path=workdir / "admission-projection.jsonl",
        )
        gateway = GrantAwareGateway(
            inner,
            authority,
            budget,
            binding,
            cancelled=is_cancelled,
            clock=now,
        )
        admission = AdmissionAuthority(
            organization_id=request.organization_id,
            project_id=request.project_id,
            run_id=request.run_id,
            attempt_id=request.attempt_id,
            attempt_number=request.attempt_number,
            source_commit=commit,
            policy=request.policy,
            policy_digest=request.policy_digest,
            recorded_event_digest=request.recorded_event_digest,
            recorded_event_attempt_id=request.recorded_event_attempt_id,
            recorded_event_occurred_at=request.recorded_event_occurred_at,
            state=request.state,
        )
        report = run_admission_task(gateway, admission, workdir)
        events = [call.event for call in gateway.calls]
        task_record.status = AgentTaskStatus.COMPLETED
    except GatewayCancelled:
        task_record.status = AgentTaskStatus.CANCELLED
        task_record.failure_code = "CANCELLED"
    except MissionCheckFailed as exc:
        task_record.status = AgentTaskStatus.FAILED
        task_record.failure_code = exc.code
        if exc.checks:
            report = _failed_report(request, exc)
    except BudgetExceeded as exc:
        task_record.status = (
            AgentTaskStatus.TIMED_OUT
            if exc.code == "DEADLINE_EXCEEDED"
            else AgentTaskStatus.BLOCKED
        )
        task_record.failure_code = exc.code
    except GrantError as exc:
        task_record.status = AgentTaskStatus.BLOCKED
        task_record.failure_code = _grant_code(exc.code)
    except Exception:
        task_record.status = AgentTaskStatus.FAILED
        task_record.failure_code = "MISSION_ERROR"
    finally:
        task_record.finished_at = _canonical_timestamp(now())
        task_record.usage = budget.usage()
        if temporary:
            import shutil

            shutil.rmtree(workdir, ignore_errors=True)

    evidence_bytes = (
        json.dumps(
            {
                "format": "workflo.mission_evidence.v1",
                "classification": EVIDENCE_CLASSIFICATION,
                "mission_id": mission.mission_id,
                "plan_digest": plan.digest(),
                "registry_digest": registry.digest(),
                "profile_digest": profile.digest(),
                "report": report,
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
        if report is not None
        else None
    )
    evidence_digest = (
        "sha256:" + hashlib.sha256(evidence_bytes).hexdigest()
        if evidence_bytes is not None
        else None
    )

    status = AgentExecutionStatus.COMPLETED
    failure_code = None
    if task_record.status is not AgentTaskStatus.COMPLETED:
        failure_code = task_record.failure_code
        status = {
            AgentTaskStatus.CANCELLED: AgentExecutionStatus.CANCELLED,
            AgentTaskStatus.TIMED_OUT: AgentExecutionStatus.TIMED_OUT,
            AgentTaskStatus.BLOCKED: AgentExecutionStatus.BLOCKED,
        }.get(task_record.status, AgentExecutionStatus.FAILED)

    return MissionOutcome(
        status=status,
        failure_code=failure_code,
        mission=mission,
        plan=plan,
        registry=registry,
        task=task_record,
        events=events,
        report=report,
        evidence_bytes=evidence_bytes,
        evidence_digest=evidence_digest,
        evidence_size=len(evidence_bytes) if evidence_bytes else None,
        usage=budget.usage(),
        ceilings=budget.ceilings(),
    )


def _failed_report(request: MissionRequest, exc: MissionCheckFailed) -> dict:
    return {
        "format": "workflo.agent_report.v1",
        "mission_type": "admission_consistency_v1",
        "result": "inconsistent",
        "failure_code": exc.code,
        "run_id": request.run_id,
        "attempt_id": request.attempt_id,
        "attempt_number": request.attempt_number,
        "commit": request.source_commit,
        "policy_digest": request.policy_digest,
        "admission_digest": None,
        "checks": exc.checks,
        "claims": {
            "application_execution": "not assessed",
            "qa": "not evaluated",
            "trust": "unverified",
            "receipt": None,
        },
        "limitations": [
            "Unsigned admission export: a party that rewrites the whole record can recompute its digests.",
            "No source checkout, application execution, QA, isolation or receipt verification.",
            "Synthetic development profile: no runner was enrolled and no guest executed.",
        ],
    }
