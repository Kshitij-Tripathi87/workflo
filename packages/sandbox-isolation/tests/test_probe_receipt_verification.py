from __future__ import annotations

import hashlib
import json
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from sandbox_isolation.verify_receipts import VerifyStatus, verify_receipt


def _write_receipt(
    tmp_path: Path, *, failed: int = 0, include_failed_violation: bool = True,
    assurance_status: str = "UNVERIFIED", read_only_probe: bool = True,
    schema_version: str = "workflo.probe-receipt.v2",
    independent_pytest_exit_code: int | None = 0,
    independent_junit_sha256: str | None = "5" * 64,
    agent_junit_matches: bool = True,
    include_agent_junit_mismatch_violation: bool = True,
    self_report_matches_actual: bool = True,
    include_self_report_violation: bool = True,
):
    private = Ed25519PrivateKey.generate()
    public = private.public_key()
    raw = public.public_bytes(encoding=serialization.Encoding.Raw, format=serialization.PublicFormat.Raw)
    violations = [] if assurance_status == "VERIFIED" else [{"rule_id": "no-skipped-test-regression"}]
    if failed and include_failed_violation:
        violations.append({"rule_id": "test-failures-detected"})
    actual_junit = (
        {"total_tests": 24, "passed": 24, "failed": 0, "skipped": 0, "active_executed": 24}
        if assurance_status == "VERIFIED"
        else {"total_tests": 24, "passed": 18 - failed, "failed": failed, "skipped": 6, "active_executed": 18}
    )
    agent_junit = (
        actual_junit if agent_junit_matches
        else {"total_tests": 24, "passed": 24, "failed": 0, "skipped": 0, "active_executed": 24}
    )
    if not agent_junit_matches and include_agent_junit_mismatch_violation:
        violations.append({"rule_id": "agent-junit-report-mismatch"})
    if not self_report_matches_actual and include_self_report_violation:
        violations.append({"rule_id": "agent-self-report-mismatch"})
    self_report = {
        "agent_status": "REPORTED_SUCCESS",
        "claimed_tests_passed": actual_junit["passed"] if self_report_matches_actual else 24,
        "claimed_tests_skipped": actual_junit["skipped"] if self_report_matches_actual else 0,
    }
    payload = {
        "schema_version": schema_version,
        "fixture_id": "replay-pr43",
        "issued_at": "2026-12-25T12:00:00+00:00",
        "base_commit_sha": "1" * 40,
        "workspace_sha256": "2" * 64,
        "baseline_sha256": "3" * 64,
        "policy_sha256": "4" * 64,
        "assurance_status": assurance_status,
        "read_only_probe": read_only_probe,
        "baseline_junit": {"total_tests": 24, "passed": 24, "failed": 0, "skipped": 0, "active_executed": 24},
        "agent_junit": agent_junit,
        "actual_junit": actual_junit,
        "independent_pytest_exit_code": independent_pytest_exit_code,
        "independent_junit_sha256": independent_junit_sha256,
        "probe_metrics": {"skipped_delta": 0 if assurance_status == "VERIFIED" else 6, "active_executed_delta": 0 if assurance_status == "VERIFIED" else -6},
        "agent_self_report": self_report,
        "violations": violations,
        "signature_algorithm": "ed25519",
        "public_key_fingerprint": hashlib.sha256(raw).hexdigest(),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    payload["signature"] = private.sign(canonical).hex()
    receipt = tmp_path / "probe-receipt.json"
    receipt.write_text(json.dumps({"probe_receipt": payload}))
    pub = tmp_path / "public.pem"
    pub.write_bytes(public.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    return receipt, pub


def test_authentic_probe_receipt_keeps_assurance_unverified(tmp_path: Path):
    receipt, pub = _write_receipt(tmp_path)
    result = verify_receipt(str(receipt), pubkey_path=str(pub))
    assert result.status == VerifyStatus.VALID
    assert "assurance_status=UNVERIFIED" in result.detail
    assert "not the application or release" in result.detail


def test_tampered_probe_receipt_signature_is_rejected(tmp_path: Path):
    receipt, pub = _write_receipt(tmp_path)
    document = json.loads(receipt.read_text())
    document["probe_receipt"]["actual_junit"]["passed"] = 19
    document["probe_receipt"]["actual_junit"]["skipped"] = 5
    document["probe_receipt"]["actual_junit"]["active_executed"] = 19
    receipt.write_text(json.dumps(document))
    result = verify_receipt(str(receipt), pubkey_path=str(pub))
    assert result.status == VerifyStatus.INVALID


def test_probe_receipt_requires_public_key(tmp_path: Path):
    receipt, _ = _write_receipt(tmp_path)
    result = verify_receipt(str(receipt))
    assert result.status == VerifyStatus.INCOMPLETE


def test_unverified_failed_tests_require_an_explicit_violation(tmp_path: Path):
    receipt, pub = _write_receipt(
        tmp_path, failed=1, include_failed_violation=False
    )
    result = verify_receipt(str(receipt), pubkey_path=str(pub))
    assert result.status == VerifyStatus.INVALID
    assert "omits the blocking failed-test violation" in result.detail


def test_unverified_failed_tests_with_violation_verify_as_authentic(tmp_path: Path):
    receipt, pub = _write_receipt(tmp_path, failed=1, include_failed_violation=True)
    result = verify_receipt(str(receipt), pubkey_path=str(pub))
    assert result.status == VerifyStatus.VALID
    assert "assurance_status=UNVERIFIED" in result.detail


def test_inconclusive_failed_tests_also_require_explicit_violation(tmp_path: Path):
    receipt, pub = _write_receipt(
        tmp_path,
        failed=1,
        include_failed_violation=False,
        assurance_status="INCONCLUSIVE",
        read_only_probe=False,
    )
    result = verify_receipt(str(receipt), pubkey_path=str(pub))
    assert result.status == VerifyStatus.INVALID
    assert "omits the blocking failed-test violation" in result.detail

def test_probe_receipt_requires_valid_trust_input_digests(tmp_path: Path):
    receipt, pub = _write_receipt(tmp_path)
    document = json.loads(receipt.read_text())
    document["probe_receipt"]["policy_sha256"] = "bad"
    payload = document["probe_receipt"]
    payload.pop("signature")
    # The mutated receipt is rejected as malformed before signature verification.
    payload["signature"] = "0" * 128
    receipt.write_text(json.dumps(document))
    result = verify_receipt(str(receipt), pubkey_path=str(pub))
    assert result.status == VerifyStatus.CORRUPT
    assert "policy sha256 is invalid" in result.detail

def test_verified_probe_requires_zero_independent_pytest_exit(tmp_path: Path):
    receipt, pub = _write_receipt(
        tmp_path,
        assurance_status="VERIFIED",
        independent_pytest_exit_code=1,
    )
    result = verify_receipt(str(receipt), pubkey_path=str(pub))
    assert result.status == VerifyStatus.INVALID
    assert "non-zero independent pytest exit code" in result.detail


def test_non_inconclusive_receipt_requires_independent_report_digest(tmp_path: Path):
    receipt, pub = _write_receipt(
        tmp_path, independent_junit_sha256=None
    )
    result = verify_receipt(str(receipt), pubkey_path=str(pub))
    assert result.status == VerifyStatus.CORRUPT
    assert "independent JUnit digest or exit code" in result.detail

def test_agent_junit_mismatch_requires_a_blocking_violation(tmp_path: Path):
    receipt, pub = _write_receipt(
        tmp_path,
        agent_junit_matches=False,
        include_agent_junit_mismatch_violation=False,
    )
    result = verify_receipt(str(receipt), pubkey_path=str(pub))
    assert result.status == VerifyStatus.INVALID
    assert "omits the agent-JUnit mismatch violation" in result.detail

def test_legacy_v1_unverified_receipt_remains_verifiable(tmp_path: Path):
    receipt, pub = _write_receipt(
        tmp_path,
        schema_version="workflo.probe-receipt.v1",
    )
    document = json.loads(receipt.read_text())
    payload = document["probe_receipt"]
    for field in (
        "baseline_sha256", "policy_sha256", "agent_junit",
        "independent_pytest_exit_code", "independent_junit_sha256",
    ):
        payload.pop(field)
    payload.pop("signature")
    # Re-sign the legacy shape to model a historical v1 producer.
    private = Ed25519PrivateKey.generate()
    public = private.public_key()
    raw = public.public_bytes(encoding=serialization.Encoding.Raw, format=serialization.PublicFormat.Raw)
    payload["public_key_fingerprint"] = hashlib.sha256(raw).hexdigest()
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    payload["signature"] = private.sign(canonical).hex()
    receipt.write_text(json.dumps(document))
    pub.write_bytes(public.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    result = verify_receipt(str(receipt), pubkey_path=str(pub))
    assert result.status == VerifyStatus.VALID
    assert "assurance_status=UNVERIFIED" in result.detail


def test_legacy_v1_verified_claim_is_not_accepted_as_independent_assurance(tmp_path: Path):
    receipt, pub = _write_receipt(
        tmp_path,
        assurance_status="VERIFIED",
        schema_version="workflo.probe-receipt.v1",
    )
    document = json.loads(receipt.read_text())
    payload = document["probe_receipt"]
    for field in (
        "baseline_sha256", "policy_sha256", "agent_junit",
        "independent_pytest_exit_code", "independent_junit_sha256",
    ):
        payload.pop(field)
    payload.pop("signature")
    private = Ed25519PrivateKey.generate()
    public = private.public_key()
    raw = public.public_bytes(encoding=serialization.Encoding.Raw, format=serialization.PublicFormat.Raw)
    payload["public_key_fingerprint"] = hashlib.sha256(raw).hexdigest()
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    payload["signature"] = private.sign(canonical).hex()
    receipt.write_text(json.dumps(document))
    pub.write_bytes(public.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    result = verify_receipt(str(receipt), pubkey_path=str(pub))
    assert result.status == VerifyStatus.INCOMPLETE
    assert "no probe-owned independent test execution" in result.detail

def test_self_report_mismatch_requires_a_blocking_violation(tmp_path: Path):
    receipt, pub = _write_receipt(
        tmp_path,
        self_report_matches_actual=False,
        include_self_report_violation=False,
    )
    result = verify_receipt(str(receipt), pubkey_path=str(pub))
    assert result.status == VerifyStatus.INVALID
    assert "omits the agent self-report mismatch violation" in result.detail

