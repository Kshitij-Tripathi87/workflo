"""Authenticated control-plane client and lease-bound Firecracker consumer."""

from __future__ import annotations

import asyncio
from base64 import urlsafe_b64encode
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic
from typing import Callable, Literal, Protocol
from uuid import uuid4

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from workflo_schema.contracts.canonical import canonical_bytes, digest_matches
from workflo_schema.contracts.common import utc_now_ms
from workflo_schema.contracts.m1_evidence import GuestManifest, WorkerEvidence
from workflo_schema.contracts.m1_lease import (
    CLAIM_AUDIENCE, CLAIM_PATH, RunnerLease, WorkerCompletion, WorkerCompletionRequest, WorkerHeartbeat,
)
from workflo_schema.m1_files import publish_once
from workflo_worker_host.assignment import SandboxAssignmentV1
from workflo_worker_host.m1_assignment import LocalGuestImage, VerifiedClaim, verify_claim
from workflo_worker_host.m1_source import PYTEST_PROFILE, SourceRejected, StagedSource, stage_source
from workflo_worker_host.manager import SandboxHandle, SandboxManager, SandboxState
from workflo_worker_host.protocol import GuestMessageType


class RunnerTransportError(RuntimeError):
    pass


class RunnerRequestError(RuntimeError):
    pass


class LeaseLost(RuntimeError):
    pass


def _b64(data: bytes) -> str:
    return urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


class M1RunnerClient:
    def __init__(self, origin: str, runner_id: str, key: Ed25519PrivateKey, *, transport=None):
        url = httpx.URL(origin)
        if url.scheme != "https" or not url.host or url.userinfo or url.path != "/" or url.query or url.fragment:
            raise ValueError("The runner requires an HTTPS control-plane origin")
        self.runner_id = runner_id
        self._key = key
        self._http = httpx.AsyncClient(base_url=url, timeout=5, follow_redirects=False, trust_env=False, transport=transport)

    async def aclose(self) -> None:
        await self._http.aclose()

    def _signed_header(self, path: str, body: bytes | None) -> str:
        now = int(datetime.now(timezone.utc).timestamp())
        header = _b64(b'{"alg":"EdDSA","typ":"workflo-runner+jwt"}')
        claims = {"sub": self.runner_id, "aud": CLAIM_AUDIENCE, "method": "POST", "path": path,
                  "iat": now, "exp": now + 60, "jti": uuid4().hex}
        if body is not None:
            claims["body_digest"] = "sha256:" + sha256(body).hexdigest()
        message = f"{header}.{_b64(canonical_bytes(claims))}"
        return f"Runner {message}.{_b64(self._key.sign(message.encode('ascii')))}"

    async def post(self, path: str, body: bytes | None = None) -> dict | None:
        headers = {"Authorization": self._signed_header(path, body)}
        if body is not None:
            headers["Content-Type"] = "application/json"
        try:
            async with asyncio.timeout(8):
                async with self._http.stream("POST", path, headers=headers, content=body) as response:
                    if response.status_code == 204 and path == CLAIM_PATH:
                        return None
                    if response.status_code != 200:
                        raise RunnerRequestError(f"Control plane rejected the runner request (HTTP {response.status_code})")
                    payload = bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=65536):
                        payload.extend(chunk)
                        if len(payload) > 1024 * 1024:
                            raise RunnerRequestError("Control-plane response exceeded the assignment limit")
        except (httpx.TransportError, TimeoutError):
            raise RunnerTransportError("The runner lost contact with the control plane") from None
        try:
            decoded = json.loads(payload)
        except ValueError:
            raise RunnerRequestError("Invalid control-plane response") from None
        if not isinstance(decoded, dict):
            raise RunnerRequestError("Invalid control-plane response")
        return decoded


