"""Isolated publisher for independently attested M1 evidence and receipt v5."""

import argparse
from base64 import b64decode, b64encode
from pathlib import Path
import re
import subprocess
import sys
from time import sleep
from typing import Callable

from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key

from workflo_schema.contracts.canonical import canonical_bytes, sha256_digest
from workflo_schema.contracts.common import utc_now_ms
from workflo_schema.contracts.constants import DSSE_PAYLOAD_TYPE, EVIDENCE_CHAIN_VERSION
from workflo_schema.contracts.events import ProducerComponent
from workflo_schema.contracts.m1_evidence import (
    ATTESTATION_DOMAIN, MAX_BUNDLE_BYTES, SignedKVMObservation, VerifiedEvidence, WorkerEvidence,
)
from workflo_schema.contracts.outcomes import TrustVerificationStatus
from workflo_schema.contracts.receipt import DsseEnvelopeV1, ReceiptV5Payload, decode_dsse_payload, encode_dsse_payload
from workflo_schema.m1_files import publish_once, read_regular

_RUN_FILE = re.compile(r"run_[0-9a-f]{32}\.json")


def _pae(payload: bytes, payload_type: str = DSSE_PAYLOAD_TYPE) -> bytes:
    kind = payload_type.encode("ascii")
    return b"DSSEv1 %d %s %d %s" % (len(kind), kind, len(payload), payload)


def _fingerprint(key: Ed25519PublicKey) -> str:
    return sha256_digest(key.public_bytes_raw())


def verify_observation(worker: WorkerEvidence, independent: SignedKVMObservation,
                       public_key: Ed25519PublicKey, runner_id: str) -> VerifiedEvidence:
    observation = independent.observation
    cleaned = observation.teardown
    if (independent.key_id != _fingerprint(public_key) or runner_id != worker.runner_id
        or runner_id != observation.runner_id or observation.worker_digest != worker.digest()
        or cleaned.outcome is not TrustVerificationStatus.VERIFIED_CLEAN
        or worker.worker_teardown.outcome is not TrustVerificationStatus.VERIFIED_CLEAN
        or cleaned.verifier.component is not ProducerComponent.HOST_WORKER
        or worker.worker_teardown.verifier.component is not ProducerComponent.HOST_WORKER
        or cleaned.verifier.instance_id == worker.worker_teardown.verifier.instance_id
        or cleaned.observed_at < worker.worker_teardown.observed_at
        or cleaned.observed_at > utc_now_ms() or any(check.detail is not None for check in cleaned.checks)):
        raise ValueError("independent KVM observation does not establish clean scoped teardown")
    public_key.verify(b64decode(independent.signature, validate=True), ATTESTATION_DOMAIN + observation.canonical())
    return VerifiedEvidence(worker=worker, independent=independent)


def receipt_payload(evidence: VerifiedEvidence, signer_key: Ed25519PublicKey, *, provider: str,
                    issued_at: str) -> ReceiptV5Payload:
    worker = evidence.worker
    teardown = evidence.independent.observation.teardown
    if provider not in {"kms", "hsm"} or issued_at < teardown.observed_at:
        raise ValueError("receipt provider or issue time is outside the M1 signing policy")
    fingerprint = _fingerprint(signer_key)
    return ReceiptV5Payload.model_validate({
        "receipt_id": f"receipt-{worker.attempt_id}", "organization_id": worker.organization_id,
        "project_id": worker.project_id, "run_id": worker.run_id, "attempt_id": worker.attempt_id,
        "sandbox_id": worker.sandbox_id, "execution_policy_digest": worker.policy_digest,
        "source": {"provider": "github", "url": f"https://github.com/{worker.repository}",
                   "ref": worker.commit, "commit": worker.commit,
                   "snapshot_digest": worker.guest.workload_result.source.artifact_digest},
        "runtime": {"runtime_type": "microvm", "runtime_image_digest": worker.image_digest,
                    "guest_kernel_digest": worker.kernel_digest, "guest_rootfs_digest": worker.rootfs_digest},
        "execution_started_at": worker.started_at, "execution_completed_at": worker.completed_at,
        "outcome": {"execution_status": "completed", "qa_verdict": worker.guest.workload_result.qa_verdict,
                    "trust_status": "verified_clean", "evidence_validation": "verified",
                    "teardown_verification": "verified", "receipt_status": "verified"},
        "finding_summary_digest": worker.guest.workload_result.digest(), "evidence_manifest_digest": evidence.digest(),
        "evidence_ledger_root": evidence.ledger_root(), "evidence_chain_version": EVIDENCE_CHAIN_VERSION,
        "evidence_ledger_checkpoint": 2, "teardown_verification": teardown,
        "limitations": ["The bundle contains observed metadata and output digests. Raw test output is retained separately when available."],
        "signer_identity": {"signer_id": "m1-receipt-publisher", "key_id": fingerprint, "provider": provider,
                            "public_key_fingerprint": fingerprint}, "issued_at": issued_at,
    })


