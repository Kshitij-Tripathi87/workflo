"""Tests for the development Docker bridge from v2 run leases to pytest."""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from workflo_schema.contracts.canonical import digest_of
from workflo_schema.contracts.dispatch import Admission, Assignment, Policy

from workflo_worker_host.control import LeaseCancelled
from workflo_worker_host.pytest_handler import DockerPytestHandler, RunnerPolicyError


IMAGE = "sha256:" + "a" * 64
SOURCE = "sha256:" + "b" * 64
ORG = str(uuid4())
REPO = "sample/project"


class FakeHostControl:
    def __init__(self, runner_id: str, project_id: str):
        self.runner_id = runner_id
        self.project_id = project_id
        self.acks = []

    async def acknowledge_teardown(self, assignment):
        self.acks.append(assignment.attempt_id)
        return {"host_stop_confirmed": True}


class FakeLease:
    def __init__(self, *, cancelled: bool = False, lost: bool = False):
        import asyncio

        self.cancelled_event = asyncio.Event()
        self.lost_event = asyncio.Event()
        if cancelled:
            self.cancelled_event.set()
        if lost:
            self.lost_event.set()
        self.artifacts = []
        self.completion = None
        self.failure = None
        self.completed_event = asyncio.Event()

    @property
    def cancelled(self):
        return self.cancelled_event.is_set()

    @property
    def lost(self):
        return self.lost_event.is_set()

    @property
    def completed(self):
        return self.completed_event.is_set()

    async def record_artifact(self, digest):
        self.artifacts.append(digest)
        return {"accepted": True}

    async def complete(self, qa, **fields):
        self.completion = {"qa": qa, **fields}
        self.completed_event.set()
        return {"teardown_required": True}

    async def fail(self, reason):
        self.failure = reason
        self.completed_event.set()
        return {"teardown_required": True}


class FakeSnapshot:
    def digest(self):
        return SOURCE


class FakeReport:
    def __init__(
        self,
        *,
        exit_code=0,
        total=2,
        passed=2,
        failed=0,
        skipped=0,
        timed_out=False,
        collection_error=None,
        test_results=None,
        test_results_truncated=False,
    ):
        self.pytest_exit_code = exit_code
        self.pytest_timed_out = timed_out
        self.total = total
        self.passed = passed
        self.failed = failed
        self.skipped = skipped
        self.collection_error = collection_error
        self.test_results = test_results or []
        self.test_results_truncated = test_results_truncated
        self.duration_seconds = 1.25

    def model_dump(self, mode="python"):
        return {
            "pytest_exit_code": self.pytest_exit_code,
            "pytest_timed_out": self.pytest_timed_out,
            "total": self.total,
            "passed": self.passed,
            "failed": self.failed,
            "skipped": self.skipped,
            "collection_error": self.collection_error,
            "duration_seconds": self.duration_seconds,
            "test_results": self.test_results,
            "test_results_truncated": self.test_results_truncated,
        }


class FakeReceipt:
    def __init__(self, *, removed=True):
        self.teardown_proof = SimpleNamespace(
            container_removed=removed,
            filesystem_removed=removed,
            filesystem_wipe_method="host_rmtree",
        )
        self.canary_check = SimpleNamespace(
            request_succeeded=False,
            error="Network is unreachable",
        )

    def model_dump(self, mode="python"):
        return {
            "teardown_proof": {
                "container_removed": self.teardown_proof.container_removed,
                "filesystem_removed": self.teardown_proof.filesystem_removed,
            },
            "canary_check": {
                "request_succeeded": self.canary_check.request_succeeded,
                "error": self.canary_check.error,
            },
        }


class FakeRun:
    def __init__(self, report: FakeReport, *, success=True, cancelled=False, removed=True):
        self.report = report
        self.success = success
        self.cancelled = cancelled
        self.error = None
        self.receipt = FakeReceipt(removed=removed)


class FakeExecutor:
    def __init__(self, result, observed):
        self.result = result
        self.observed = observed

    def run(self, spec, cancel_event=None):
        self.observed["spec"] = spec
        self.observed["cancel_event"] = cancel_event
        return self.result


