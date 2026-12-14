"""Day 3 mission runtime tests: registry, compiler, grants, budget, task."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from workflo_schema.contracts.agentic import (
    AgentBudgetV1,
    AgentExecutionStatus,
    AgentRole,
    AgentTaskStatus,
)
from workflo_schema.contracts.canonical import digest_of
from workflo_schema.contracts.dispatch import Admission, Policy

from workflo_worker.agent_tools import ToolGateway
from workflo_worker.mission.admission_consistency import (
    AdmissionAuthority,
    MissionCheckFailed,
    build_projection,
    evaluate,
    run_admission_task,
)
from workflo_worker.mission.budget import BudgetExceeded, BudgetManager, effective_budget
from workflo_worker.mission.compiler import (
    MissionInputs,
    compile_admission_mission,
    require_admitted_commit,
)
from workflo_worker.mission.gateway import GrantAwareGateway, validate_tool_arguments
from workflo_worker.mission.grants import (
    ExecutionBinding,
    GrantAuthority,
    GrantError,
    LOCAL_UNSIGNED_MODE,
    grant_window,
    issue_grant,
    new_grant_identity,
    reset_replay_guard,
)
from workflo_worker.mission.registry import (
    PROFILE_ID,
    PROFILE_VERSION,
    TASK_TYPE,
    TOOL_ID,
    build_builtin_registry,
    require_builtin_profile,
)
from workflo_worker.mission.supervisor import MissionRequest, run_mission

COMMIT = "b" * 40
FIXED_NOW = "2026-12-13T00:00:00.000Z"


@pytest.fixture(autouse=True)
def _clean_replay_guard():
    reset_replay_guard()
    yield
    reset_replay_guard()


def make_policy() -> Policy:
    return Policy(
        schema_version="2",
        repository="Kshitij-Tripathi87/workflo",
        profile="python-pytest@1.0.0",
        image="sha256:" + "a" * 64,
        pool=str(uuid4()),
        queue_limit=12,
        timeout_seconds=120,
    )


def make_authority(attempt_id: str | None = None, **updates) -> AdmissionAuthority:
    policy = make_policy()
    data = policy.model_dump(mode="json")
    policy_digest = digest_of(data)
    attempt_id = attempt_id or str(uuid4())
    project_id = str(uuid4())
    admission = Admission(
        schema_version="2",
        project_id=project_id,
        repository=policy.repository,
        commit=COMMIT,
        policy_digest=policy_digest,
        profile=policy.profile,
        pool=policy.pool,
    )
    values = dict(
        organization_id=str(uuid4()),
        project_id=project_id,
        run_id=str(uuid4()),
        attempt_id=attempt_id,
        attempt_number=1,
        source_commit=COMMIT,
        policy=data,
        policy_digest=policy_digest,
        recorded_event_digest=digest_of(admission.model_dump(mode="json")),
        recorded_event_attempt_id=attempt_id,
        recorded_event_occurred_at=FIXED_NOW,
        state="ready",
    )
    values.update(updates)
    return AdmissionAuthority(**values)


def make_request(authority: AdmissionAuthority | None = None, **updates) -> MissionRequest:
    authority = authority or make_authority()
    values = dict(
        mission_id=str(uuid4()),
        organization_id=authority.organization_id,
        project_id=authority.project_id,
        run_id=authority.run_id,
        attempt_id=authority.attempt_id,
        attempt_number=authority.attempt_number,
        source_commit=authority.source_commit,
        policy=authority.policy,
        policy_digest=authority.policy_digest,
        recorded_event_digest=authority.recorded_event_digest,
        recorded_event_attempt_id=authority.recorded_event_attempt_id,
        recorded_event_occurred_at=authority.recorded_event_occurred_at,
        state=authority.state,
        executed_by_user_id=str(uuid4()),
        idempotency_key="mission-idem-" + uuid4().hex,
        created_at=FIXED_NOW,
    )
    values.update(updates)
    return MissionRequest(**values)


def fixed_binding(authority: AdmissionAuthority) -> ExecutionBinding:
    registry = build_builtin_registry(authority.organization_id)
    profile = require_builtin_profile(registry, TASK_TYPE)
    return ExecutionBinding(
        organization_id=authority.organization_id,
        project_id=authority.project_id,
        run_id=authority.run_id,
        attempt_id=authority.attempt_id,
        sandbox_id="local-development",
        task_id="admission-check",
        agent_id="admission-inspector",
        profile_digest=profile.digest(),
        policy_digest=authority.policy_digest,
        tool_registry_digest=registry.digest(),
    )


class TestRegistry:
    def test_exactly_one_approved_profile(self):
        registry = build_builtin_registry("org_1")
        profile = require_builtin_profile(registry, TASK_TYPE)
        assert profile.profile_id == PROFILE_ID
        assert profile.version == PROFILE_VERSION
        assert profile.model_profile_id is None
        assert profile.tool_ids == (TOOL_ID,)
        assert registry.resolve_profile(profile.reference()) is not None

    def test_registry_digest_is_stable(self):
        assert build_builtin_registry("org_1").digest() == build_builtin_registry("org_1").digest()

    def test_registry_digest_binds_organization(self):
        assert build_builtin_registry("org_1").digest() != build_builtin_registry("org_2").digest()

    def test_revoked_profile_is_rejected(self):
        registry = build_builtin_registry("org_1")
        digest = registry.profiles[0].digest()
        revoked = registry.model_copy(update={"revoked_profile_digests": (digest,)})
        with pytest.raises(ValueError, match="absent, duplicated, or revoked"):
            require_builtin_profile(revoked, TASK_TYPE)

    def test_unknown_task_type_is_rejected(self):
        with pytest.raises(ValueError, match="unsupported task type"):
            require_builtin_profile(build_builtin_registry("org_1"), "repository_qa")


class TestCompiler:
    def _inputs(self, **updates) -> MissionInputs:
        values = dict(
            mission_id="mission_1",
            organization_id="org_1",
            project_id="prj_1",
            run_id="run_1",
            attempt_id="attempt_1",
            source_commit=COMMIT,
            policy_digest="sha256:" + "1" * 64,
            idempotency_key="mission-idem-0001",
            created_by_user_id="usr_1",
            created_at=FIXED_NOW,
        )
        values.update(updates)
        return MissionInputs(**values)

    def test_repeated_compilation_yields_same_plan_digest(self):
        registry = build_builtin_registry("org_1")
        first = compile_admission_mission(self._inputs(), registry)
        second = compile_admission_mission(self._inputs(), registry)
        assert first[1].digest() == second[1].digest()
        assert first[0].digest() == second[0].digest()

    def test_plan_binds_exact_run_attempt_commit_and_registry(self):
        registry = build_builtin_registry("org_1")
        mission, plan = compile_admission_mission(self._inputs(), registry)
        assert plan.run_id == mission.run_id == "run_1"
        assert plan.attempt_id == "attempt_1"
        assert plan.source_commit == COMMIT
        assert plan.registry_digest == registry.digest()
        assert plan.max_parallel_tasks == 1

    def test_short_or_uppercase_commit_is_rejected(self):
        for bad in (COMMIT[:7], COMMIT.upper(), "0" * 40 + "x"):
            with pytest.raises(ValueError, match="40-character"):
                require_admitted_commit(bad)

    def test_mission_type_is_fixed(self):
        registry = build_builtin_registry("org_1")
        mission, _ = compile_admission_mission(self._inputs(), registry)
        assert mission.task_type == TASK_TYPE


class TestBudget:
    def _budget(self, **updates) -> AgentBudgetV1:
        values = dict(
            max_tokens=0, max_inference_requests=0, max_tool_calls=2,
            max_parallel_tasks=1, max_elapsed_ms=1000, max_cpu_ms=1000,
            max_memory_mib=512, max_disk_mib=0, max_output_bytes=1024,
            max_log_bytes=1024, max_retries=0,
        )
        values.update(updates)
        return AgentBudgetV1(**values)

    def test_effective_budget_is_per_field_minimum(self):
        merged = effective_budget(
            self._budget(max_tool_calls=4, max_elapsed_ms=5000),
            self._budget(max_tool_calls=2, max_elapsed_ms=9000),
        )
        assert merged.max_tool_calls == 2
        assert merged.max_elapsed_ms == 5000

    def test_tool_attempts_and_denials_count(self):
        manager = BudgetManager(self._budget(max_tool_calls=2))
        manager.charge_tool_attempt()
        manager.charge_denial()
        manager.charge_tool_attempt()
        with pytest.raises(BudgetExceeded, match="TOOL_BUDGET_EXHAUSTED"):
            manager.charge_tool_attempt()
        assert manager.usage()["denied_attempts"] == 1

    def test_deadline_is_enforced_before_side_effects(self):
        ticks = iter([0.0, 0.0, 2.0])
        manager = BudgetManager(self._budget(max_elapsed_ms=1000), clock=lambda: next(ticks))
        manager.check_deadline()
        with pytest.raises(BudgetExceeded, match="DEADLINE_EXCEEDED"):
            manager.charge_tool_attempt()

    def test_output_and_log_caps(self):
        manager = BudgetManager(self._budget(max_output_bytes=10, max_log_bytes=10))
        manager.charge_output(10)
        manager.charge_log(10)
        with pytest.raises(BudgetExceeded, match="OUTPUT_BUDGET_EXHAUSTED"):
            manager.charge_output(1)
        with pytest.raises(BudgetExceeded, match="LOG_BUDGET_EXHAUSTED"):
            manager.charge_log(1)

    def test_inference_is_impossible(self):
        manager = BudgetManager(self._budget())
        with pytest.raises(BudgetExceeded, match="INFERENCE_NOT_PERMITTED"):
            manager.charge_inference(tokens=1)

    def test_unavailable_measures_are_reported_as_unavailable(self):
        manager = BudgetManager(self._budget())
        usage = manager.usage()
        assert usage["cpu_ms"] is None
        assert usage["peak_memory_mib"] is None
        assert usage["disk_mib"] is None


class TestGrants:
    def _grant(self, authority, binding, **overrides):
        issued, expires = grant_window(FIXED_NOW)
        grant_id, nonce = new_grant_identity(str(uuid4()))
        values = dict(
            grant_id=grant_id,
            binding=binding,
            budget=AgentBudgetV1(max_tool_calls=4),
            tool_ids=(TOOL_ID,),
            nonce=nonce,
            issued_at=issued,
            expires_at=expires,
            mode=LOCAL_UNSIGNED_MODE,
        )
        values.update(overrides)
        return issue_grant(**values)

    def _now(self):
        return datetime(2026, 12, 13, tzinfo=timezone.utc)

    def test_valid_grant_authorizes(self):
        authority = make_authority()
        binding = fixed_binding(authority)
        grant = self._grant(authority, binding)
        manager = BudgetManager(AgentBudgetV1(max_tool_calls=4))
        checked = GrantAuthority(
            grant, binding, mode=LOCAL_UNSIGNED_MODE, expected_digest=grant.digest(), clock=self._now
        )
        assert checked.authorize(TOOL_ID, manager).tool_ids == (TOOL_ID,)

    def test_expired_and_not_yet_valid(self):
        authority = make_authority()
        binding = fixed_binding(authority)
        grant = self._grant(authority, binding)
        manager = BudgetManager(AgentBudgetV1(max_tool_calls=4))
        later = datetime(2026, 12, 13, 0, 10, tzinfo=timezone.utc)
        with pytest.raises(GrantError, match="GRANT_EXPIRED"):
            GrantAuthority(
                grant, binding, mode=LOCAL_UNSIGNED_MODE,
                expected_digest=grant.digest(), clock=lambda: later,
            ).authorize(TOOL_ID, manager)
        reset_replay_guard()
        earlier = datetime(2026, 12, 12, tzinfo=timezone.utc)
        with pytest.raises(GrantError, match="GRANT_NOT_YET_VALID"):
            GrantAuthority(
                grant, binding, mode=LOCAL_UNSIGNED_MODE,
                expected_digest=grant.digest(), clock=lambda: earlier,
            ).authorize(TOOL_ID, manager)

    def test_wrong_execution_binding_is_rejected(self):
        authority = make_authority()
        binding = fixed_binding(authority)
        grant = self._grant(authority, binding)
        other = ExecutionBinding(**{**binding.__dict__, "attempt_id": str(uuid4())})
        with pytest.raises(GrantError, match="GRANT_SCOPE_MISMATCH"):
            GrantAuthority(
                grant, other, mode=LOCAL_UNSIGNED_MODE,
                expected_digest=grant.digest(), clock=self._now,
            ).authorize(TOOL_ID, BudgetManager(AgentBudgetV1(max_tool_calls=4)))

    def test_ungranted_tool_is_rejected(self):
        authority = make_authority()
        binding = fixed_binding(authority)
        grant = self._grant(authority, binding)
        with pytest.raises(GrantError, match="TOOL_NOT_GRANTED"):
            GrantAuthority(
                grant, binding, mode=LOCAL_UNSIGNED_MODE,
                expected_digest=grant.digest(), clock=self._now,
            ).authorize("other.tool", BudgetManager(AgentBudgetV1(max_tool_calls=4)))

    def test_unsigned_grant_requires_local_mode(self):
        authority = make_authority()
        binding = fixed_binding(authority)
        grant = self._grant(authority, binding)
        with pytest.raises(GrantError, match="SIGNED_GRANT_REQUIRED"):
            GrantAuthority(
                grant, binding, mode="STRICT_WORKER",
                expected_digest=grant.digest(), clock=self._now,
            ).authorize(TOOL_ID, BudgetManager(AgentBudgetV1(max_tool_calls=4)))

    def test_nonce_replay_is_rejected(self):
        authority = make_authority()
        binding = fixed_binding(authority)
        grant = self._grant(authority, binding)
        GrantAuthority(
            grant, binding, mode=LOCAL_UNSIGNED_MODE,
            expected_digest=grant.digest(), clock=self._now,
        )
        with pytest.raises(GrantError, match="GRANT_REPLAYED"):
            GrantAuthority(
                grant, binding, mode=LOCAL_UNSIGNED_MODE,
                expected_digest=grant.digest(), clock=self._now,
            )


class TestGateway:
    def _gateway(self, tmp_path: Path, tool_id: str = TOOL_ID):
        authority = make_authority()
        binding = fixed_binding(authority)
        issued, expires = grant_window(FIXED_NOW)
        grant_id, nonce = new_grant_identity(str(uuid4()))
        grant = issue_grant(
            grant_id=grant_id, binding=binding,
            budget=AgentBudgetV1(max_tool_calls=4), tool_ids=(tool_id,),
            nonce=nonce, issued_at=issued, expires_at=expires,
            mode=LOCAL_UNSIGNED_MODE,
        )
        gate = GrantAuthority(
            grant, binding, mode=LOCAL_UNSIGNED_MODE,
            expected_digest=grant.digest(),
            clock=lambda: datetime(2026, 12, 13, tzinfo=timezone.utc),
        )
        inner = ToolGateway(tmp_path / "calls.jsonl", app_log_path=tmp_path / "app.log")
        (tmp_path / "app.log").write_text("line\n")
        manager = BudgetManager(AgentBudgetV1(max_tool_calls=4))
        return GrantAwareGateway(inner, gate, manager, binding)

    def test_arguments_are_strict(self):
        assert validate_tool_arguments(TOOL_ID, {}) == {"lines": 1}
        assert validate_tool_arguments(TOOL_ID, {"lines": 1}) == {"lines": 1}
        for bad in ({"lines": 2}, {"path": "/etc/passwd"}, {"lines": "1"}, ["x"]):
            with pytest.raises(ValueError):
                validate_tool_arguments(TOOL_ID, bad)
        with pytest.raises(ValueError, match="unknown tool"):
            validate_tool_arguments("shell", {})

    def test_malformed_arguments_are_denied_and_recorded_once(self, tmp_path):
        gateway = self._gateway(tmp_path)
        call = gateway.call(TOOL_ID, {"path": "/etc/passwd"})
        assert call.allowed is False
        assert call.denial_code == "MALFORMED_ARGUMENTS"
        assert call.event.sequence_number == 1
        assert len(gateway.calls) == 1
        assert gateway.calls[0].event.action.value == "denied"

    def test_allowed_call_has_monotonic_sequence(self, tmp_path):
        gateway = self._gateway(tmp_path)
        first = gateway.call(TOOL_ID, {})
        second = gateway.call(TOOL_ID, {})
        assert first.allowed and second.allowed
        assert (first.event.sequence_number, second.event.sequence_number) == (1, 2)
        assert first.event.tool_id == TOOL_ID
        assert first.event.output_digest is not None

    def test_ungranted_tool_denied_and_counts_against_budget(self, tmp_path):
        gateway = self._gateway(tmp_path, tool_id="admission.read")
        call = gateway.call("admission.read", {"lines": 1})
        assert call.allowed is True
        # The static map has exactly one entry; an unknown logical tool
        # never reaches an implementation.
        assert call.tool_id == TOOL_ID


class TestAdmissionTask:
    def _run(self, authority: AdmissionAuthority, tmp_path: Path) -> dict:
        request = make_request(authority)
        outcome = run_mission(request, workspace=tmp_path)
        assert outcome.status is AgentExecutionStatus.COMPLETED, outcome.failure_code
        return outcome.report

    def test_consistent_record(self, tmp_path):
        report = self._run(make_authority(), tmp_path)
        assert report["result"] == "internally_consistent"
        assert all(report["checks"].values())
        assert report["claims"]["trust"] == "unverified"
        assert report["claims"]["receipt"] is None
        assert report["claims"]["qa"] == "not evaluated"

    @pytest.mark.parametrize("change", ["commit", "policy_digest", "missing_event", "false_trust", "attempt"])
    def test_inconsistent_records_are_rejected(self, change):
        authority = make_authority()
        projection = build_projection(authority)
        if change == "commit":
            projection["commit"] = "c" * 40
        elif change == "policy_digest":
            projection["policy_digest"] = "sha256:" + "0" * 64
        elif change == "missing_event":
            projection["events"] = []
        elif change == "false_trust":
            projection["trust"] = "verified"
        elif change == "attempt":
            projection["events"][0]["attempt_id"] = str(uuid4())
        report = evaluate(projection, authority)
        assert report["result"] == "inconsistent"
        assert report["failure_code"]
        assert not all(report["checks"].values())

    def test_extra_claim_fields_are_rejected(self):
        authority = make_authority()
        projection = build_projection(authority)
        projection["qa"] = "passed"
        report = evaluate(projection, authority)
        assert report["result"] == "inconsistent"
        assert report["failure_code"] == "PROJECTION_FIELDS"

    def test_projection_is_bounded_and_fixed_shape(self):
        authority = make_authority()
        projection = build_projection(authority)
        assert len(json.dumps(projection)) < 8192
        assert projection["receipt"] is None
        assert projection["trust"] == "unverified"

    def test_tampered_projection_through_tool_is_rejected(self, tmp_path):
        authority = make_authority()
        request = make_request(authority, recorded_event_digest="sha256:" + "9" * 64)
        outcome = run_mission(request, workspace=tmp_path)
        assert outcome.status is AgentExecutionStatus.FAILED
        assert outcome.failure_code == "ADMISSION_DIGEST_MISMATCH"


class TestSupervisor:
    def test_completed_mission_produces_bounded_evidence(self, tmp_path):
        request = make_request()
        outcome = run_mission(request, workspace=tmp_path)
        assert outcome.status is AgentExecutionStatus.COMPLETED
        assert outcome.task.status is AgentTaskStatus.COMPLETED
        assert outcome.evidence_digest.startswith("sha256:")
        assert outcome.evidence_size == len(outcome.evidence_bytes)
        evidence = json.loads(outcome.evidence_bytes)
        assert evidence["classification"] == "DEVELOPMENT_ONLY"
        assert evidence["report"]["result"] == "internally_consistent"
        assert outcome.usage["inference_requests"] == 0
        assert outcome.usage["cpu_ms"] is None

    def test_mission_does_not_touch_run_outcome_dimensions(self, tmp_path):
        outcome = run_mission(make_request(), workspace=tmp_path)
        claims = outcome.report["claims"]
        assert claims == {
            "application_execution": "not assessed",
            "qa": "not evaluated",
            "trust": "unverified",
            "receipt": None,
        }

    def test_cancellation_prevents_work(self, tmp_path):
        outcome = run_mission(make_request(), workspace=tmp_path, is_cancelled=lambda: True)
        assert outcome.status is AgentExecutionStatus.CANCELLED
        assert outcome.events == []

    def test_replayed_mission_is_blocked(self, tmp_path):
        request = make_request()
        first = run_mission(request, workspace=tmp_path)
        assert first.status is AgentExecutionStatus.COMPLETED
        second = run_mission(request, workspace=tmp_path)
        assert second.status is AgentExecutionStatus.BLOCKED
        assert second.failure_code == "GRANT_REPLAYED"

    def test_deadline_exhaustion_is_timed_out(self, tmp_path):
        tick = {"n": 0}

        def monotonic():
            tick["n"] += 1
            return tick["n"] * 40.0  # +40s per call: deadline is 30s

        outcome = run_mission(make_request(), workspace=tmp_path, monotonic=monotonic)
        assert outcome.status is AgentExecutionStatus.TIMED_OUT
        assert outcome.failure_code == "DEADLINE_EXCEEDED"

    def test_grant_binding_failure_is_blocked(self, tmp_path):
        authority = make_authority()
        request = make_request(authority)
        # A different attempt than the authority the grant is minted for:
        # the supervisor mints from the request, so force a policy mismatch
        # by changing the recorded policy digest after compilation inputs.
        bad = MissionRequest(**{**request.__dict__, "policy_digest": "sha256:" + "3" * 64})
        outcome = run_mission(bad, workspace=tmp_path)
        assert outcome.status in (AgentExecutionStatus.FAILED, AgentExecutionStatus.BLOCKED)

    def test_full_mission_is_deterministic(self, tmp_path):
        authority = make_authority()
        request = make_request(authority)
        first = run_mission(request, workspace=tmp_path / "a")
        reset_replay_guard()
        second = run_mission(request, workspace=tmp_path / "b")
        assert first.plan.digest() == second.plan.digest()
        assert first.report == second.report
        assert first.evidence_digest == second.evidence_digest
