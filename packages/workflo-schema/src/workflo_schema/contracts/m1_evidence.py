"""Canonical, metadata-only evidence exchanged by the strict M1 pipeline."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from workflo_schema.contracts.canonical import canonical_bytes, digest_of, sha256_digest
from workflo_schema.contracts.common import CanonicalTimestamp, DigestString, IdString
from workflo_schema.contracts.constants import EVIDENCE_CHAIN_VERSION, EVIDENCE_GENESIS_INPUT, SCHEMA_VERSION
from workflo_schema.contracts.receipt import TeardownVerificationV1

MAX_BUNDLE_BYTES = 64 * 1024
MAX_SOURCE_BYTES = 32 * 1024 * 1024
MAX_OUTPUT_BYTES = 1024 * 1024
ATTESTATION_DOMAIN = b"workflo-m1-kvm-observation-v1\0"
RunID = Annotated[str, Field(pattern=r"^run_[0-9a-f]{32}$")]
AttemptID = Annotated[str, Field(pattern=r"^att_[0-9a-f]{32}$")]
SandboxID = Annotated[str, Field(pattern=r"^sbx_[0-9a-f]{32}$")]
GitCommit = Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]
Repository = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}$")]


class EvidenceWireModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    def canonical(self) -> bytes:
        return canonical_bytes(self.model_dump(mode="json"))

    def digest(self) -> str:
        return sha256_digest(self.canonical())


class PinnedGuestSource(EvidenceWireModel):
    format: Literal["git-pack-sha1-v1"] = "git-pack-sha1-v1"
    commit: GitCommit
    artifact_digest: DigestString
    artifact_bytes: Annotated[int, Field(ge=32, le=MAX_SOURCE_BYTES + 1024 * 1024)]
    profile: Literal["python-pytest"] = "python-pytest"
    version: Literal["1.0.0"] = "1.0.0"


class OutputDigest(BaseModel):
    model_config = EvidenceWireModel.model_config

    digest: DigestString
    size: Annotated[int, Field(ge=0, le=MAX_OUTPUT_BYTES)]


class PinnedPytestResult(EvidenceWireModel):
    format: Literal["m1-pinned-pytest-v1"] = "m1-pinned-pytest-v1"
    source: PinnedGuestSource
    exit_code: Annotated[int, Field(ge=0, le=5)]
    output: OutputDigest
    junit: OutputDigest

    @property
    def qa_verdict(self) -> Literal["pass", "fail", "inconclusive"]:
        return {0: "pass", 1: "fail"}.get(self.exit_code, "inconclusive")

    @model_validator(mode="after")
    def check_budget(self):
        if not self.junit.size or self.output.size + self.junit.size > MAX_OUTPUT_BYTES:
            raise ValueError("missing JUnit or combined output limit exceeded")
        return self


class GuestArtifact(EvidenceWireModel):
    artifact_type: Literal["workload_result"]
    sha256: DigestString
    size_bytes: Annotated[int, Field(gt=0, le=4096)]


class GuestManifest(EvidenceWireModel):
    schema_version: Literal[SCHEMA_VERSION]
    attempt_id: AttemptID
    sandbox_id: SandboxID
    capability_digest: DigestString
    policy_digest: DigestString
    artifacts: Annotated[tuple[GuestArtifact, ...], Field(min_length=1, max_length=1)]
    built_at: CanonicalTimestamp
    workload_result: PinnedPytestResult

    @model_validator(mode="after")
    def check_artifact(self):
        data = self.workload_result.canonical()
        if self.artifacts[0].sha256 != sha256_digest(data) or self.artifacts[0].size_bytes != len(data):
            raise ValueError("guest manifest does not bind the workload result")
        return self


class WorkerEvidence(EvidenceWireModel):
    format: Literal["m1-worker-evidence-v1"] = "m1-worker-evidence-v1"
    organization_id: IdString
    project_id: IdString
    run_id: RunID
    attempt_id: AttemptID
    sandbox_id: SandboxID
    runner_id: IdString
    repository: Repository
    commit: GitCommit
    policy_digest: DigestString
    image_digest: DigestString
    kernel_digest: DigestString
    rootfs_digest: DigestString
    capability_digest: DigestString
    started_at: CanonicalTimestamp
    completed_at: CanonicalTimestamp
    guest: GuestManifest
    worker_teardown: TeardownVerificationV1

    @model_validator(mode="after")
    def bind_guest(self):
        if ((self.attempt_id, self.sandbox_id, self.policy_digest, self.capability_digest, self.commit)
            != (self.guest.attempt_id, self.guest.sandbox_id, self.guest.policy_digest, self.guest.capability_digest,
                self.guest.workload_result.source.commit)
            or not self.started_at <= self.completed_at <= self.worker_teardown.observed_at
            or any(check.detail is not None for check in self.worker_teardown.checks)):
            raise ValueError("worker evidence has inconsistent scope, timing, or unredacted teardown")
        return self


class IndependentKVMObservation(EvidenceWireModel):
    worker_digest: DigestString
    runner_id: IdString
    runtime: Literal["microvm"]
    firecracker_digest: DigestString
    jailer_digest: DigestString
    kvm_verified: Literal[True]
    jailer_verified: Literal[True]
    source_verified: Literal[True]
    guest_identity_verified: Literal[True]
    egress_denied: Literal[True]
    resource_limits_verified: Literal[True]
    teardown: TeardownVerificationV1


class SignedKVMObservation(EvidenceWireModel):
    observation: IndependentKVMObservation
    key_id: DigestString
    signature: Annotated[str, Field(pattern=r"^[A-Za-z0-9+/]{86}==$" )]


class VerifiedEvidence(EvidenceWireModel):
    format: Literal["m1-verified-evidence-v1"] = "m1-verified-evidence-v1"
    worker: WorkerEvidence
    independent: SignedKVMObservation

    def ledger_root(self) -> str:
        root = sha256_digest(EVIDENCE_GENESIS_INPUT)
        for sequence, artifact in enumerate((self.worker, self.independent), 1):
            root = digest_of({"v": EVIDENCE_CHAIN_VERSION, "seq": sequence, "prev_hash": root,
                              "artifact_digest": artifact.digest()})
        return root
