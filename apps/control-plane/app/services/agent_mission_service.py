"""Deterministic agent mission lifecycle for admitted Workflo runs.

The control plane owns persistence and authorization; the worker-engine
mission package owns the deterministic execution primitives. Mission state
is fully independent of the parent run's Execution, QA, Trust and Receipt
dimensions: an agent's successful report never completes a run.
"""

from __future__ import annotations

import os
import stat
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool
from workflo_schema.contracts.canonical import digest_of
from workflo_schema.contracts.common import utc_now_ms

from app.core.config import settings
from app.db.models import AgentActivity, AgentMission, AgentMissionTask

ACTIVE_STATES = ("pending", "running")
EVIDENCE_MEDIA_TYPE = "application/json"
EVIDENCE_CLASSIFICATION = "DEVELOPMENT_ONLY"
MAX_ACTIVITY_PAGE = 100
COMMIT_PATTERN_LEN = 40


def _runtime():
    """Import the worker-engine mission runtime.

    It is a development/local dependency: if the deployment does not ship it,
    the mission endpoint fails closed instead of pretending to run.
    """
    try:
        from workflo_worker.mission import registry as mission_registry
        from workflo_worker.mission.supervisor import MissionRequest, run_mission
    except ImportError as exc:  # pragma: no cover - deployment guard
        raise HTTPException(503, "MISSION_RUNTIME_UNAVAILABLE") from exc
    return mission_registry, MissionRequest, run_mission


def _evidence_dir() -> Path:
    configured = settings.agent_evidence_dir.strip()
    base = Path(configured) if configured else (
        Path.home() / ".local" / "state" / "workflo-agent-evidence"
    )
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    return base


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _mission_evidence_artifact(mission_id: str, evidence: bytes) -> str:
    """Store the bounded DEVELOPMENT_ONLY evidence file privately."""
    folder = _evidence_dir() / "missions"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = folder / f"{mission_id}.json"
    # Publish only a complete, private file on the same filesystem.
    fd, temporary = tempfile.mkstemp(dir=folder)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(evidence)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return str(path)


