"""Read worker evidence and independently signed strict receipt publications."""

from base64 import b64decode
from dataclasses import dataclass
from pathlib import Path
import re

from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import M1Run, M1RunAttempt, M1RunnerLease, M1WorkerProgress
from app.services.m1_admission import timestamp, unavailable
from app.services.m1_trust import M1Trust
from sandbox_isolation.m1_signer import receipt_payload, verify_observation
from workflo_schema.contracts.canonical import canonical_bytes, sha256_digest
from workflo_schema.contracts.constants import DSSE_PAYLOAD_TYPE, SCHEMA_VERSION
from workflo_schema.contracts.events import ProducerComponent
from workflo_schema.contracts.m1_lease import WorkerCompletion
from workflo_schema.contracts.m1_evidence import MAX_BUNDLE_BYTES, VerifiedEvidence
from workflo_schema.contracts.outcomes import TrustVerificationStatus, is_clean_success
from workflo_schema.contracts.receipt import DsseEnvelopeV1, ReceiptV5Payload, RuntimeType, decode_dsse_payload
from workflo_schema.m1_files import read_regular

MEDIA_TYPE = DSSE_PAYLOAD_TYPE
_RUN_ID = re.compile(r"run_[0-9a-f]{32}")
_MAX_RECEIPT_BYTES = 1024 * 1024


async def latest_worker_report(db: AsyncSession, run: M1Run) -> M1WorkerProgress | None:
    attempt = select(M1RunAttempt.id).where(
        M1RunAttempt.project_id == run.project_id, M1RunAttempt.run_id == run.id,
    ).order_by(M1RunAttempt.number.desc()).limit(1).scalar_subquery()
    return await db.scalar(select(M1WorkerProgress).where(
        M1WorkerProgress.project_id == run.project_id, M1WorkerProgress.run_id == run.id,
        M1WorkerProgress.attempt_id == attempt, M1WorkerProgress.submitted_at.is_not(None),
    ))


def evidence_view(run_id: str, progress: M1WorkerProgress) -> dict:
    report = worker_report(progress)
    teardown = report.teardown
    return {
        "run_id": run_id,
        "manifest_digest": report.evidence_digest,
        "worker_bundle_digest": report.evidence.digest() if report.evidence else None,
        "artifacts": [],
        "worker_observation": {
            "classification": "worker_reported",
            "attempt_id": progress.attempt_id,
            "recorded_at": timestamp(progress.submitted_at),
            "status": report.status,
            "qa_verdict": report.qa_verdict,
            "teardown": None if teardown is None else {
                "outcome": teardown.outcome.value,
                "checks": [{"check_id": item.check_id.value, "passed": item.passed} for item in teardown.checks],
            },
        },
    }


def worker_report(progress: M1WorkerProgress) -> WorkerCompletion:
    return WorkerCompletion.model_validate_json(canonical_bytes(progress.completion_json))


@dataclass(frozen=True)
class PublishedReceipt:
    body: bytes
    payload: ReceiptV5Payload
    evidence: bytes | None = None


