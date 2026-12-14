"""Pull control client. Host teardown credentials never belong to this process."""

import base64
import time
from collections.abc import Mapping
from datetime import UTC, datetime

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from uuid import uuid4

from workflo_schema.contracts.canonical import canonical_bytes, digest_of, sha256_digest
from workflo_schema.contracts.dispatch import (
    ASSIGNMENT_KEY_ID_HEADER,
    ASSIGNMENT_SIGNATURE_HEADER,
    Assignment,
    Lease,
    Proof,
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
        if not path.startswith("/v2/") or "?" in path or "#" in path:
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

    async def request(self, path, body, key=None):
        return await self.http.send(
            self.signed(path, body, key), follow_redirects=False, auth=None
        )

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
            raise ValueError("Runner assignment signature verification failed") from None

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
            raise ValueError("Assignment does not match the admitted project and policy")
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
        """One slot. Supply local pins. The bounded handler starts at sequence two."""
        import asyncio

        while not stop.is_set():
            assignment = await self.claim()
            if assignment is None:
                await asyncio.sleep(1)
                continue
            checked = await self.preflight(
                assignment, org_id=org_id, policy_digest=policy_digest
            )
            if checked is not None and not stop.is_set():
                await handle(checked)