class MissionService:
    def __init__(self, db: AsyncSession):
        self.db = db

    # -- authority -------------------------------------------------------

    async def _authority(self, run_id: str, project_id: str, org_id: str) -> dict:
        """Load the authoritative admitted run/attempt/policy/event binding."""
        run = (
            await self.db.execute(
                text(
                    """SELECT r.id,r.status,r.spec_json,r.project_id
                    FROM test_runs r WHERE r.id=:r AND r.project_id=wf_dispatch_project()"""
                ),
                {"r": run_id},
            )
        ).mappings().first()
        if run is None:
            raise HTTPException(404, "RUN_UNAVAILABLE")
        spec = run["spec_json"] or {}
        if spec.get("channel") != "runner" or not isinstance(spec.get("request"), dict):
            raise HTTPException(409, "RUN_NOT_ADMITTED")
        request = spec["request"]
        policy_row = (
            await self.db.execute(
                text(
                    "SELECT policy,digest FROM runner_policies WHERE project_id=wf_dispatch_project()"
                )
            )
        ).mappings().first()
        if policy_row is None:
            raise HTTPException(409, "POLICY_MISSING")
        attempt = (
            await self.db.execute(
                text(
                    """SELECT id,attempt_number,state FROM run_attempts
                    WHERE run_id=:r AND project_id=wf_dispatch_project()
                    ORDER BY attempt_number DESC LIMIT 1"""
                ),
                {"r": run_id},
            )
        ).mappings().first()
        if attempt is None:
            raise HTTPException(409, "ATTEMPT_MISSING")
        events = (
            await self.db.execute(
                text(
                    """SELECT kind,attempt_id,digest,seq,occurred_at FROM run_events
                    WHERE run_id=:r AND attempt_id=:a AND project_id=wf_dispatch_project()
                    ORDER BY seq"""
                ),
                {"r": run_id, "a": attempt["id"]},
            )
        ).mappings().all()
        admitted = [e for e in events if e["kind"] == "admitted"]
        if len(admitted) != 1:
            raise HTTPException(409, "ADMISSION_EVENT_MISSING")
        event = admitted[0]
        org = (
            await self.db.execute(
                text(
                    "SELECT org_id FROM projects WHERE id=wf_dispatch_project() AND org_id=wf_org()"
                )
            )
        ).scalar()
        if org is None or str(org) != str(org_id):
            raise HTTPException(404, "PROJECT_UNAVAILABLE")
        return {
            "run_id": run["id"],
            "project_id": run["project_id"],
            "run_status": run["status"],
            "commit": request.get("commit", ""),
            "policy": policy_row["policy"],
            "policy_digest": policy_row["digest"],
            "attempt_id": attempt["id"],
            "attempt_number": attempt["attempt_number"],
            "attempt_state": attempt["state"],
            "event_digest": event["digest"],
            "event_attempt_id": event["attempt_id"],
            "event_occurred_at": event["occurred_at"].isoformat()
            if hasattr(event["occurred_at"], "isoformat")
            else str(event["occurred_at"]),
        }

    @staticmethod
    def _request_digest(authority: dict) -> str:
        return digest_of(
            {
                "run": authority["run_id"],
                "project": authority["project_id"],
                "attempt": authority["attempt_id"],
                "commit": authority["commit"],
                "policy": authority["policy_digest"],
                "event": authority["event_digest"],
            }
        )

    # -- create + execute -------------------------------------------------

    async def create(
        self,
        *,
        run_id: str,
        project_id: str,
        org_id: str,
        user_id: str,
        idempotency_key: str,
        review: bool = False,
    ) -> tuple[AgentMission, list[AgentMissionTask]]:
        mission_registry, MissionRequest, run_mission = _runtime()
        authority = await self._authority(run_id, project_id, org_id)
        request_digest = self._request_digest(authority)

        if review:
            request_digest = digest_of({"admission": request_digest, "review": "v1"})

        # A missing row cannot be locked with FOR UPDATE. Serialize only
        # matching project/key pairs until commit or rollback. The following
        # READ COMMITTED query sees the winner and checks the full digest.
        await self.db.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:identity, 0))"),
            {"identity": f"mission:{project_id}:{idempotency_key}"},
        )
        existing = (
            await self.db.execute(
                select(AgentMission).where(
                    AgentMission.project_id == project_id,
                    AgentMission.idempotency_key == idempotency_key,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            if existing.request_digest != request_digest:
                raise HTTPException(
                    409,
                    detail={"code": "IDEMPOTENCY_CONFLICT", "schema_version": "2"},
                )
            return existing, await self.tasks(existing.id)

        registry = mission_registry.build_builtin_registry(org_id)
        profile = mission_registry.require_builtin_profile(
            registry, mission_registry.TASK_TYPE
        )
        mission_id = str(uuid.uuid4())
        created_at = utc_now_ms()
        mission_row = AgentMission(
            id=mission_id,
            org_id=org_id,
            project_id=project_id,
            run_id=str(run_id),
            attempt_id=str(authority["attempt_id"]),
            mission_type=mission_registry.MISSION_TYPE,
            profile_id=profile.profile_id,
            profile_version=profile.version,
            profile_digest=profile.digest(),
            registry_digest=registry.digest(),
            plan_digest="",
            policy_digest=authority["policy_digest"],
            source_commit=authority["commit"],
            idempotency_key=idempotency_key,
            request_digest=request_digest,
            status="pending",
            budget_json={},
            usage_json={},
            report_json={},
            created_by=user_id,
            created_at=_now(),
            updated_at=_now(),
        )
        self.db.add(mission_row)
        await self.db.flush()

        try:
            outcome = await run_in_threadpool(
                run_mission,
                MissionRequest(
                    mission_id=mission_id,
                    organization_id=org_id,
                    project_id=project_id,
                    run_id=str(run_id),
                    attempt_id=str(authority["attempt_id"]),
                    attempt_number=int(authority["attempt_number"]),
                    source_commit=authority["commit"],
                    policy=authority["policy"],
                    policy_digest=authority["policy_digest"],
                    recorded_event_digest=authority["event_digest"],
                    recorded_event_attempt_id=str(authority["event_attempt_id"]),
                    recorded_event_occurred_at=authority["event_occurred_at"],
                    state="ready",
                    executed_by_user_id=user_id,
                    idempotency_key=idempotency_key,
                    created_at=created_at,
                    sandbox_id="local-development",
                    agent_id=profile.profile_id,
                ),
                is_cancelled=lambda: False,
            )
        except Exception:  # noqa: BLE001 - isolate runtime faults from API callers
            mission_row.status = "failed"
            mission_row.failure_code = "MISSION_ERROR"
            mission_row.updated_at = _now()
            await self.db.commit()
            raise HTTPException(500, "MISSION_ERROR") from None

        try:
            tasks = self._finalize(mission_row, outcome, authority if review else None)
        except OSError:
            # No usable evidence was published. Release the key for a retry.
            await self.db.rollback()
            raise HTTPException(
                503, detail={"code": "EVIDENCE_UNAVAILABLE", "schema_version": "2"}
            ) from None
        await self.db.commit()
        return mission_row, tasks

    def _finalize(self, mission_row: AgentMission, outcome, review_scope=None) -> list[AgentMissionTask]:
        status_map = {
            "completed": "completed",
            "failed": "failed",
            "blocked": "blocked",
            "timed_out": "timed_out",
            "cancelled": "cancelled",
        }
        mission_row.status = status_map.get(outcome.status.value, "failed")
        mission_row.failure_code = outcome.failure_code
        mission_row.usage_json = outcome.usage or {}
        mission_row.budget_json = outcome.ceilings or {}
        mission_row.report_json = outcome.report or {}
        if outcome.plan is not None:
            mission_row.plan_digest = outcome.plan.digest()
        if outcome.evidence_bytes is not None:
            path = _mission_evidence_artifact(mission_row.id, outcome.evidence_bytes)
            mission_row.evidence_artifact_id = f"local-file:{Path(path).name}"
            mission_row.evidence_digest = outcome.evidence_digest
            mission_row.evidence_size = outcome.evidence_size
            mission_row.evidence_media_type = EVIDENCE_MEDIA_TYPE
            mission_row.evidence_classification = EVIDENCE_CLASSIFICATION
        mission_row.updated_at = _now()

        task_row = outcome.task
        created_task = None
        if task_row is not None and outcome.plan is not None:
            planned = outcome.plan.tasks[0]
            created_task = AgentMissionTask(
                id=str(uuid.uuid4()),
                mission_id=mission_row.id,
                project_id=mission_row.project_id,
                task_id=task_row.task_id,
                task_type=planned.task_type,
                role=planned.role.value,
                profile_id=planned.profile.profile_id,
                profile_version=planned.profile.version,
                profile_digest=planned.profile.profile_digest,
                status=task_row.status.value,
                failure_code=task_row.failure_code,
                budget_json=outcome.ceilings or {},
                usage_json=task_row.usage or {},
                started_at=_parse(task_row.started_at),
                finished_at=_parse(task_row.finished_at),
            )
            self.db.add(created_task)

        seq = 0

        def add(action: str, summary: str, **fields) -> None:
            nonlocal seq
            seq += 1
            payload = {
                "action": action,
                "task_id": fields.get("task_id", "admission-check"),
                "tool_id": fields.get("tool_id"),
                "allowed": fields.get("allowed"),
                "denial_code": fields.get("denial_code"),
                "summary": summary[:500],
            }
            self.db.add(
                AgentActivity(
                    id=str(uuid.uuid4()),
                    mission_id=mission_row.id,
                    org_id=mission_row.org_id,
                    project_id=mission_row.project_id,
                    run_id=mission_row.run_id,
                    attempt_id=mission_row.attempt_id,
                    task_id=fields.get("task_id", "admission-check"),
                    seq=seq,
                    actor=mission_row.created_by,
                    action=action,
                    tool_id=fields.get("tool_id"),
                    allowed=fields.get("allowed"),
                    denial_code=fields.get("denial_code"),
                    request_digest=fields.get("request_digest"),
                    output_digest=fields.get("output_digest"),
                    summary=summary[:500],
                    digest=digest_of(payload),
                    occurred_at=_now(),
                )
            )

        add("mission.created", f"mission {mission_row.mission_type} created")
        add("task.started", "admission-check started")
        for event in outcome.events:
            add(
                "tool." + event.action.value,
                event.summary,
                tool_id=event.tool_id,
                allowed=event.action.value == "executed",
                denial_code=event.denial_code,
                request_digest=event.request_digest,
                output_digest=event.output_digest,
            )
        tasks = [created_task] if created_task else []
        if review_scope and mission_row.status == "completed":
            from workflo_worker.mission.review import PROFILE, ReviewChannel, ReviewScope

            started = _now()
            scope = ReviewScope(
                organization=mission_row.org_id, project=mission_row.project_id,
                run=mission_row.run_id, attempt=mission_row.attempt_id, mission=mission_row.id,
                commit=mission_row.source_commit, policy=mission_row.policy_digest,
                admission=review_scope["event_digest"], plan=mission_row.plan_digest,
                registry=mission_row.registry_digest, producer=mission_row.profile_digest,
                evidence=mission_row.evidence_digest,
            )
            channel = ReviewChannel(scope)
            ticket = channel.issue()
            add("handoff.issued", "Admission inspector to evidence reviewer",
                task_id=PROFILE["task"], request_digest=digest_of({"scope": vars(scope)}))
            failure = None
            result = None
            try:
                if not created_task or not outcome.evidence_bytes:
                    raise ValueError("missing inspector output")
                fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                with os.fdopen(fd, "rb") as stream:
                    if not stat.S_ISREG(os.fstat(fd).st_mode):
                        raise ValueError("invalid evidence file")
                    artifact = stream.read(PROFILE["max_bytes"] + 1)
                result = channel.deliver(ticket, scope, artifact)
            except (ValueError, RecursionError):
                mission_row.status = "failed"
                failure = mission_row.failure_code = "EVIDENCE_REVIEW_FAILED"
            mission_row.updated_at = _now()
            reviewer = AgentMissionTask(
                id=str(uuid.uuid4()), mission_id=mission_row.id, project_id=mission_row.project_id,
                task_id=PROFILE["task"], task_type="evidence_review", role="reviewer",
                profile_id=PROFILE["profile_id"], profile_version=PROFILE["version"],
                profile_digest=digest_of(PROFILE), status=mission_row.status, failure_code=failure,
                budget_json={"max_tool_calls": 0, "max_tokens": 0},
                usage_json={"tool_calls": 0, "tokens": 0, "inference_requests": 0},
                started_at=started, finished_at=mission_row.updated_at,
            )
            self.db.add(reviewer)
            tasks.append(reviewer)
            add("review.failed" if failure else "review.completed",
                "Evidence review failed" if failure else "Admission evidence matches the recorded attempt",
                task_id=PROFILE["task"], request_digest=scope.evidence, output_digest=result)
        add(
            "mission.finished",
            f"mission finished {mission_row.status}"
            + (f" ({mission_row.failure_code})" if mission_row.failure_code else ""),
        )
        return tasks

    # -- reads -------------------------------------------------------------

    async def for_run(self, run_id: str, project_id: str) -> list[AgentMission]:
        return list(
            (
                await self.db.execute(
                    select(AgentMission)
                    .where(
                        AgentMission.project_id == project_id,
                        AgentMission.run_id == str(run_id),
                    )
                    .order_by(AgentMission.created_at.desc())
                )
            ).scalars()
        )

    async def get(self, mission_id: str, project_id: str) -> AgentMission:
        row = (
            await self.db.execute(
                select(AgentMission).where(
                    AgentMission.id == mission_id,
                    AgentMission.project_id == project_id,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            raise HTTPException(404, "MISSION_UNAVAILABLE")
        return row

    async def tasks(self, mission_id: str) -> list[AgentMissionTask]:
        return list(
            (
                await self.db.execute(
                    select(AgentMissionTask)
                    .where(AgentMissionTask.mission_id == mission_id)
                    .order_by(AgentMissionTask.task_id)
                )
            ).scalars()
        )

    async def activity(
        self, mission_id: str, project_id: str, after_seq: int = 0, limit: int = 50
    ) -> list[AgentActivity]:
        limit = max(1, min(int(limit), MAX_ACTIVITY_PAGE))
        return list(
            (
                await self.db.execute(
                    select(AgentActivity)
                    .where(
                        AgentActivity.mission_id == mission_id,
                        AgentActivity.project_id == project_id,
                        AgentActivity.seq > after_seq,
                    )
                    .order_by(AgentActivity.seq)
                    .limit(limit)
                )
            ).scalars()
        )


def _parse(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value).replace(tzinfo=None)


def mission_body(row: AgentMission, tasks: list[AgentMissionTask]) -> dict:
    return {
        "id": row.id,
        "run_id": row.run_id,
        "attempt_id": row.attempt_id,
        "mission_type": row.mission_type,
        "status": row.status,
        "failure_code": row.failure_code,
        "profile": {
            "profile_id": row.profile_id,
            "version": row.profile_version,
            "profile_digest": row.profile_digest,
        },
        "registry_digest": row.registry_digest,
        "plan_digest": row.plan_digest,
        "policy_digest": row.policy_digest,
        "source_commit": row.source_commit,
        "budget": row.budget_json,
        "usage": row.usage_json,
        "report": row.report_json or None,
        "evidence": {
            "artifact_id": row.evidence_artifact_id,
            "digest": row.evidence_digest,
            "size": row.evidence_size,
            "media_type": row.evidence_media_type,
            "classification": row.evidence_classification,
        },
        "tasks": [
            {
                "task_id": task.task_id,
                "profile_id": task.profile_id,
                "status": task.status,
                "failure_code": task.failure_code,
                "started_at": task.started_at.isoformat() if task.started_at else None,
                "finished_at": task.finished_at.isoformat() if task.finished_at else None,
                "usage": task.usage_json,
            }
            for task in tasks
        ],
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


def activity_body(row: AgentActivity) -> dict:
    return {
        "seq": row.seq,
        "action": row.action,
        "task_id": row.task_id,
        "tool_id": row.tool_id,
        "allowed": row.allowed,
        "denial_code": row.denial_code,
        "request_digest": row.request_digest,
        "output_digest": row.output_digest,
        "summary": row.summary,
        "digest": row.digest,
        "actor": row.actor,
        "occurred_at": row.occurred_at.isoformat() if row.occurred_at else None,
    }
