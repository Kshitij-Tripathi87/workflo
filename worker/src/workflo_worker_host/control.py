"""Pull control client. Host teardown credentials never belong to this process."""

import asyncio
import base64
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from uuid import uuid4

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from workflo_schema.inference import InferenceGatewayRequest, InferenceGatewayResponse
from workflo_schema.contracts.canonical import canonical_bytes, digest_of, sha256_digest
from workflo_schema.contracts.dispatch import (
    ASSIGNMENT_KEY_ID_HEADER,
    ASSIGNMENT_SIGNATURE_HEADER,
    Assignment,
    Completion,
    Failure,
    Lease,
    Observation,
    Proof,
    Stop,
    assignment_signature_message,
)


def encode(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=")


class ControlClient:
    """Use an HTTPS client with a pinned deployment origin, no redirects and no ambient auth."""

    def __init__(
        self,
        http,
        runner_id,
        project_id,
        signing_key,
        assignment_public_keys: Mapping[str, Ed25519PublicKey] | None = None,
    ):
        if http.base_url.scheme != "https":
            raise ValueError("Runner transport requires HTTPS")
        self.http = http
        self.runner_id = str(runner_id)
        self.project_id = str(project_id)
        self.key = signing_key
        self.assignment_public_keys = dict(assignment_public_keys or {})

    def signed(self, path, body, key=None):
        method = "GET" if body is None else "POST"
        data = b"" if body is None else canonical_bytes(body)
        key = key or uuid4().hex
        now = int(time.time())
        proof = Proof(
            aud="workflo-control-v2",
            sub=self.runner_id,
            project=self.project_id,
            request_key=key,
            method=method,
            path=path,
            digest=sha256_digest(data),
            jti=uuid4().hex,
            iat=now,
            exp=now + 30,
        )
        message = (
            encode(b'{"alg":"EdDSA","typ":"JWT"}')
            + b"."
            + encode(canonical_bytes(proof.model_dump()))
        )
        signature = encode(self.key.sign(message))
        if (not path.startswith("/v2/") and path != "/v1/inference/plan") or "?" in path or "#" in path:
            raise ValueError("Expected a control path")
        return self.http.build_request(
            method,
            path,
            content=data,
            headers={
                "Idempotency-Key": key,
                "Content-Type": "application/json",
                "Authorization": "Runner " + (message + b"." + signature).decode(),
            },
        )

    def signed_plan(self, assignment: Assignment, body: dict, api_key: str):
        """Build a one-use plan request. Keep both credentials on the host."""
        if (str(assignment.project_id) != self.project_id
                or str(assignment.runner_id) != self.runner_id):
            raise ValueError("Assignment belongs to another runner")
        key = f"{assignment.attempt_id}:{assignment.lease_id}:{assignment.generation}"
        request = self.signed(
            "/v1/inference/plan", {**body, "session_id": str(assignment.run_id)}, key
        )
        request.headers["X-Workflo-Key"] = api_key
        return request

    async def request(self, path, body, key=None):
        return await self.http.send(
            self.signed(path, body, key), follow_redirects=False, auth=None
        )

    async def acknowledge_teardown(self, assignment: Assignment) -> dict:
        """Acknowledge verified cleanup using a separately provisioned host key.

        This method must be called on a ControlClient constructed with the
        enrolled HOST private key, not the ordinary runner signing key. Keep
        that key in the trusted host process; never pass it to a guest.
        """
        body = Stop(
            schema_version="2",
            lease_id=assignment.lease_id,
            generation=assignment.generation,
            terminated=True,
            torn_down=True,
        )
        response = await self.request(
            f"/v2/attempts/{assignment.attempt_id}/teardown",
            body.model_dump(mode="json"),
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("Invalid host teardown acknowledgement")
        return payload

    async def claim(self, key=None):
        response = await self.request("/v2/runner/claims", {"schema_version": "2"}, key)
        if response.status_code == 204:
            return None
        response.raise_for_status()
        assignment = Assignment.model_validate(response.json())

        # The response body is untrusted until the active key id and signature
        # authenticate its canonical, domain-separated assignment digest.
        key_id = response.headers.get(ASSIGNMENT_KEY_ID_HEADER, "")
        signature_hex = response.headers.get(ASSIGNMENT_SIGNATURE_HEADER, "")
        verify_key = self.assignment_public_keys.get(key_id)
        if (
            verify_key is None
            or len(signature_hex) != 128
            or any(ch not in "0123456789abcdef" for ch in signature_hex)
        ):
            raise ValueError("Missing or unknown runner assignment signature")
        try:
            verify_key.verify(
                bytes.fromhex(signature_hex),
                assignment_signature_message(key_id, assignment),
            )
        except (InvalidSignature, ValueError):
            raise ValueError(
                "Runner assignment signature verification failed"
            ) from None

        if (
            str(assignment.runner_id) != self.runner_id
            or str(assignment.project_id) != self.project_id
        ):
            raise ValueError("Assignment principal mismatch")
        expires = datetime.fromisoformat(assignment.expires_at)
        if expires.tzinfo is None or expires <= datetime.now(UTC):
            raise ValueError("Missing timezone or expired assignment lease")
        if not 1 <= assignment.generation <= 3:
            raise ValueError("Unsupported lease generation")

        admission = assignment.request
        policy = assignment.policy
        if (
            admission.project_id != assignment.project_id
            or admission.commit == "0" * 40
            or admission.repository != policy.repository
            or admission.pool != policy.pool
            or admission.profile != policy.profile
            or admission.policy_digest != digest_of(policy.model_dump(mode="json"))
        ):
            raise ValueError(
                "Assignment does not match the admitted project and policy"
            )
        return assignment

    async def preflight(self, assignment, *, org_id, policy_digest):
        """Use an independent local policy pin and consume heartbeat sequence one."""
        if (
            str(assignment.org_id) != str(org_id)
            or str(assignment.project_id) != self.project_id
            or str(assignment.runner_id) != self.runner_id
            or assignment.request.policy_digest != policy_digest
            or digest_of(assignment.policy.model_dump(mode="json")) != policy_digest
        ):
            raise ValueError("Assignment outside local runner policy")
        beat = Lease(
            schema_version="2",
            lease_id=assignment.lease_id,
            generation=assignment.generation,
            sequence=1,
        )
        response = await self.request(
            f"/v2/attempts/{assignment.attempt_id}/heartbeat",
            beat.model_dump(mode="json"),
        )
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError("Invalid heartbeat response")
        if data.get("cancel_requested") is True:
            return None
        if (
            data.get("cancel_requested") is not False
            or data.get("teardown_required") is not False
            or not isinstance(data.get("lease_expires_at"), str)
        ):
            raise ValueError("Missing live lease confirmation")
        expiry = datetime.fromisoformat(data["lease_expires_at"])
        if expiry.tzinfo is None or expiry <= datetime.now(UTC):
            raise ValueError("Invalid heartbeat expiry")
        return assignment.model_copy(update={"expires_at": expiry.isoformat()})

    async def serve(self, handle, stop, *, org_id, policy_digest):
        """One slot. Renew the lease while the bounded handler is working."""
        while not stop.is_set():
            assignment = await self.claim()
            if assignment is None:
                await asyncio.sleep(1)
                continue
            checked = await self.preflight(
                assignment, org_id=org_id, policy_digest=policy_digest
            )
            lease_assignment = checked or assignment
            lease = LeaseSession(self, lease_assignment, shutdown_event=stop)
            if checked is None:
                # Preflight consumes the cancellation signal before a lease
                # session exists. Hand it to the handler so the independent
                # host identity can acknowledge that no workload was started.
                lease.cancelled_event.set()
            await lease.start()
            try:
                await handle(lease_assignment, lease)
            finally:
                await lease.close()


class LeaseUnavailable(RuntimeError):
    """The runner no longer has authority to continue an assigned attempt."""


class LeaseCancelled(LeaseUnavailable):
    """The control plane requested cancellation of the assigned attempt."""


class LeaseLost(LeaseUnavailable):
    """The lease expired, was fenced, or could not be renewed."""


class LeaseSession:
    """Serialize heartbeat and task events under one lease sequence counter.

    Sequence 1 is consumed by ControlClient.preflight. This session allocates
    every later sequence number while holding one async lock, so heartbeat,
    progress and artifact activity cannot race or reuse a sequence.
    """

    def __init__(
        self,
        client: ControlClient,
        assignment: Assignment,
        *,
        heartbeat_interval_seconds: float | None = None,
        shutdown_event: asyncio.Event | None = None,
    ):
        self.client = client
        self.assignment = assignment
        self._sequence = 1
        self._expires_at = datetime.fromisoformat(assignment.expires_at)
        self._interval = float(
            heartbeat_interval_seconds or assignment.heartbeat_seconds
        )
        self.shutdown_event = shutdown_event
        if self._interval <= 0:
            raise ValueError("heartbeat interval must be positive")
        self._lock = asyncio.Lock()
        self._stop = asyncio.Event()
        self.cancelled_event = asyncio.Event()
        self.lost_event = asyncio.Event()
        self.completed_event = asyncio.Event()
        self._heartbeat_task: asyncio.Task | None = None

    @property
    def sequence(self) -> int:
        """Latest sequence accepted by the control plane."""
        return self._sequence

    @property
    def expires_at(self) -> datetime:
        return self._expires_at

    @property
    def cancelled(self) -> bool:
        return self.cancelled_event.is_set()

    @property
    def lost(self) -> bool:
        return self.lost_event.is_set()

    @property
    def completed(self) -> bool:
        return self.completed_event.is_set()

    @property
    def shutdown_requested(self) -> bool:
        return self.shutdown_event is not None and self.shutdown_event.is_set()

    def _ensure_usable(self) -> None:
        if self.cancelled:
            raise LeaseCancelled("the control plane requested run cancellation")
        if self.lost or datetime.now(UTC) >= self._expires_at:
            self.lost_event.set()
            raise LeaseLost("the runner lease is no longer valid")
        if self.completed:
            raise LeaseUnavailable("the assigned attempt is already completing")

    async def start(self) -> None:
        """Start heartbeat renewal before source acquisition or execution."""
        if self._heartbeat_task is not None:
            raise RuntimeError("lease session already started")
        self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())

    async def close(self) -> None:
        """Stop future renewals and drain any heartbeat already in flight.

        Cancelling an HTTP request after sending it makes the outcome
        ambiguous: the control plane may have consumed the sequence even
        though the runner never received the response. Let an in-flight
        request settle before handing control back to the caller.
        """
        self._stop.set()
        task = self._heartbeat_task
        self._heartbeat_task = None
        if task is not None:
            await task

    async def _send(self, path: str, body):
        async with self._lock:
            self._ensure_usable()
            sequence = self._sequence + 1
            sequenced = body.model_copy(update={"sequence": sequence})
            try:
                response = await self.client.request(
                    path, sequenced.model_dump(mode="json")
                )
                response.raise_for_status()
                data = response.json()
            except Exception:
                self.lost_event.set()
                self._stop.set()
                raise LeaseLost(
                    "runner lease request was rejected or unconfirmed"
                ) from None

            if not isinstance(data, dict):
                self.lost_event.set()
                self._stop.set()
                raise LeaseLost("runner lease response was invalid")

            if data.get("cancel_requested") is True:
                self.cancelled_event.set()
                self._stop.set()
                raise LeaseCancelled("the control plane requested run cancellation")

            if data.get("cancel_requested") is not False or not isinstance(
                data.get("lease_expires_at"), str
            ):
                self.lost_event.set()
                self._stop.set()
                raise LeaseLost("runner lease response omitted its live lease")

            try:
                expires = datetime.fromisoformat(data["lease_expires_at"])
            except ValueError:
                expires = None
            if (
                expires is None
                or expires.tzinfo is None
                or expires <= datetime.now(UTC)
            ):
                self.lost_event.set()
                self._stop.set()
                raise LeaseLost("control plane returned an invalid lease expiry")

            self._sequence = sequence
            self._expires_at = expires
            if data.get("teardown_required") is True:
                self.completed_event.set()
                self._stop.set()
            elif data.get("teardown_required") is not False:
                self.lost_event.set()
                self._stop.set()
                raise LeaseLost("runner lease response omitted teardown state")
            return data

    async def heartbeat(self) -> dict:
        return await self._send(
            f"/v2/attempts/{self.assignment.attempt_id}/heartbeat",
            Lease(
                schema_version="2",
                lease_id=self.assignment.lease_id,
                generation=self.assignment.generation,
                sequence=1,
            ),
        )

    async def request_plan(
        self, body: InferenceGatewayRequest, *, api_key: str
    ) -> InferenceGatewayResponse:
        """Run one validated gateway turn without blocking heartbeat renewal."""
        self._ensure_usable()
        if self._stop.is_set() or self.shutdown_requested:
            raise LeaseUnavailable("runner is stopping")
        if body.session_id != str(self.assignment.run_id):
            raise ValueError("Inference session must match the assigned run")
        if not body.budget.batches_left or not body.budget.tool_calls_left:
            raise ValueError("Inference budget exhausted")
        request = self.client.signed_plan(
            self.assignment, body.model_dump(mode="json"), api_key
        )
        response = await self.client.http.send(request, follow_redirects=False, auth=None)
        self._ensure_usable()
        if self._stop.is_set() or self.shutdown_requested:
            raise LeaseUnavailable("runner is stopping")
        response.raise_for_status()
        result = InferenceGatewayResponse.model_validate_json(response.content)
        if len(result.plan.steps) > body.budget.tool_calls_left:
            raise ValueError("Gateway plan exceeds tool budget")
        return result

    async def record_progress(self, digest: str) -> dict:
        return await self._send(
            f"/v2/attempts/{self.assignment.attempt_id}/events",
            Observation(
                schema_version="2",
                lease_id=self.assignment.lease_id,
                generation=self.assignment.generation,
                sequence=1,
                kind="progress",
                digest=digest,
            ),
        )

    async def record_artifact(self, digest: str) -> dict:
        return await self._send(
            f"/v2/attempts/{self.assignment.attempt_id}/artifacts",
            Observation(
                schema_version="2",
                lease_id=self.assignment.lease_id,
                generation=self.assignment.generation,
                sequence=1,
                kind="artifact",
                digest=digest,
            ),
        )

    async def complete(
        self,
        qa: str,
        *,
        source_digest: str = "",
        image_digest: str = "",
        report_digest: str = "",
        receipt_digest: str = "",
        pytest_exit_code: int = -1,
        pytest_timed_out: bool = False,
        total: int = -1,
        passed: int = -1,
        failed: int = -1,
        skipped: int = -1,
        duration_ms: int = -1,
        test_results: list[dict] | None = None,
        test_results_truncated: bool = False,
    ) -> dict:
        """Persist a bounded QA summary and digests with the completion event."""
        return await self._send(
            f"/v2/attempts/{self.assignment.attempt_id}/complete",
            Completion(
                schema_version="2",
                lease_id=self.assignment.lease_id,
                generation=self.assignment.generation,
                sequence=1,
                qa=qa,
                source_digest=source_digest,
                image_digest=image_digest,
                report_digest=report_digest,
                receipt_digest=receipt_digest,
                pytest_exit_code=pytest_exit_code,
                pytest_timed_out=pytest_timed_out,
                total=total,
                passed=passed,
                failed=failed,
                skipped=skipped,
                duration_ms=duration_ms,
                test_results=test_results or [],
                test_results_truncated=test_results_truncated,
            ),
        )

    async def fail(self, reason: str) -> dict:
        return await self._send(
            f"/v2/attempts/{self.assignment.attempt_id}/fail",
            Failure(
                schema_version="2",
                lease_id=self.assignment.lease_id,
                generation=self.assignment.generation,
                sequence=1,
                reason=reason,
            ),
        )

    async def _heartbeat_loop(self) -> None:
        while not self._stop.is_set():
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self._interval)
                return
            except TimeoutError:
                pass
            try:
                await self.heartbeat()
            except LeaseCancelled:
                return
            except LeaseUnavailable:
                return
            except asyncio.CancelledError:
                raise
            except Exception:
                self.lost_event.set()
                self._stop.set()
                return