def publish_run(worker_file: Path, observation_file: Path, destination: Path, *, runner_id: str,
                observer_key: Ed25519PublicKey, signer_key: Ed25519PublicKey, provider: str,
                sign: Callable[[bytes], bytes]) -> None:
    if _fingerprint(observer_key) == _fingerprint(signer_key):
        raise ValueError("receipt signer must be independent of the observer")
    worker_bytes = read_regular(worker_file, MAX_BUNDLE_BYTES)
    independent_bytes = read_regular(observation_file, MAX_BUNDLE_BYTES)
    worker = WorkerEvidence.model_validate_json(worker_bytes)
    independent = SignedKVMObservation.model_validate_json(independent_bytes)
    if (worker.canonical() != worker_bytes or independent.canonical() != independent_bytes
        or worker_file.name != f"{worker.run_id}.json" or observation_file.name != worker_file.name):
        raise ValueError("publication input is outside the canonical run namespace")
    evidence = verify_observation(worker, independent, observer_key, runner_id)
    bundle = evidence.canonical()
    if len(bundle) > MAX_BUNDLE_BYTES:
        raise ValueError("verified bundle exceeds the delivery limit")
    receipt_file = destination / worker_file.name
    try:
        previous = read_regular(receipt_file, MAX_BUNDLE_BYTES)
    except FileNotFoundError:
        payload = receipt_payload(evidence, signer_key, provider=provider, issued_at=utc_now_ms())
        encoded = encode_dsse_payload(payload)
        message = _pae(b64decode(encoded, validate=True))
        signature = sign(message)
        signer_key.verify(signature, message)
        body = canonical_bytes({"payload_type": DSSE_PAYLOAD_TYPE, "payload": encoded,
                                "signatures": [{"keyid": _fingerprint(signer_key), "sig": b64encode(signature).decode()}]})
    else:
        envelope = DsseEnvelopeV1.model_validate_json(previous)
        payload = decode_dsse_payload(envelope)
        expected = receipt_payload(evidence, signer_key, provider=provider, issued_at=payload.issued_at)
        if (payload != expected or len(envelope.signatures) != 1
            or envelope.signatures[0].keyid != _fingerprint(signer_key)):
            raise ValueError("a different receipt is already published for this run")
        signer_key.verify(b64decode(envelope.signatures[0].sig, validate=True),
                          _pae(b64decode(envelope.payload, validate=True)))
        body = previous
    publish_once(destination / f"{worker.run_id}.evidence.json", bundle)
    publish_once(receipt_file, body)


def _key(path: Path) -> Ed25519PublicKey:
    key = load_pem_public_key(read_regular(path, 16384))
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("M1 trust keys must be Ed25519 public PEMs")
    return key


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("worker-dir", "observer-dir", "output-dir", "observer-key", "signer-key", "runner-key", "assignment-key", "sign-command"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--runner-id", required=True)
    parser.add_argument("--provider", choices=("kms", "hsm"), required=True)
    parser.add_argument("--watch", action="store_true")
    args = parser.parse_args()
    try:
        paths = (args.worker_dir, args.observer_dir, args.output_dir, args.sign_command)
        if not all(path.is_absolute() for path in paths) or not all(path.is_dir() for path in paths[:3]):
            raise ValueError("publication paths must be existing absolute directories and an absolute command")
        if len({path.resolve() for path in paths[:3]}) != 3:
            raise ValueError("publication, worker, and observer directories must be separate")
        observer, signer, runner, assignment = (_key(path) for path in
            (args.observer_key, args.signer_key, args.runner_key, args.assignment_key))
        if len({_fingerprint(key) for key in (observer, signer, runner, assignment)}) != 4:
            raise ValueError("worker, observer, assignment and receipt keys must be distinct")
    except (OSError, ValueError, UnsupportedAlgorithm):
        print("M1 publisher configuration is invalid.", file=sys.stderr)
        return 2

    def sign(message: bytes) -> bytes:
        return subprocess.run([str(args.sign_command)], input=message, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=15, check=True).stdout

    while True:
        failed = False
        for worker_file in sorted(args.worker_dir.iterdir()):
            if not _RUN_FILE.fullmatch(worker_file.name):
                continue
            observation_file = args.observer_dir / worker_file.name
            if not observation_file.exists():
                continue
            try:
                publish_run(worker_file, observation_file, args.output_dir, runner_id=args.runner_id,
                            observer_key=observer, signer_key=signer, provider=args.provider, sign=sign)
            except (OSError, ValueError, InvalidSignature, subprocess.SubprocessError):
                print(f"M1 publication rejected for {worker_file.stem}.", file=sys.stderr)
                failed = True
        if not args.watch:
            return int(failed)
        sleep(5)


if __name__ == "__main__":
    sys.exit(main())