async def published_receipt(
    db: AsyncSession, run: M1Run, progress: M1WorkerProgress | None, *, organization_id: str,
    directory: str, trust_key_path: str, runner_trust: M1Trust | None, observer_key_path: str = "",
) -> PublishedReceipt | None:
    if progress is None or (not directory and not trust_key_path):
        return None
    if not directory or not trust_key_path or runner_trust is None or not _RUN_ID.fullmatch(run.id):
        raise unavailable()
    root, key_path = Path(directory), Path(trust_key_path)
    if not root.is_absolute() or not key_path.is_absolute() or not root.is_dir():
        raise unavailable()
    try:
        body = read_regular(root / f"{run.id}.json", _MAX_RECEIPT_BYTES)
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        raise unavailable() from None
    lease = await db.scalar(select(M1RunnerLease).where(
        M1RunnerLease.project_id == run.project_id, M1RunnerLease.run_id == run.id,
        M1RunnerLease.attempt_id == progress.attempt_id,
    ))
    if lease is None or progress.completion_json.get("status") != "reported":
        raise unavailable()
    try:
        envelope = DsseEnvelopeV1.model_validate_json(body)
        if len(envelope.signatures) != 1:
            raise ValueError("unexpected signature count")
        payload = decode_dsse_payload(envelope)
        signature = envelope.signatures[0]
        raw = b64decode(envelope.payload, validate=True)
        key = load_pem_public_key(read_regular(key_path, 16384))
        if (not isinstance(key, Ed25519PublicKey) or payload.schema_version != SCHEMA_VERSION
            or raw != canonical_bytes(payload.model_dump(mode="json"))):
            raise ValueError("invalid key type or noncanonical receipt payload")
        fingerprint = sha256_digest(key.public_bytes_raw())
        registry, assignment_key = runner_trust.load()
        signer = payload.signer_identity
        if (fingerprint != signer.public_key_fingerprint or signature.keyid != signer.key_id
            or signer.provider == "file-dev" or key.public_bytes_raw() == assignment_key.public_key().public_bytes_raw()
            or any(registration.key_digest == fingerprint for registration in registry.runners.values())):
            raise ValueError("receipt signer is outside the independent trust policy")
        kind = MEDIA_TYPE.encode("ascii")
        message = b"DSSEv1 %d %s %d %s" % (len(kind), kind, len(raw), raw)
        key.verify(b64decode(signature.sig, validate=True), message)
        source = run.request_json["source"]
        teardown = payload.teardown_verification
        if ((payload.organization_id, payload.project_id, payload.run_id, payload.attempt_id, payload.sandbox_id)
            != (organization_id, run.project_id, run.id, progress.attempt_id, lease.sandbox_id)
            or payload.source.provider.value != "github" or payload.source.commit != source["commit"]
            or payload.source.url not in {source["clone_url"], f"https://github.com/{source['repository']}",
                                          f"https://github.com/{source['repository']}.git"}
            or payload.execution_policy_digest != run.request_json["policy"]["digest"]
            or payload.runtime.runtime_type is not RuntimeType.MICROVM
            or payload.runtime.runtime_image_digest != run.image_digest
            or not payload.runtime.guest_kernel_digest or not payload.runtime.guest_rootfs_digest
            or payload.model_artifacts or not is_clean_success(payload.outcome)
            or teardown.verifier.component is not ProducerComponent.HOST_WORKER
            or teardown.outcome is not TrustVerificationStatus.VERIFIED_CLEAN
            or not timestamp(run.created_at) <= payload.execution_started_at <= payload.execution_completed_at
                <= teardown.observed_at <= payload.issued_at):
            raise ValueError("published receipt differs from the strict run or teardown contract")
        evidence_bytes = None
        worker = worker_report(progress).evidence
        if worker is None and observer_key_path:
            raise ValueError("strict publication requires recorded worker evidence")
        if worker is not None:
            observer_path = Path(observer_key_path)
            if not observer_path.is_absolute():
                raise ValueError("independent observation key is unavailable")
            observer = load_pem_public_key(read_regular(observer_path, 16384))
            if not isinstance(observer, Ed25519PublicKey):
                raise ValueError("independent observation key is not Ed25519")
            observer_raw = observer.public_bytes_raw()
            if (observer_raw in {key.public_bytes_raw(), assignment_key.public_key().public_bytes_raw()}
                or any(registration.key_digest == sha256_digest(observer_raw) for registration in registry.runners.values())):
                raise ValueError("observer key must be independent")
            evidence_bytes = read_regular(root / f"{run.id}.evidence.json", MAX_BUNDLE_BYTES)
            confirmed = VerifiedEvidence.model_validate_json(evidence_bytes)
            if confirmed.canonical() != evidence_bytes or confirmed.worker != worker:
                raise ValueError("published evidence differs from the recorded worker bundle")
            verified_evidence = verify_observation(worker, confirmed.independent, observer, lease.runner_id)
            expected = receipt_payload(verified_evidence, key, provider=signer.provider, issued_at=payload.issued_at)
            if payload != expected:
                raise ValueError("published receipt differs from independently validated evidence")
    except (OSError, ValueError, TypeError, InvalidSignature, UnsupportedAlgorithm):
        raise unavailable() from None
    return PublishedReceipt(body, payload, evidence_bytes)
