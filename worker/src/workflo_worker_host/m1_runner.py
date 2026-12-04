"""Authenticated control-plane client and lease-bound Firecracker consumer."""

from __future__ import annotations

import asyncio
from base64 import urlsafe_b64encode
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
from threading import Event
from time import monotonic
from typing import Callable, Literal
from uuid import uuid4

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from workflo_schema.contracts.canonical import canonical_bytes
from workflo_schema.contracts.m1_lease import (
    CLAIM_AUDIENCE, CLAIM_PATH, RunnerLease, WorkerCompletion, WorkerCompletionRequest, WorkerHeartbeat,
)
from workflo_worker_host.assignment import SandboxAssignmentV1
from workflo_worker_host.m1_assignment import LocalGuestImage, VerifiedClaim, verify_claim
from workflo_worker_host.manager import SandboxHandle, SandboxManager, SandboxState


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
    ):
        if not assignment_keys or not callable(execute) or not 0 < heartbeat_seconds <= 60:
            raise ValueError("The worker requires trusted assignment keys, an executor, and a bounded heartbeat interval")
        self._client = client
        self._project_id = project_id
        self._keys = dict(assignment_keys)
        self._execute = execute
        self._heartbeat_seconds = heartbeat_seconds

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
            return await self._client.post(path, body)
        except RunnerTransportError:
            # A fresh request nonce can replay the identical completion if the response was lost.
            return await self._client.post(path, body)


@dataclass(frozen=True)
class GuestWorkloadResult:
    qa_verdict: Literal["pass", "fail", "inconclusive", "not_run"]
    evidence_digest: str


class FirecrackerM1Executor:
    """Use the host manager with a source-capable guest workload callback.

    The workload adapter must deliver and verify the pinned source and perform
    the approved tests inside the guest. It must observe the abort callback.
    The existing fixed guest workload is a lab probe, separate from that adapter.
    """

    def __init__(
        self, images: dict[str, LocalGuestImage],
        manager_factory: Callable[[Callable[[SandboxAssignmentV1], bool], Callable[[], bool]], SandboxManager],
        run_guest_workload: Callable[[SandboxManager, SandboxHandle, VerifiedClaim, Callable[[], bool]], GuestWorkloadResult],
    ):
        if not images or not callable(manager_factory) or not callable(run_guest_workload):
            raise ValueError("Firecracker requires pinned images and a strict guest workload adapter")
        self._images = dict(images)
        self._manager = manager_factory
        self._run_guest = run_guest_workload

    def __call__(self, claim: VerifiedClaim, should_stop: Callable[[], bool]) -> WorkerCompletion:
        image = self._images.get(claim.assignment.image_digest)
        if image is None or should_stop():
            return WorkerCompletion(status="blocked")
        binding = claim.bind_local_artifacts(image)
        manager = self._manager(binding.permits, should_stop)
        try:
            handle = manager.provision_sandbox(binding.assignment)
        except Exception:
            return WorkerCompletion(status="blocked")
        result = None
        try:
            if not should_stop():
                result = self._run_guest(manager, handle, claim, should_stop)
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
        return WorkerCompletion(status="reported", qa_verdict=result.qa_verdict,
                                evidence_digest=result.evidence_digest, teardown=teardown)
