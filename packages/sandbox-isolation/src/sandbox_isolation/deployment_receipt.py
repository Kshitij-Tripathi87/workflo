"""Independently sign and verify Deployment Assurance evidence with DSSE."""
import argparse
import subprocess
from base64 import b64decode, b64encode
from datetime import datetime, timedelta
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from workflo_schema.contracts.assurance import (
    DEPLOYMENT_RECEIPT_MEDIA_TYPE,
    INTENT_DOMAIN,
    OBSERVATION_DOMAIN,
    QA_DOMAIN,
    DeploymentEvidence,
    DeploymentReceipt,
    DeploymentReceiptPayload,
    Enrollment,
    Id,
    Wire,
    admitted,
    fresh,
    qa_matches,
    reconcile,
)
from workflo_schema.contracts.canonical import canonical_bytes, sha256_digest
from workflo_schema.contracts.common import CanonicalTimestamp, DigestString, utc_now_ms
from workflo_schema.contracts.receipt import DsseSignatureV1
from workflo_schema.m1_files import publish_once, read_regular

from sandbox_isolation.m1_signer import _pae


class DeploymentTrust(Wire):
    """Per-target signing authorities, provisioned independently of the API."""

    project_id: Id
    contract_digest: DigestString
    agent: Enrollment
    observer: Enrollment
    agent_revoked_at: CanonicalTimestamp | None = None
    observer_revoked_at: CanonicalTimestamp | None = None
    qa_producer: Enrollment | None = None
    qa_revoked_at: CanonicalTimestamp | None = None

def validate_authority(enrollment, role, identity, version, contract, used_at, issued_at, revoked_at):
    if (enrollment.role != role or enrollment.identity_id != identity or enrollment.key_version != version
            or contract not in enrollment.contract_ids or not enrollment.created_at <= used_at < enrollment.expires_at
            or (revoked_at is not None and revoked_at <= issued_at)):
        raise ValueError("deployment credential is outside the signer trust policy")
    return Ed25519PublicKey.from_public_bytes(bytes.fromhex(enrollment.public_key_hex))

def validate(evidence: DeploymentEvidence, trust: DeploymentTrust, key: Ed25519PublicKey, issued_at: str):
    contract, intent, observation = evidence.contract, evidence.request.intent, evidence.observation.observation
    admitted_at = datetime.fromisoformat(evidence.admitted_at)
    received_at = datetime.fromisoformat(evidence.received_at)
    observed_at = datetime.fromisoformat(observation.observed_at)
    cutoff = admitted_at + timedelta(seconds=contract.observation_seconds)
    fingerprint = sha256_digest(key.public_bytes_raw())
    if (intent.project_id != trust.project_id or observation.project_id != trust.project_id
            or contract.digest() != trust.contract_digest or observation.action_id != evidence.action_id
            or not admitted(intent, contract) or not fresh(intent.issued_at, intent.expires_at, admitted_at)
            or not evidence.admitted_at <= evidence.completed_at <= observation.observed_at
            or not admitted_at <= received_at < cutoff or not observed_at <= cutoff
            or not received_at - timedelta(seconds=60) <= observed_at <= received_at + timedelta(seconds=5)
            or not evidence.received_at <= issued_at or issued_at < observation.observed_at):
        raise ValueError("deployment evidence does not match the trusted admission and observation")

    agent = validate_authority(trust.agent, "agent", intent.agent_id, intent.key_version,
                               contract.contract_id, evidence.admitted_at, issued_at, trust.agent_revoked_at)
    observer = validate_authority(trust.observer, "observer", observation.observer_id, observation.key_version,
                                  contract.contract_id, observation.observed_at, issued_at, trust.observer_revoked_at)
    if len({key.public_bytes_raw(), agent.public_bytes_raw(), observer.public_bytes_raw()}) != 3:
        raise ValueError("agent, observer, and signer must use different keys")
    agent.verify(bytes.fromhex(evidence.request.signature), intent.signing_bytes(INTENT_DOMAIN))
    observer.verify(bytes.fromhex(evidence.observation.signature), observation.signing_bytes(OBSERVATION_DOMAIN))
    qa_verified = False
    if evidence.qa_evidence is not None:
        qa = evidence.qa_evidence.evidence
        qa_received = evidence.qa_received_at
        if (trust.qa_producer is None or qa_received is None
                or not qa_matches(qa, evidence.action_id, intent, contract)
                or not evidence.admitted_at <= qa.started_at <= qa.finished_at <= qa_received <= issued_at
                or not datetime.fromisoformat(qa_received) < cutoff):
            raise ValueError("QA evidence is outside the deployment or observation window")
        qa_key = validate_authority(trust.qa_producer, "qa_producer", qa.producer_id, qa.key_version,
                                    contract.contract_id, qa.finished_at, issued_at, trust.qa_revoked_at)
        if qa.started_at < trust.qa_producer.created_at or qa_key.public_bytes_raw() in {
            key.public_bytes_raw(), agent.public_bytes_raw(), observer.public_bytes_raw(),
        }:
            raise ValueError("QA producer must be independent and enrolled before the test")
        qa_key.verify(bytes.fromhex(evidence.qa_evidence.signature), qa.signing_bytes(QA_DOMAIN))
        qa_verified = True
    elif evidence.qa_received_at is not None:
        raise ValueError("QA receipt timestamp has no signed evidence")
    decision = reconcile(contract, intent, observation, cutoff_reached=False, qa_verified=qa_verified)
    if decision.result != "consistent" or decision != evidence.decision:
        raise ValueError("only independently corroborated deployment effects can be signed")
    return DeploymentReceiptPayload(
        action_id=evidence.action_id, project_id=trust.project_id, contract_digest=contract.digest(),
        evidence_digest=evidence.digest(), decision=decision, signer_fingerprint=fingerprint, issued_at=issued_at,
    )