def assignment_pair():
    runner_id, project_id, pool = uuid4(), uuid4(), uuid4()
    policy = Policy(
        schema_version="2",
        repository=REPO,
        profile="python-pytest@1.0.0",
        image=IMAGE,
        pool=pool,
        queue_limit=10,
        timeout_seconds=120,
    )
    request = Admission(
        schema_version="2",
        project_id=project_id,
        repository=REPO,
        commit="c" * 40,
        policy_digest=digest_of(policy.model_dump(mode="json")),
        profile=policy.profile,
        pool=pool,
    )
    assignment = Assignment(
        schema_version="2",
        runner_id=runner_id,
        project_id=project_id,
        org_id=ORG,
        run_id=uuid4(),
        attempt_id=uuid4(),
        lease_id=uuid4(),
        generation=1,
        expires_at="2099-01-01T00:00:00+00:00",
        heartbeat_seconds=15,
        nonce="fixture-nonce",
        request=request,
        policy=policy,
        strict_eligible=False,
    )
    return assignment, policy


def make_handler(tmp_path, assignment, result, *, source_stager=None):
    root = tmp_path / f"local-checkout-{assignment.run_id}"
    root.mkdir()
    scratch = tmp_path / "scratch"
    host = FakeHostControl(str(assignment.runner_id), str(assignment.project_id))
    observed = {}
    factory_calls = []

    def executor_factory(**kwargs):
        factory_calls.append(kwargs)
        return FakeExecutor(result, observed)

    @contextmanager
    def default_stager(
        _assignment, *, repository, root, scratch, policy_digest, cancel_event
    ):
        assert repository == REPO
        assert root == tmp_path / f"local-checkout-{assignment.run_id}"
        assert policy_digest == assignment.request.policy_digest
        scratch.mkdir(parents=True, exist_ok=True)
        staged = scratch / "staged-source"
        staged.mkdir()
        try:
            yield staged, FakeSnapshot()
        finally:
            import shutil

            shutil.rmtree(staged, ignore_errors=True)

    handler = DockerPytestHandler(
        host_control=host,
        org_id=ORG,
        policy_digest=assignment.request.policy_digest,
        repository_roots={REPO: root},
        scratch=scratch,
        worker_image_ref="workflo-worker:dev",
        worker_image_digest=IMAGE,
        allow_development_docker=True,
        image_inspector=lambda _ref: IMAGE,
        source_stager=source_stager or default_stager,
        executor_factory=executor_factory,
    )
    return handler, host, observed, factory_calls, scratch


def test_development_handler_persists_pass_and_acks_only_after_source_cleanup(tmp_path):
    async def scenario():
        assignment, _ = assignment_pair()
        case_result = SimpleNamespace(
            nodeid="tests/test_example.py::test_happy_path",
            status="passed",
            duration_ms=25,
            model_dump=lambda mode="python": {
                "nodeid": "tests/test_example.py::test_happy_path",
                "status": "passed",
                "duration_ms": 25,
            },
        )
        result = FakeRun(
            FakeReport(test_results=[case_result], test_results_truncated=True)
        )
        handler, host, observed, factory_calls, scratch = make_handler(
            tmp_path, assignment, result
        )
        lease = FakeLease()

        await handler(assignment, lease)

        assert observed["spec"].run_spec["workflo_run_id"] == str(assignment.run_id)
        assert observed["spec"].run_spec["workflo_source_commit"] == assignment.request.commit
        assert observed["spec"].run_spec["workflo_policy_digest"] == assignment.request.policy_digest
        assert observed["spec"].timeout_seconds == 120
        assert factory_calls == [{"worker_image": IMAGE, "tmpfs_size_mb": 512}]
        assert lease.completion["qa"] == "pass"
        assert lease.completion["pytest_exit_code"] == 0
        assert lease.completion["total"] == 2
        assert lease.completion["passed"] == 2
        assert lease.completion["failed"] == 0
        assert lease.completion["duration_ms"] == 1250
        assert lease.completion["test_results"] == [
            {
                "nodeid": "tests/test_example.py::test_happy_path",
                "status": "passed",
                "duration_ms": 25,
            }
        ]
        assert lease.completion["test_results_truncated"] is True
        assert lease.completion["source_digest"] == SOURCE
        assert lease.completion["image_digest"] == IMAGE
        assert len(lease.artifacts) == 3
        assert host.acks == [assignment.attempt_id]
        assert not list(scratch.glob("staged-source"))

    asyncio.run(scenario())


def test_development_handler_classifies_real_pytest_failure_as_qa_fail(tmp_path):
    async def scenario():
        assignment, _ = assignment_pair()
        report = FakeReport(exit_code=1, total=2, passed=1, failed=1)
        result = FakeRun(report, success=False)
        handler, host, _, _, _ = make_handler(tmp_path, assignment, result)
        lease = FakeLease()

        await handler(assignment, lease)

        assert lease.completion["qa"] == "fail"
        assert lease.completion["pytest_exit_code"] == 1
        assert lease.completion["failed"] == 1
        assert host.acks == [assignment.attempt_id]

    asyncio.run(scenario())


