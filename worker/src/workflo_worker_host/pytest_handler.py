"""Development-only adapter from v2 runner assignments to SandboxExecutor.

The strict production runner remains the Firecracker/KVM host implementation.
This adapter is an opt-in development bridge for a locally authorized Git
checkout and a locally pinned Docker worker image. It never fetches a remote
repository, derives a path from untrusted assignment text, or passes signing
keys into a guest container.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import subprocess
import threading
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from pathlib import Path
from uuid import uuid4

from workflo_schema.contracts.canonical import digest_of, sha256_digest
from workflo_schema.contracts.dispatch import Assignment

from workflo_worker_host.control import (
    ControlClient,
    LeaseCancelled,
    LeaseLost,
    LeaseSession,
    LeaseUnavailable,
)

logger = logging.getLogger(__name__)


class RunnerPolicyError(RuntimeError):
    """The assignment is outside this host's independently configured policy."""


class DockerPytestHandler:
    """Run the sole approved pytest profile on a host-pinned Docker image.

    Args:
        host_control:
            A separate ControlClient constructed with the enrolled HOST key.
            It is used only for the final Stop acknowledgement. Never pass this
            client or its key to the sandbox/guest process.
        repository_roots:
            Explicit mapping from the admitted repository slug to a local,
            pre-fetched Git checkout. The repository slug is only a lookup key;
            it is never converted to a filesystem path or remote URL.
        scratch:
            Private directory for the exact Git-blob snapshot. It must be
            outside customer repository worktrees and should be mode 0700.
        worker_image_ref:
            Local Docker image reference used only for an image-ID inspection.
        worker_image_digest:
            Independently pinned immutable local Docker image ID
            (sha256:<64 lowercase hex>). The executor receives this digest,
            not a mutable tag.
        allow_development_docker:
            Must be explicitly True. Assignment.strict_eligible is always
            False in this API version; Docker must never be presented as strict
            production guest isolation.
    """

    def __init__(
        self,
        *,
        host_control: ControlClient,
        org_id: str,
        policy_digest: str,
        repository_roots: Mapping[str, Path],
        scratch: Path,
        worker_image_ref: str,
        worker_image_digest: str,
        allow_development_docker: bool = False,
        tmpfs_size_mb: int = 512,
        image_inspector: Callable[[str], str] | None = None,
        source_stager: Callable[..., AbstractContextManager] | None = None,
        executor_factory: Callable[..., object] | None = None,
    ):
        if not allow_development_docker:
            raise RunnerPolicyError(
                "Docker execution is disabled unless development mode is explicitly enabled"
            )
        if os.getenv("PRODUCTION", "").strip().lower() in {"1", "true", "yes"} or (
            os.getenv("ENVIRONMENT", "development").strip().lower()
            in {"prod", "production"}
        ):
            raise RunnerPolicyError(
                "The Docker QA adapter is development-only and cannot run in production"
            )
        if not worker_image_ref:
            raise RunnerPolicyError("a local worker image reference is required")
        if (
            len(worker_image_digest) != 71
            or not worker_image_digest.startswith("sha256:")
            or any(ch not in "0123456789abcdef" for ch in worker_image_digest[7:])
        ):
            raise RunnerPolicyError(
                "worker image digest must be a pinned sha256 image ID"
            )
        if not policy_digest.startswith("sha256:") or len(policy_digest) != 71:
            raise RunnerPolicyError("a pinned policy digest is required")
        if str(host_control.project_id) == "" or str(host_control.runner_id) == "":
            raise RunnerPolicyError(
                "host control client must be bound to an enrolled runner"
            )

        self.host_control = host_control
        self.org_id = str(org_id)
        self.runner_id = str(host_control.runner_id)
        self.project_id = str(host_control.project_id)
        self.policy_digest = policy_digest
        self.repository_roots = {
            name: Path(root) for name, root in repository_roots.items()
        }
        self.scratch = Path(scratch)
        self.worker_image_ref = worker_image_ref
        self.worker_image_digest = worker_image_digest
        self.tmpfs_size_mb = tmpfs_size_mb
        self.image_inspector = image_inspector or self._inspect_image
        self.source_stager = source_stager
        self.executor_factory = executor_factory

    @staticmethod
    def _inspect_image(image_ref: str) -> str:
        result = subprocess.run(
            ["docker", "image", "inspect", "--format", "{{.Id}}", image_ref],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if result.returncode != 0:
            raise RunnerPolicyError("the locally pinned worker image is unavailable")
        return result.stdout.strip()

    def _validate(self, assignment: Assignment) -> Path:
        if assignment.strict_eligible is not False:
            raise RunnerPolicyError("unexpected strict-eligibility value")
        if (
            str(assignment.org_id) != self.org_id
            or str(assignment.runner_id) != self.runner_id
            or str(assignment.project_id) != self.project_id
        ):
            raise RunnerPolicyError(
                "assignment principal differs from local runner pins"
            )
        if (
            assignment.request.policy_digest != self.policy_digest
            or digest_of(assignment.policy.model_dump(mode="json"))
            != self.policy_digest
        ):
            raise RunnerPolicyError(
                "assignment policy digest differs from local policy pin"
            )
        if assignment.policy.image != self.worker_image_digest:
            raise RunnerPolicyError(
                "admitted image differs from the locally pinned worker image"
            )
        if self.image_inspector(self.worker_image_ref) != self.worker_image_digest:
            raise RunnerPolicyError(
                "local Docker image ID does not match the admitted image digest"
            )
        if assignment.policy.profile != "python-pytest@1.0.0":
            raise RunnerPolicyError(
                "only python-pytest@1.0.0 is enabled by this adapter"
            )
        root = self.repository_roots.get(assignment.request.repository)
        if root is None:
            raise RunnerPolicyError(
                "repository is not in the host's explicit local allowlist"
            )
        if root.is_symlink() or not root.is_absolute() or not root.is_dir():
            raise RunnerPolicyError(
                "configured repository root must be an absolute real directory"
            )
        if self.scratch.is_symlink() or not self.scratch.is_absolute():
            raise RunnerPolicyError(
                "scratch directory must be absolute and must not be a symlink"
            )
        self.scratch.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            self.scratch.chmod(0o700)
        except OSError:
            raise RunnerPolicyError(
                "could not secure private source staging directory"
            ) from None
        return root

    def _stager(self):
        if self.source_stager is not None:
            return self.source_stager
        from sandbox_runtime.pinned_source import stage_assigned_source

        return stage_assigned_source

    def _executor(self):
        if self.executor_factory is not None:
            return self.executor_factory(
                worker_image=self.worker_image_digest,
                tmpfs_size_mb=self.tmpfs_size_mb,
            )
        from workflo_executor import SandboxExecutor

        return SandboxExecutor(
            worker_image=self.worker_image_digest,
            tmpfs_size_mb=self.tmpfs_size_mb,
        )

    async def _watch_lease(
        self,
        lease: LeaseSession,
        cancel_event: threading.Event,
        stop: asyncio.Event,
    ) -> None:
        cancelled = asyncio.create_task(lease.cancelled_event.wait())
        lost = asyncio.create_task(lease.lost_event.wait())
        stopped = asyncio.create_task(stop.wait())
        shutdown = (
            asyncio.create_task(lease.shutdown_event.wait())
            if lease.shutdown_event is not None
            else None
        )
        waits = {cancelled, lost, stopped}
        if shutdown is not None:
            waits.add(shutdown)
        try:
            done, _ = await asyncio.wait(waits, return_when=asyncio.FIRST_COMPLETED)
            if cancelled in done or lost in done or lease.cancelled or lease.lost:
                cancel_event.set()
            if (shutdown is not None and shutdown in done) or lease.shutdown_requested:
                cancel_event.set()
        finally:
            tasks = (cancelled, lost, stopped) + ((shutdown,) if shutdown else ())
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _acknowledge(self, assignment: Assignment) -> dict:
        return await self.host_control.acknowledge_teardown(assignment)

    async def _fail_before_execution(
        self, assignment: Assignment, lease: LeaseSession, reason: str
    ) -> None:
        try:
            await lease.fail(reason)
        except (LeaseCancelled, LeaseLost, LeaseUnavailable):
            # The Control Plane already fenced/cancelled the attempt. The
            # separately authenticated host still reports local teardown.
            pass
        await self._acknowledge(assignment)

    async def __call__(self, assignment: Assignment, lease: LeaseSession) -> None:
        """Handle one preflighted assignment. Called by ControlClient.serve()."""
        try:
            root = self._validate(assignment)
        except RunnerPolicyError:
            await self._fail_before_execution(assignment, lease, "policy_denied")
            return

        cancel_event = threading.Event()
        watcher_stop = asyncio.Event()
        watcher = asyncio.create_task(
            self._watch_lease(lease, cancel_event, watcher_stop)
        )
        result = None
        source_digest = ""
        try:
            if lease.cancelled or lease.lost or lease.shutdown_requested:
                raise LeaseCancelled("assignment stopped before source acquisition")
            stager = self._stager()

            def stage_and_execute():
                with stager(
                    assignment,
                    repository=assignment.request.repository,
                    root=root,
                    scratch=self.scratch,
                    policy_digest=self.policy_digest,
                    cancel_event=cancel_event,
                ) as (staged_source, snapshot):
                    staged_digest = snapshot.digest()
                    if cancel_event.is_set() or lease.cancelled or lease.lost:
                        raise LeaseCancelled(
                            "assignment was cancelled during source acquisition"
                        )

                    from workflo_schema.sandbox import SandboxSpec

                    spec = SandboxSpec(
                        sandbox_id=f"wf-{assignment.run_id.hex[:12]}-{uuid4().hex[:8]}",
                        repo_url="https://source-pinned.invalid/no-remote-fetch",
                        repo_path=str(staged_source),
                        run_spec={
                            "goal": "security",
                            "markers": [],
                            "probe_groups": ["surface"],
                            "workflo_run_id": str(assignment.run_id),
                            "workflo_attempt_id": str(assignment.attempt_id),
                            "workflo_source_commit": assignment.request.commit,
                            "workflo_policy_digest": self.policy_digest,
                            "workflo_source_digest": staged_digest,
                        },
                        timeout_seconds=assignment.policy.timeout_seconds,
                        memory_mb=2048,
                        cpu_cores=2.0,
                        dependency_install=False,
                    )
                    executor = self._executor()
                    staged_result = executor.run(
                        spec,
                        cancel_event=cancel_event,
                    )
                    return staged_digest, staged_result

            # Git subprocesses and snapshot writes can block for tens of
            # seconds. Keep heartbeat/cancellation coroutines runnable while
            # the staging context and its cleanup execute on a worker thread.
            source_digest, result = await asyncio.to_thread(stage_and_execute)

            # The source TemporaryDirectory has been removed before any host
            # teardown acknowledgement is issued.
            if result is None:
                raise RuntimeError("executor returned no run result")
            proof = result.receipt.teardown_proof
            if not proof.container_removed or not proof.filesystem_removed:
                raise RuntimeError(
                    "sandbox or filesystem teardown could not be independently confirmed"
                )

            if result.cancelled or lease.cancelled or lease.shutdown_requested:
                if (
                    lease.shutdown_requested
                    and not lease.cancelled
                    and not lease.lost
                    and not lease.completed
                ):
                    # Move the leased attempt to TEARDOWN before the separate
                    # host identity acknowledges the verified local cleanup.
                    await lease.fail("worker_unavailable")
                await self._acknowledge(assignment)
                return
            if lease.lost:
                # Local teardown is complete. The host acknowledgement lets
                # the Control Plane reconcile a stale lease if it has expired.
                await self._acknowledge(assignment)
                return

            report = result.report
            canary = result.receipt.canary_check

            # Reports and receipts contain measured floating-point telemetry.
            # The canonical contract intentionally rejects floats; these two
            # fields are artifact-byte digests, not policy/model canonical
            # digests. Serialize deterministically, then hash the exact bytes.
            report_bytes = json.dumps(
                report.model_dump(mode="json"),
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
            ).encode("utf-8")
            receipt_bytes = json.dumps(
                result.receipt.model_dump(mode="json"),
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
            ).encode("utf-8")
            report_digest = sha256_digest(report_bytes)
            receipt_digest = sha256_digest(receipt_bytes)

            qa = "inconclusive"
            if (
                report.pytest_exit_code == 1
                and report.total > 0
                and report.failed > 0
                and not report.pytest_timed_out
            ):
                qa = "fail"
            elif (
                result.success
                and report.pytest_exit_code == 0
                and report.total > 0
                and report.failed == 0
                and not report.collection_error
                and not report.pytest_timed_out
                and canary.request_succeeded is False
                and canary.error
                and "not checked" not in canary.error.lower()
            ):
                qa = "pass"

            await lease.record_artifact(source_digest)
            await lease.record_artifact(report_digest)
            await lease.record_artifact(receipt_digest)
            await lease.complete(
                qa,
                source_digest=source_digest,
                image_digest=self.worker_image_digest,
                report_digest=report_digest,
                receipt_digest=receipt_digest,
                pytest_exit_code=(
                    report.pytest_exit_code
                    if report.pytest_exit_code is not None
                    else -1
                ),
                pytest_timed_out=report.pytest_timed_out,
                total=report.total,
                passed=report.passed,
                failed=report.failed,
                skipped=report.skipped,
                duration_ms=max(0, int(report.duration_seconds * 1000)),
                test_results=[
                    item.model_dump(mode="json") for item in report.test_results
                ],
                test_results_truncated=report.test_results_truncated,
            )
            await self._acknowledge(assignment)
        except LeaseCancelled:
            cancel_event.set()
            if (
                lease.shutdown_requested
                and not lease.cancelled
                and not lease.lost
                and not lease.completed
            ):
                await lease.fail("worker_unavailable")
            await self._acknowledge(assignment)
        except LeaseLost:
            cancel_event.set()
            # The host can attempt a fenced cleanup acknowledgement. If the
            # lease is not yet expired, the Control Plane will reject it and
            # its reaper remains responsible for state reconciliation.
            try:
                await self._acknowledge(assignment)
            except Exception:
                pass
        except Exception as exc:
            logger.exception(
                "Workflo development pytest handler failed",
                extra={
                    "run_id": str(assignment.run_id),
                    "attempt_id": str(assignment.attempt_id),
                    "error_type": type(exc).__name__,
                },
            )
            cancel_event.set()
            if result is None:
                # SourceRejected is deliberately local to sandbox-runtime.
                # Classify the acquisition failure by its public error text
                # without importing that optional package on control-only hosts.
                reason = (
                    "invalid_source"
                    if any(
                        marker in str(exc).lower()
                        for marker in (
                            "source",
                            "revision",
                            "git",
                            "commit",
                            "submodule",
                            "lfs",
                        )
                    )
                    else "worker_unavailable"
                )
                if lease.cancelled or lease.lost:
                    try:
                        await self._acknowledge(assignment)
                    except Exception:
                        pass
                    return
                if lease.shutdown_requested:
                    if not lease.completed:
                        await lease.fail("worker_unavailable")
                    await self._acknowledge(assignment)
                    return
                await self._fail_before_execution(assignment, lease, reason)
                return

            proof = result.receipt.teardown_proof
            if proof.container_removed and proof.filesystem_removed:
                # Do not fabricate QA. A bounded operational failure can
                # still be closed only after independently verified cleanup.
                try:
                    if not lease.cancelled and not lease.lost and not lease.completed:
                        await lease.fail("worker_unavailable")
                except Exception:
                    pass
                try:
                    await self._acknowledge(assignment)
                except Exception:
                    pass
                return
            raise
        finally:
            watcher_stop.set()
            await watcher