def sign_packet(evidence, trust, key, sign, *, issued_at):
    payload = validate(evidence, trust, key, issued_at)
    raw = canonical_bytes(payload.model_dump(mode="json"))
    message = _pae(raw, DEPLOYMENT_RECEIPT_MEDIA_TYPE)
    signature = sign(message)
    key.verify(signature, message)
    return DeploymentReceipt(payload=b64encode(raw).decode("ascii"), signatures=(
        DsseSignatureV1(keyid=payload.signer_fingerprint, sig=b64encode(signature).decode("ascii")),
    ))

def verify_packet(receipt, evidence, trust, key):
    raw = b64decode(receipt.payload, validate=True)
    payload = DeploymentReceiptPayload.model_validate_json(raw)
    signature = receipt.signatures[0]
    if signature.keyid != payload.signer_fingerprint or raw != canonical_bytes(payload.model_dump(mode="json")):
        raise ValueError("noncanonical receipt payload or inconsistent signer")
    key.verify(b64decode(signature.sig, validate=True), _pae(raw, DEPLOYMENT_RECEIPT_MEDIA_TYPE))
    if payload != validate(evidence, trust, key, payload.issued_at):
        raise ValueError("receipt claims differ from verified deployment evidence")
    return payload

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("sign", "verify"))
    for flag in ("evidence", "trust", "public-key", "receipt"):
        parser.add_argument("--" + flag, type=Path, required=True)
    parser.add_argument("--sign-command", type=Path)
    parser.add_argument("--qa-report", type=Path)
    args = parser.parse_args()
    try:
        evidence = DeploymentEvidence.model_validate_json(read_regular(args.evidence, 65536))
        if args.qa_report is not None and (
            evidence.qa_evidence is None or sha256_digest(read_regular(args.qa_report, 1024 * 1024))
            != evidence.qa_evidence.evidence.report_digest
        ):
            raise ValueError("QA report bytes differ from the independent attestation")
        trust = DeploymentTrust.model_validate_json(read_regular(args.trust, 65536))
        key = load_pem_public_key(read_regular(args.public_key, 16384))
        if not isinstance(key, Ed25519PublicKey):
            raise TypeError("expected Ed25519 receipt key")
        if args.mode == "verify" or args.receipt.exists():
            receipt = DeploymentReceipt.model_validate_json(read_regular(args.receipt, 65536))
        else:
            if args.sign_command is None or not args.sign_command.is_absolute():
                raise ValueError("signing requires an absolute approved signing command")
            def sign(message):
                return subprocess.run([str(args.sign_command)], input=message, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, check=True, timeout=15).stdout
            receipt = sign_packet(evidence, trust, key, sign, issued_at=utc_now_ms())
            publish_once(args.receipt, canonical_bytes(receipt.model_dump(mode="json")))
        checked = verify_packet(receipt, evidence, trust, key)
    except (OSError, ValueError, TypeError, InvalidSignature, subprocess.SubprocessError):
        print("Deployment receipt rejected or unavailable.")
        return 1
    print(f"Verified deployment receipt for {checked.action_id}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