def test_development_handler_never_passes_zero_tests_or_timeout(tmp_path):
    async def scenario():
        empty_assignment, _ = assignment_pair()
        empty = FakeRun(
            FakeReport(exit_code=5, total=0, passed=0, failed=0, collection_error="no tests"),
            success=False,
        )
        handler, host, _, _, _ = make_handler(tmp_path, empty_assignment, empty)
        lease = FakeLease()
        await handler(empty_assignment, lease)
        assert lease.completion["qa"] == "inconclusive"
        assert host.acks == [empty_assignment.attempt_id]

        timeout_assignment, _ = assignment_pair()
        timeout = FakeRun(
            FakeReport(exit_code=-1, total=1, passed=0, failed=0, timed_out=True,
                       collection_error="pytest timeout"),
            success=False,
        )
        handler2, host2, _, _, _ = make_handler(tmp_path, timeout_assignment, timeout)
        lease2 = FakeLease()
        await handler2(timeout_assignment, lease2)
        assert lease2.completion["qa"] == "inconclusive"
        assert lease2.completion["pytest_timed_out"] is True
        assert host2.acks == [timeout_assignment.attempt_id]

    asyncio.run(scenario())


def test_cancelled_assignment_does_not_start_executor_and_host_acks(tmp_path):
    async def scenario():
        assignment, _ = assignment_pair()
        result = FakeRun(FakeReport())
        handler, host, observed, factory_calls, scratch = make_handler(
            tmp_path, assignment, result
        )
        lease = FakeLease(cancelled=True)

        await handler(assignment, lease)

        assert factory_calls == []
        assert "spec" not in observed
        assert lease.completion is None
        assert lease.failure is None
        assert host.acks == [assignment.attempt_id]
        assert not list(scratch.glob("staged-source"))

    asyncio.run(scenario())


def test_source_failure_is_reported_and_finalized_only_by_host_key(tmp_path):
    async def scenario():
        assignment, _ = assignment_pair()

        @contextmanager
        def rejected(*args, **kwargs):
            raise ValueError("could not read pinned Git revision")
            yield

        result = FakeRun(FakeReport())
        handler, host, _, factory_calls, _ = make_handler(
            tmp_path, assignment, result, source_stager=rejected
        )
        lease = FakeLease()

        await handler(assignment, lease)

        assert factory_calls == []
        assert lease.failure == "invalid_source"
        assert lease.completion is None
        assert host.acks == [assignment.attempt_id]

    asyncio.run(scenario())


def test_handler_refuses_policy_mismatch_without_running_executor(tmp_path):
    async def scenario():
        assignment, _ = assignment_pair()
        result = FakeRun(FakeReport())
        handler, host, _, factory_calls, _ = make_handler(
            tmp_path, assignment, result
        )
        lease = FakeLease()
        assignment = assignment.model_copy(
            update={"policy": assignment.policy.model_copy(update={"image": "sha256:" + "d" * 64})}
        )

        await handler(assignment, lease)

        assert factory_calls == []
        assert lease.failure == "policy_denied"
        assert host.acks == [assignment.attempt_id]

    asyncio.run(scenario())


def test_handler_does_not_ack_when_teardown_cannot_be_verified(tmp_path):
    async def scenario():
        assignment, _ = assignment_pair()
        result = FakeRun(FakeReport(), success=False, removed=False)
        handler, host, _, _, _ = make_handler(tmp_path, assignment, result)
        lease = FakeLease()

        with pytest.raises(RuntimeError, match="teardown could not be independently confirmed"):
            await handler(assignment, lease)

        assert lease.completion is None
        assert host.acks == []

    asyncio.run(scenario())


def test_handler_requires_explicit_development_mode(tmp_path):
    assignment, _ = assignment_pair()
    host = FakeHostControl(str(assignment.runner_id), str(assignment.project_id))
    with pytest.raises(RunnerPolicyError, match="explicitly enabled"):
        DockerPytestHandler(
            host_control=host,
            org_id=ORG,
            policy_digest=assignment.request.policy_digest,
            repository_roots={REPO: tmp_path},
            scratch=tmp_path / "scratch",
            worker_image_ref="workflo-worker:dev",
            worker_image_digest=IMAGE,
        )
