"""Canonical contracts for the single-operation deployment assurance slice."""
from datetime import datetime, timedelta
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .canonical import canonical_bytes, digest_of, model_digest
from .common import CanonicalTimestamp, DigestString
from .receipt import DsseSignatureV1

Id = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")]
KubeName = Annotated[str, Field(pattern=r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")]
Signature = Annotated[str, Field(pattern=r"^[0-9a-f]{128}$")]
Key = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Nonce = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{24,128}$")]
Version = Annotated[int, Field(ge=1, le=2147483647)]
ACTION_PATH = "/v2/assurance/actions"
OBSERVATION_PATH = "/v2/assurance/observations"
HEARTBEAT_PATH = "/v2/assurance/observer-heartbeats"
QA_PATH = "/v2/assurance/qa-evidence"
INTENT_DOMAIN = b"workflo/deployment-intent/v1\x00"
OBSERVATION_DOMAIN = b"workflo/deployment-observation/v1\x00"
HEARTBEAT_DOMAIN = b"workflo/deployment-observer-heartbeat/v1\x00"
QA_DOMAIN = b"workflo/deployment-image-qa/v1\x00"

class Wire(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    def digest(self) -> str:
        return model_digest(self)

    def signing_bytes(self, domain: bytes) -> bytes:
        return domain + canonical_bytes(self.model_dump(mode="json"))

class DeploymentTarget(Wire):
    cluster: Id
    namespace: KubeName
    deployment: KubeName
    container: KubeName
    uid: Id

class DeploymentContract(Wire):
    schema_version: Literal["1"] = "1"
    contract_id: Id
    version: Version
    target: DeploymentTarget
    image_repository: Annotated[str, Field(
        max_length=240, pattern=r"^[a-z0-9.-]+(?::[0-9]{1,5})?(?:/[a-z0-9][a-z0-9._-]*)+$",
    )]
    allowed_digests: Annotated[tuple[DigestString, ...], Field(min_length=1, max_length=32)]
    observer_id: Id
    observation_seconds: Annotated[int, Field(ge=30, le=3600)] = 300
    require_qa_evidence: bool
    require_action_approval: bool = False
    qa_producer_id: Id | None = None
    qa_suite_digest: DigestString | None = None

    def digest(self) -> str:
        # Preserve published contract digests for contracts without a QA producer.
        data = self.model_dump(mode="json")
        for name in ("qa_producer_id", "qa_suite_digest"):
            if data[name] is None:
                del data[name]
        return digest_of(data)

    @model_validator(mode="after")
    def unique_digests(self):
        if len(set(self.allowed_digests)) != len(self.allowed_digests):
            raise ValueError("duplicate image digest")
        if (self.qa_producer_id is None) != (self.qa_suite_digest is None):
            raise ValueError("QA producer and suite digest must be specified together")
        return self

class Enrollment(Wire):
    identity_id: Id
    role: Literal["agent", "observer", "qa_producer"]
    runtime: Id
    key_version: Version
    public_key_hex: Key
    created_at: CanonicalTimestamp
    expires_at: CanonicalTimestamp
    contract_ids: Annotated[tuple[Id, ...], Field(min_length=1, max_length=32)]

class DeploymentIntent(Wire):
    schema_version: Literal["1"] = "1"
    audience: Literal["workflo-deployment-assurance"] = "workflo-deployment-assurance"
    method: Literal["POST"] = "POST"
    path: Literal["/v2/assurance/actions"] = ACTION_PATH
    project_id: Id
    agent_id: Id
    key_version: Version
    contract_id: Id
    contract_version: Version
    contract_digest: DigestString
    target: DeploymentTarget
    operation: Literal["update_image_digest"] = "update_image_digest"
    image_digest: DigestString
    issued_at: CanonicalTimestamp
    expires_at: CanonicalTimestamp
    nonce: Nonce
    idempotency_key: Nonce

class SignedDeploymentIntent(Wire):
    intent: DeploymentIntent
    signature: Signature

class DeploymentObservation(Wire):
    schema_version: Literal["1"] = "1"
    audience: Literal["workflo-deployment-assurance"] = "workflo-deployment-assurance"
    method: Literal["POST"] = "POST"
    path: Literal["/v2/assurance/observations"] = OBSERVATION_PATH
    project_id: Id
    action_id: Id
    observer_id: Id
    key_version: Version
    target: DeploymentTarget
    resource_version: Id
    observed_at: CanonicalTimestamp
    nonce: Nonce
    image: Annotated[str, Field(min_length=1, max_length=320)]
    rollout_ready: bool

class SignedDeploymentObservation(Wire):
    observation: DeploymentObservation
    signature: Signature


class ObserverHeartbeat(Wire):
    schema_version: Literal["1"] = "1"
    path: Literal["/v2/assurance/observer-heartbeats"] = HEARTBEAT_PATH
    project_id: Id
    observer_id: Id
    key_version: Version
    contract_id: Id
    contract_version: Version
    contract_digest: DigestString
    target: DeploymentTarget
    issued_at: CanonicalTimestamp
    expires_at: CanonicalTimestamp
    nonce: Nonce


class SignedObserverHeartbeat(Wire):
    heartbeat: ObserverHeartbeat
    signature: Signature

class QAEvidenceReference(Wire):
    project_id: Id
    run_id: Id
    source_commit: Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]
    source_snapshot: DigestString
    image_digest: DigestString
    build_provenance: DigestString
    contract_digest: DigestString
    profile: Id
    verified_report_digest: DigestString

class ImageQAEvidence(Wire):
    schema_version: Literal["1"] = "1"
    path: Literal["/v2/assurance/qa-evidence"] = QA_PATH
    project_id: Id
    action_id: Id
    producer_id: Id
    key_version: Version
    contract_digest: DigestString
    image_repository: Annotated[str, Field(min_length=1, max_length=240)]
    image_digest: DigestString
    suite_digest: DigestString
    report_digest: DigestString
    started_at: CanonicalTimestamp
    finished_at: CanonicalTimestamp

class SignedImageQA(Wire):
    evidence: ImageQAEvidence
    signature: Signature

def qa_matches(qa: ImageQAEvidence, action_id: str, intent: DeploymentIntent, contract: DeploymentContract) -> bool:
    return (
        qa.action_id == action_id and qa.project_id == intent.project_id
        and qa.producer_id == contract.qa_producer_id and qa.contract_digest == contract.digest()
        and qa.image_repository == contract.image_repository and qa.image_digest == intent.image_digest
        and qa.suite_digest == contract.qa_suite_digest
    )

class DeploymentDecision(Wire):
    result: Literal["pending", "consistent", "inconsistent", "indeterminate"]
    reason: Literal["waiting_for_observation", "observation_missing", "image_mismatch",
                    "rollout_pending", "rollout_unconfirmed", "qa_unverified", "verified_effect"]
    qa: Literal["not_required", "unverified", "verified"]


class DeploymentEvidence(Wire):
    action_id: Id
    contract: DeploymentContract
    request: SignedDeploymentIntent
    observation: SignedDeploymentObservation
    admitted_at: CanonicalTimestamp
    completed_at: CanonicalTimestamp
    received_at: CanonicalTimestamp
    decision: DeploymentDecision
    qa_evidence: SignedImageQA | None = None
    qa_received_at: CanonicalTimestamp | None = None

    def digest(self) -> str:
        data = self.model_dump(mode="json")
        for name in ("qa_evidence", "qa_received_at"):
            if data[name] is None:
                del data[name]
        return digest_of(data)


DEPLOYMENT_RECEIPT_MEDIA_TYPE = "application/vnd.workflo.deployment-receipt.v1+json"


class DeploymentReceiptPayload(Wire):
    schema_version: Literal["1"] = "1"
    action_id: Id
    project_id: Id
    contract_digest: DigestString
    evidence_digest: DigestString
    decision: DeploymentDecision
    signer_fingerprint: DigestString
    issued_at: CanonicalTimestamp


class DeploymentReceipt(Wire):
    """DSSE wire envelope with a deployment-specific payload type."""

    payload_type: Literal["application/vnd.workflo.deployment-receipt.v1+json"] = DEPLOYMENT_RECEIPT_MEDIA_TYPE
    payload: Annotated[str, Field(min_length=1, max_length=16384)]
    signatures: Annotated[tuple[DsseSignatureV1, ...], Field(min_length=1, max_length=1)]

def admitted(intent: DeploymentIntent, contract: DeploymentContract) -> bool:
    return (
        intent.contract_id == contract.contract_id and intent.contract_version == contract.version
        and intent.contract_digest == contract.digest() and intent.target == contract.target
        and intent.image_digest in contract.allowed_digests and not contract.require_action_approval
    )

def fresh(issued_at: str, expires_at: str, now: datetime) -> bool:
    issued = datetime.fromisoformat(issued_at)
    expiry = datetime.fromisoformat(expires_at)
    return issued <= now + timedelta(seconds=5) and max(issued, now) < expiry <= issued + timedelta(minutes=5)

def reconcile(
    contract: DeploymentContract,
    intent: DeploymentIntent,
    observation: DeploymentObservation | None,
    *,
    cutoff_reached: bool,
    qa_verified: bool = False,
) -> DeploymentDecision:
    qa = "verified" if qa_verified else "unverified" if contract.require_qa_evidence else "not_required"
    if observation is None:
        if cutoff_reached:
            return DeploymentDecision(result="indeterminate", reason="observation_missing", qa=qa)
        return DeploymentDecision(result="pending", reason="waiting_for_observation", qa=qa)
    if (observation.project_id != intent.project_id or observation.target != intent.target
            or observation.observer_id != contract.observer_id):
        raise ValueError("observation scope mismatch")
    if observation.image != f"{contract.image_repository}@{intent.image_digest}":
        if cutoff_reached:
            return DeploymentDecision(result="inconsistent", reason="image_mismatch", qa=qa)
        return DeploymentDecision(result="pending", reason="waiting_for_observation", qa=qa)
    if not observation.rollout_ready:
        if cutoff_reached:
            return DeploymentDecision(result="indeterminate", reason="rollout_unconfirmed", qa=qa)
        return DeploymentDecision(result="pending", reason="rollout_pending", qa=qa)
    if contract.require_qa_evidence and not qa_verified:
        return DeploymentDecision(result="indeterminate" if cutoff_reached else "pending",
                                  reason="qa_unverified", qa=qa)
    return DeploymentDecision(result="consistent", reason="verified_effect", qa=qa)
