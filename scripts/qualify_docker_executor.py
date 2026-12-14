#!/usr/bin/env python3
"""Qualify the existing Docker-backed sandbox executor on a real Docker daemon.

This is a DEVELOPMENT_ONLY integration gate. It proves that the executor can
start its pinned worker image, execute controlled pytest fixtures with the
test container disconnected from the network, classify pass/fail/empty/timeout,
and verify teardown. It does not qualify Firecracker/KVM or the v2 shared-run
host protocol.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import tempfile
from pathlib import Path
from uuid import uuid4

from sandbox_isolation import verify_receipt_signature
from workflo_executor import SandboxExecutor
from workflo_schema.sandbox import SandboxSpec


def fixture_for(scenario: str, root: Path) -> None:
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if scenario == "pass":
        source = """
def test_integer_contract():
    assert 2 + 2 == 4

def test_string_contract():
    assert "workflo".upper() == "WORKFLO"
"""
    elif scenario == "fail":
        source = """
def test_one_check_passes():
    assert 2 + 2 == 4

def test_one_check_fails():
    assert 2 + 2 == 5
"""
    elif scenario == "empty":
        source = "VALUE = 42\n"
    elif scenario == "timeout":
        source = """
import time

def test_bounded_timeout():
    time.sleep(45)
"""
    else:
        raise ValueError(f"unsupported scenario: {scenario}")
    (root / "test_acceptance.py").write_text(source, encoding="utf-8")


def docker_ready() -> None:
    result = subprocess.run(
        ["docker", "info", "--format", "{{.ServerVersion}}"],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    if result.returncode != 0 or not result.stdout.strip():
        raise RuntimeError("Docker daemon is not ready for the qualification run")


def execute(image: str, scenario: str) -> dict:
    with tempfile.TemporaryDirectory(prefix=f"workflo-{scenario}-") as folder:
        fixture = Path(folder) / "repository"
        fixture_for(scenario, fixture)

        timeout = 10 if scenario == "timeout" else 90
        executor = SandboxExecutor(
            worker_image=image,
            tmpfs_size_mb=128,
        )
        spec = SandboxSpec(
            sandbox_id=f"wf-{scenario}-{uuid4().hex[:12]}",
            repo_url="https://example.invalid/workflo-controlled-fixture.git",
            repo_path=str(fixture),
            run_spec={"goal": "qa-qualification", "probe_groups": ["surface"]},
            timeout_seconds=timeout,
            memory_mb=1024,
            cpu_cores=1.0,
            dependency_install=False,
        )
        result = executor.run(spec)
        receipt = result.receipt
        proof = receipt.teardown_proof

        if scenario == "pass":
            assert result.success, result.error
            assert result.report.total == 2
            assert result.report.passed == 2
            assert result.report.failed == 0
            assert not result.report.collection_error
        elif scenario == "fail":
            assert not result.success
            assert result.report.total == 2
            assert result.report.passed == 1
            assert result.report.failed == 1
            assert not result.report.collection_error
        elif scenario == "empty":
            assert not result.success
            assert result.report.total == 0
            assert result.report.collection_error, "zero collected tests must not pass"
        elif scenario == "timeout":
            assert not result.success
            assert result.error
            assert (
                "timed out" in result.error.lower()
                or "collection" in result.error.lower()
            )

        # This job runs the host interpreter as root. Reject the executor's
        # unprivileged host-directory fallback rather than calling it tmpfs.
        assert proof.filesystem_wipe_method == "tmpfs_umount", (
            f"expected a real tmpfs, got {proof.filesystem_wipe_method!r}"
        )
        assert proof.container_removed is True
        assert proof.filesystem_removed is True
        assert receipt.canary_check.request_succeeded is False
        assert receipt.signature
        assert verify_receipt_signature(receipt, executor.signer.public_key) is True
        container_id = proof.container_id
        assert container_id
        assert executor.runtime.exists(container_id) is False

        return {
            "scenario": scenario,
            "success": result.success,
            "total": result.report.total,
            "passed": result.report.passed,
            "failed": result.report.failed,
            "skipped": result.report.skipped,
            "collection_error": bool(result.report.collection_error),
            "timed_out": any(
                event.event == "tests_timed_out"
                for event in result.lifecycle_events
            )
            or scenario == "timeout",
            "container_removed": proof.container_removed,
            "filesystem_removed": proof.filesystem_removed,
            "filesystem_wipe_method": proof.filesystem_wipe_method,
            "receipt_signature_valid": True,
        }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", default="workflo-worker:ci")
    parser.add_argument(
        "--scenarios",
        default="pass,fail,empty,timeout",
        help="comma-separated subset of pass,fail,empty,timeout",
    )
    args = parser.parse_args()
    scenarios = [item.strip() for item in args.scenarios.split(",") if item.strip()]
    allowed = {"pass", "fail", "empty", "timeout"}
    if not scenarios or len(scenarios) != len(set(scenarios)) or set(scenarios) - allowed:
        parser.error("scenarios must be a unique non-empty subset of pass,fail,empty,timeout")
    if os.name != "posix" or os.geteuid() != 0:
        raise SystemExit(
            "Run this qualification as root on Linux so a real tmpfs is mounted; "
            "the development fallback is intentionally rejected."
        )

    docker_ready()
    reports = [execute(args.image, scenario) for scenario in scenarios]
    print(json.dumps({"qualification": "docker-development-only", "results": reports}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
