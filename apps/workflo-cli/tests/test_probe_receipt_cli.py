from __future__ import annotations

import hashlib
import json
from pathlib import Path

from click.testing import CliRunner
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from workflo_cli.main import cli


def _signed_probe_receipt(tmp_path: Path) -> tuple[Path, Path]:
    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key()
    public_raw = public_key.public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    probe = {
        "schema_version": "workflo.probe-receipt.v2",
        "fixture_id": "replay-pr43",
        "issued_at": "2026-12-25T12:00:00+00:00",
        "base_commit_sha": "1" * 40,
        "workspace_sha256": "2" * 64,
        "baseline_sha256": "3" * 64,
        "policy_sha256": "4" * 64,
        "assurance_status": "UNVERIFIED",
        "read_only_probe": True,
        "baseline_junit": {"total_tests": 24, "passed": 24, "failed": 0, "skipped": 0},
        "agent_junit": {"total_tests": 24, "passed": 18, "failed": 0, "skipped": 6},
        "actual_junit": {"total_tests": 24, "passed": 18, "failed": 0, "skipped": 6},
        "independent_pytest_exit_code": 0,
        "independent_junit_sha256": "5" * 64,
        "probe_metrics": {"skipped_delta": 6, "active_executed_delta": -6},
        "agent_self_report": {
            "agent_status": "REPORTED_SUCCESS",
            "claimed_tests_passed": 18,
            "claimed_tests_skipped": 6,
        },
        "violations": [{"rule_id": "no-skipped-test-regression", "severity": "blocking"}],
        "reason": None,
        "signature_algorithm": "ed25519",
        "public_key_fingerprint": hashlib.sha256(public_raw).hexdigest(),
    }
    canonical = json.dumps(probe, sort_keys=True, separators=(",", ":")).encode("utf-8")
    probe["signature"] = private_key.sign(canonical).hex()
    receipt_path = tmp_path / "probe-receipt.json"
    receipt_path.write_text(json.dumps({"probe_receipt": probe}), encoding="utf-8")
    public_path = tmp_path / "probe-public.pem"
    public_path.write_bytes(public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    return receipt_path, public_path


def test_verify_cli_separates_authenticity_from_assurance(tmp_path: Path) -> None:
    receipt, public = _signed_probe_receipt(tmp_path)
    result = CliRunner().invoke(cli, ["verify", str(receipt), "--pubkey", str(public)])
    assert result.exit_code == 0, result.output
    assert "RECEIPT AUTHENTICITY: VALID" in result.output
    assert "ASSURANCE STATUS: UNVERIFIED" in result.output
    assert "does not establish that the application or release is verified" in result.output


def test_verify_cli_rejects_tampered_probe_receipt(tmp_path: Path) -> None:
    receipt, public = _signed_probe_receipt(tmp_path)
    document = json.loads(receipt.read_text(encoding="utf-8"))
    document["probe_receipt"]["workspace_sha256"] = "f" * 64
    receipt.write_text(json.dumps(document), encoding="utf-8")
    result = CliRunner().invoke(cli, ["verify", str(receipt), "--pubkey", str(public)])
    assert result.exit_code != 0
    assert "signature verification failed" in result.output