class M1Worker:
    """A one-attempt runner loop with a mandatory, locally configured executor."""

    def __init__(
        self, client: M1RunnerClient, *, project_id: str, assignment_keys: dict[str, Ed25519PublicKey],
        execute: Callable[[VerifiedClaim, Callable[[], bool]], WorkerCompletion], heartbeat_seconds: float = 30,
        evidence_spool: Path | None = None,
    ):
        if not assignment_keys or not callable(execute) or not 0 < heartbeat_seconds <= 60:
            raise ValueError("The worker requires trusted assignment keys, an executor, and a bounded heartbeat interval")
        self._client = client
        self._project_id = project_id
        self._keys = dict(assignment_keys)
        self._execute = execute
        self._heartbeat_seconds = heartbeat_seconds
        if evidence_spool is not None and (not evidence_spool.is_absolute() or not evidence_spool.is_dir()):
            raise ValueError("Evidence spool must be an existing absolute directory")
        self._evidence_spool = evidence_spool

    async def run_once(self) -> dict | None:
        envelope = await self._client.post(CLAIM_PATH)
        if envelope is None:
            return None
        verified = verify_claim(envelope, project_id=self._project_id, runner_id=self._client.runner_id, trusted_keys=self._keys)
        assignment = verified.assignment
        lease = assignment.lease
        expires_at = datetime.fromisoformat(lease.lease_expires_at)
        deadline = monotonic() + (expires_at - datetime.now(timezone.utc)).total_seconds()
        sequence = 0
        stop = Event()

        def should_stop() -> bool:
            return stop.is_set() or monotonic() >= deadline or datetime.now(timezone.utc) >= expires_at

        async def heartbeat() -> None:
            nonlocal sequence, expires_at, deadline
            if should_stop():
                raise LeaseLost("Runner lease expired before renewal")
            sequence += 1
            payload = WorkerHeartbeat(fencing_token=lease.fencing_token, sequence=sequence)
            data = await self._client.post(f"/v2/attempts/{assignment.attempt_id}/heartbeat", canonical_bytes(payload.model_dump()))
            if should_stop():
                raise LeaseLost("Heartbeat response arrived after the local lease deadline")
            if not data or data.get("fencing_token") != lease.fencing_token or data.get("cancel_requested") is not False:
                raise LeaseLost("Runner no longer holds the execution lease")
            try:
                renewed = RunnerLease.model_validate({key: data.get(key) for key in ("fencing_token", "lease_expires_at")})
                expires_at = datetime.fromisoformat(renewed.lease_expires_at)
                deadline = monotonic() + (expires_at - datetime.now(timezone.utc)).total_seconds()
            except ValueError:
                raise LeaseLost("Control plane returned an invalid lease deadline") from None
            if should_stop():
                raise LeaseLost("Control plane returned an expired lease")

        await heartbeat()  # Confirm ownership at the control plane before provisioning.
        execution = asyncio.create_task(asyncio.to_thread(self._execute, verified, should_stop))
        try:
            while not execution.done():
                remaining = min(deadline - monotonic(), (expires_at - datetime.now(timezone.utc)).total_seconds())
                if remaining <= 0:
                    raise LeaseLost("Runner lease expired during execution")
                await asyncio.wait({execution}, timeout=min(self._heartbeat_seconds, remaining / 3))
                if not execution.done():
                    await heartbeat()
            result = execution.result()
        except BaseException:
            stop.set()
            try:
                await asyncio.shield(execution)  # Let the host finish teardown on lost authority.
            except Exception:
                pass
            raise
        if should_stop():
            raise LeaseLost("Runner lease expired before completion")

        completion = WorkerCompletionRequest(
            fencing_token=lease.fencing_token, sequence=sequence + 1, result=result,
        )
        body = canonical_bytes(completion.model_dump(mode="json"))
        path = f"/v2/attempts/{assignment.attempt_id}/complete"
        try:
            recorded = await self._client.post(path, body)
        except RunnerTransportError:
            # A fresh request nonce can replay the identical completion if the response was lost.
            recorded = await self._client.post(path, body)
        if self._evidence_spool is not None and result.evidence is not None:
            if recorded != {"attempt_id": assignment.attempt_id, "completion_status": "recorded"}:
                raise RunnerRequestError("Could not confirm evidence was recorded for the active attempt")
            await asyncio.to_thread(publish_once, self._evidence_spool / f"{assignment.run_id}.json",
                                    result.evidence.canonical())
        return recorded


@dataclass(frozen=True)
class GuestWorkloadResult:
    qa_verdict: Literal["pass", "fail", "inconclusive", "not_run"]
    evidence_digest: str
    guest_manifest: GuestManifest | None = None


class GuestAdapter(Protocol):
    def stage(self, claim: VerifiedClaim) -> AbstractContextManager[StagedSource]: ...

    def collect(self, manager: SandboxManager, handle: SandboxHandle, source: StagedSource,
                should_stop: Callable[[], bool]) -> GuestWorkloadResult: ...


