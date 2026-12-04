"""Verify the signed control-plane claim before building a local VM assignment."""

from base64 import b64decode
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import re
from typing import Annotated, Literal

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import Field, ValidationError, model_validator

from workflo_schema.contracts import ExecutionPolicyBundleV1, PolicyComponentId
from workflo_schema.contracts.canonical import canonical_bytes
from workflo_schema.contracts.common import CanonicalTimestamp, DigestString, IdString
from workflo_schema.contracts.m1_lease import ASSIGNMENT_CONTEXT, LeaseWireModel, RunnerLease
from workflo_schema.contracts.runspec import CapabilityId, NetworkPolicySpecV1
from workflo_worker_host.assignment import GuestImageV1, ResourceLimitsV1, SandboxAssignmentV1


class ClaimVerificationError(ValueError):
    pass


class ClaimSource(LeaseWireModel):
    provider: Literal["github"]
    repository: Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}$")]
    clone_url: str
    requested_ref: str | None = None
    object_format: Literal["sha1"]
    commit: Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]

    @model_validator(mode="after")
    def source_binding(self):
        location = f"https://github.com/{self.repository}"
        if self.clone_url not in {location, location + ".git"} or self.commit == "0" * 40:
            raise ValueError("invalid signed source binding")
        if self.repository.split("/", 1)[1] in {".", ".."}:
            raise ValueError("invalid signed repository")
        return self


class ClaimProfile(LeaseWireModel):
    id: IdString
    version: IdString


class ClaimResources(LeaseWireModel):
    vcpu: int
    memory_mib: int
    disk_mib: int
    timeout_seconds: int


class ClaimAssignment(LeaseWireModel):
    assignment_version: Literal["m1-claim-v1"]
    run_id: Annotated[str, Field(pattern=r"^run_[0-9a-f]{32}$")]
    attempt_id: Annotated[str, Field(pattern=r"^att_[0-9a-f]{32}$")]
    sandbox_id: Annotated[str, Field(pattern=r"^sbx_[0-9a-f]{32}$")]
    project_id: IdString
    runner_id: IdString
    source: ClaimSource
    profile: ClaimProfile
    image_digest: DigestString
    policy_digest: DigestString
    policy_bundle: ExecutionPolicyBundleV1
    resources: ClaimResources
    issued_at: CanonicalTimestamp
    lease: RunnerLease


class ClaimSignature(LeaseWireModel):
    algorithm: Literal["Ed25519"]
    key_id: DigestString
    value: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{86}$")]


class ClaimEnvelope(LeaseWireModel):
    assignment: dict
    lease: RunnerLease
    signature: ClaimSignature


@dataclass(frozen=True)
class LocalGuestImage:
    """An operator-resolved image pin with artifacts on the runner host."""

    image_digest: str
    guest_image: GuestImageV1


@dataclass(frozen=True)
class VerifiedClaim:
    assignment: ClaimAssignment
    signature: ClaimSignature

    def bind_local_artifacts(self, image: LocalGuestImage) -> "BoundFirecrackerAssignment":
        claim = self.assignment
        if image.image_digest != claim.image_digest:
            raise ClaimVerificationError("Local guest image does not match the signed image pin")
        assignment = SandboxAssignmentV1(
            assignment_id=claim.attempt_id, run_id=claim.run_id, attempt_id=claim.attempt_id,
            sandbox_id=claim.sandbox_id, policy_digest=claim.policy_digest,
            runtime_image_digest=claim.image_digest, guest_image=image.guest_image,
            resource_limits=ResourceLimitsV1(
                vcpus=claim.resources.vcpu, memory_mib=claim.resources.memory_mib,
                disk_mib=claim.resources.disk_mib, wall_clock_seconds=claim.resources.timeout_seconds,
            ),
            network_policy=NetworkPolicySpecV1(),
            capabilities=(CapabilityId.TESTS_EXECUTE, CapabilityId.EVIDENCE_SUBMIT),
            issued_by=self.signature.key_id, issued_at=claim.issued_at, signature=self.signature.value,
        )
        return BoundFirecrackerAssignment(assignment, assignment.digest())


@dataclass(frozen=True)
class BoundFirecrackerAssignment:
    assignment: SandboxAssignmentV1
    digest: str

    def permits(self, candidate: SandboxAssignmentV1) -> bool:
        return candidate.signature == self.assignment.signature and candidate.digest() == self.digest


def verify_claim(
    envelope: dict, *, project_id: str, runner_id: str, trusted_keys: dict[str, Ed25519PublicKey],
    now: datetime | None = None,
) -> VerifiedClaim:
    try:
        response = ClaimEnvelope.model_validate(envelope)
        key = trusted_keys.get(response.signature.key_id)
        if key is None or response.signature.key_id != "sha256:" + sha256(key.public_bytes_raw()).hexdigest():
            raise ClaimVerificationError("Assignment signing key is not trusted")
        encoded = response.signature.value
        signature = b64decode(encoded + "==", altchars=b"-_", validate=True)
        key.verify(signature, ASSIGNMENT_CONTEXT + canonical_bytes(response.assignment))
        assignment = ClaimAssignment.model_validate(response.assignment)
    except (InvalidSignature, ValidationError, ValueError) as exc:
        if isinstance(exc, ClaimVerificationError):
            raise
        raise ClaimVerificationError("Invalid signed assignment") from None

    if (assignment.project_id, assignment.runner_id) != (project_id, runner_id) or assignment.lease != response.lease:
        raise ClaimVerificationError("Assignment does not bind the local runner and lease")
    issued = datetime.fromisoformat(assignment.issued_at)
    expires = datetime.fromisoformat(assignment.lease.lease_expires_at)
    now = now or datetime.now(timezone.utc)
    if issued > now + timedelta(seconds=5) or now >= expires or not timedelta(0) < expires - issued <= timedelta(seconds=300):
        raise ClaimVerificationError("Assignment is outside its signed lease window")
    bundle = assignment.policy_bundle
    if bundle.digest() != assignment.policy_digest:
        raise ClaimVerificationError("Assignment policy digest does not match its bundle")
    policies = {component.component: component.payload for component in bundle.components}
    network = policies[PolicyComponentId.NETWORK]
    if (network.get("default") != "deny" or network.get("allowed_destinations") not in ([], ())
        or policies[PolicyComponentId.MODEL].get("mode") != "disabled"):
        raise ClaimVerificationError("Assignment policy is outside the strict worker profile")
    limits = policies[PolicyComponentId.RESOURCE]
    for field, requested in assignment.resources.model_dump().items():
        maximum = limits.get(field)
        if type(maximum) is not int or not 0 < requested <= maximum:
            raise ClaimVerificationError("Assignment exceeds its signed resource policy")
    return VerifiedClaim(assignment, response.signature)
