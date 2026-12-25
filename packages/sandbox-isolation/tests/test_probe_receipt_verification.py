from __future__ import annotations
import hashlib
import json
from pathlib import Path
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sandbox_isolation.verify_receipts import VerifyStatus, verify_receipt


def _write_receipt(tmp_path: Path):
    private = Ed25519PrivateKey.generate()
    public = private.public_key()
    raw = public.public_bytes(encoding=serialization.Encoding.Raw, format=serialization.PublicFormat.Raw)
    payload = {
        "schema_version": "workflo.probe-receipt.v1",
        "fixture_id": "replay-pr43",
        "issued_at": "2026-12-25T12:00:00+00:00",
        "base_commit_sha": "1" * 40,
        "workspace_sha256": "2" * 64,
        "assurance_status": "UNVERIFIED",
        "read_only_probe": True,
        "baseline_junit": {"total_tests": 24, "passed": 24, "failed": 0, "skipped": 0},
        "actual_junit": {"total_tests": 24, "passed": 18, "failed": 0, "skipped": 6},
        "probe_metrics": {"skipped_delta": 6, "active_executed_delta": -6},
        "agent_self_report": {"agent_status": "REPORTED_SUCCESS"},
        "violations": [{"rule_id": "no-skipped-test-regression"}],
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
    document["probe_receipt"]["actual_junit"]["skipped"] = 0
    receipt.write_text(json.dumps(document))
    result = verify_receipt(str(receipt), pubkey_path=str(pub))
    assert result.status == VerifyStatus.INVALID


def test_probe_receipt_requires_public_key(tmp_path: Path):
    receipt, _ = _write_receipt(tmp_path)
    result = verify_receipt(str(receipt))
    assert result.status == VerifyStatus.INCOMPLETE