class PinnedRepositoryAdapter:
    """Resolve operator-owned mirrors by project and deliver a read-only Git artifact."""

    def __init__(self, mirrors: dict[tuple[str, str], Path], staging_dir: Path):
        if not mirrors or not staging_dir.is_absolute() or any(not path.is_absolute() for path in mirrors.values()):
            raise ValueError("Pinned source requires absolute operator-configured mirror and staging paths")
        self._mirrors = dict(mirrors)
        self._staging_dir = staging_dir

    @contextmanager
    def stage(self, claim: VerifiedClaim):
        assignment = claim.assignment
        if (assignment.profile.id, assignment.profile.version) != PYTEST_PROFILE:
            raise SourceRejected("The guest does not implement the signed execution profile")
        mirror = self._mirrors.get((assignment.project_id, assignment.source.repository))
        if mirror is None:
            raise SourceRejected("No source mirror is approved for this project and repository")
        with TemporaryDirectory(prefix="m1-source-", dir=self._staging_dir) as directory:
            yield stage_source(mirror, assignment.source.commit, Path(directory) / "source.img")

    def collect(self, manager: SandboxManager, handle: SandboxHandle, source: StagedSource,
                should_stop: Callable[[], bool]) -> GuestWorkloadResult:
        expires_at = datetime.fromisoformat(handle.capability_expires_at)
        deadline = monotonic() + (expires_at - datetime.now(timezone.utc)).total_seconds()
        while not should_stop() and monotonic() < deadline:
            message = manager.receive_guest_frame(handle, timeout=min(1.0, max(0, deadline - monotonic())))
            if message is None or message.message_type is GuestMessageType.LIFECYCLE_HEARTBEAT:
                continue
            if message.message_type is not GuestMessageType.EVIDENCE_MANIFEST_SUBMITTED:
                raise SourceRejected("Guest did not submit a pinned workload report")
            return self._verify_report(handle, source, message.payload)
        raise SourceRejected("Guest report did not arrive within the active workload lease")

    @staticmethod
    def _verify_report(handle: SandboxHandle, source: StagedSource, payload: dict) -> GuestWorkloadResult:
        manifest = payload.get("manifest")
        fingerprint = payload.get("manifest_digest")
        if (not isinstance(manifest, dict) or not isinstance(fingerprint, str)
            or not digest_matches(fingerprint, manifest)
            or manifest.get("attempt_id") != handle.attempt_id or manifest.get("sandbox_id") != handle.sandbox_id
            or manifest.get("capability_digest") != handle.capability_digest):
            raise SourceRejected("Guest evidence does not bind the active capability")
        typed = GuestManifest.model_validate_json(canonical_bytes(manifest))
        report = typed.workload_result
        if report.source != source.spec or typed.digest() != fingerprint:
            raise SourceRejected("Guest evidence does not bind the staged source and output limits")
        return GuestWorkloadResult(qa_verdict=report.qa_verdict, evidence_digest=fingerprint, guest_manifest=typed)


class FirecrackerM1Executor:
    """Prepare approved source, provision a strict VM and collect its report."""

    def __init__(
        self, images: dict[str, LocalGuestImage],
        manager_factory: Callable[[Callable[[SandboxAssignmentV1], bool], Callable[[], bool]], SandboxManager],
        guest_adapter: GuestAdapter,
    ):
        if not images or not callable(manager_factory):
            raise ValueError("Firecracker requires pinned images and a strict guest workload adapter")
        self._images = dict(images)
        self._manager = manager_factory
        self._guest_adapter = guest_adapter

    def __call__(self, claim: VerifiedClaim, should_stop: Callable[[], bool]) -> WorkerCompletion:
        image = self._images.get(claim.assignment.image_digest)
        if image is None or should_stop():
            return WorkerCompletion(status="blocked")
        binding = claim.bind_local_artifacts(image)
        try:
            with self._guest_adapter.stage(claim) as source:
                if should_stop():
                    return WorkerCompletion(status="blocked")
                manager = self._manager(binding.permits, should_stop)
                started_at = utc_now_ms()
                try:
                    handle = manager.provision_sandbox(binding.assignment, source=source)
                except Exception:
                    return WorkerCompletion(status="blocked")
                return self._collect(manager, handle, source, should_stop, claim, image, started_at)
        except (OSError, SourceRejected):
            return WorkerCompletion(status="blocked")

    def _collect(self, manager: SandboxManager, handle: SandboxHandle, source: StagedSource,
                 should_stop: Callable[[], bool], claim: VerifiedClaim, image: LocalGuestImage,
                 started_at: str) -> WorkerCompletion:
        result = None
        completed_at = started_at
        try:
            if not should_stop():
                result = self._guest_adapter.collect(manager, handle, source, should_stop)
                completed_at = utc_now_ms()
                manager.request_graceful_shutdown(handle)
        except Exception:
            # Trusted guest adapters may fail. Report a failed workload only after teardown has run.
            pass
        finally:
            if handle.state == SandboxState.TERMINATED and handle.last_teardown is not None:
                teardown = handle.last_teardown
            else:
                teardown = manager.destroy_sandbox(handle)
        if result is None:
            return WorkerCompletion(status="execution_failed", teardown=teardown)
        evidence = None
        if result.guest_manifest is not None:
            assignment = claim.assignment
            teardown = teardown.model_copy(update={"checks": tuple(
                check.model_copy(update={"detail": None}) for check in teardown.checks
            )})
            evidence = WorkerEvidence(
                organization_id=assignment.policy_bundle.organization_id, project_id=assignment.project_id,
                run_id=assignment.run_id, attempt_id=assignment.attempt_id, sandbox_id=assignment.sandbox_id,
                runner_id=assignment.runner_id, repository=assignment.source.repository,
                commit=assignment.source.commit, policy_digest=assignment.policy_digest,
                image_digest=assignment.image_digest, kernel_digest=image.guest_image.kernel_sha256,
                rootfs_digest=image.guest_image.rootfs_sha256, capability_digest=handle.capability_digest,
                started_at=started_at, completed_at=completed_at, guest=result.guest_manifest,
                worker_teardown=teardown,
            )
        return WorkerCompletion(status="reported", qa_verdict=result.qa_verdict,
                                evidence_digest=result.evidence_digest, teardown=teardown, evidence=evidence)
