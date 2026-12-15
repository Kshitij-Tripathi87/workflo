#!/usr/bin/env python3
"""Run real Docker-backed sandbox acceptance scenarios.

This is DEVELOPMENT_ONLY evidence. It proves the existing Docker executor can
run controlled pytest fixtures, classify outcomes and verify cleanup on a real
Docker daemon. It does not qualify the v2 shared-run host handler, Firecracker,
KVM, production isolation or trusted production receipts.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sandbox_isolation import verify_receipt_signature
from workflo_executor import SandboxExecutor
from workflo_schema.sandbox import SandboxSpec

SCENARIOS = {"pass", "fail", "empty", "timeout"}


def command(args: list[str], *, timeout: int = 30) -> str:
    result = subprocess.run(
        args, capture_output=True, text=True, timeout=timeout, check=False
    )
    if result.returncode:
        raise RuntimeError(
            f"command failed ({result.returncode}): {args[0]}\n{result.stderr[-2000:]}"
        )
    return result.stdout.strip()


def docker_environment(image: str) -> dict:
    if os.name != "posix" or os.geteuid() != 0:
        raise SystemExit(
            "Run on Linux as root so a real tmpfs is mounted; the host-directory "
            "development fallback is intentionally rejected."
        )
    server_version = command(
        ["docker", "info", "--format", "{{.ServerVersion}}"], timeout=20
    )
    image_id = command(["docker", "image", "inspect", "--format", "{{.Id}}", image])
    if not image_id.startswith("sha256:"):
        raise RuntimeError("Docker did not return an immutable local image ID")
    return {
        "os": platform.platform(),
        "python": platform.python_version(),
        "docker_server_version": server_version,
        "worker_image": image,
        "worker_image_id": image_id,
    }


def fixture_for(scenario: str, root: Path) -> None:
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    fixtures = {
        "pass": """
def test_integer_contract():
    assert 2 + 2 == 4

def test_string_contract():
    assert "workflo".upper() == "WORKFLO"
""",
        "fail": """
def test_one_check_passes():
    assert 2 + 2 == 4

def test_one_check_fails():
    assert 2 + 2 == 5
""",
        "empty": "VALUE = 42\n",
        "timeout": """
import time

def test_bounded_timeout():
    time.sleep(45)
""",
    }
    (root / "test_acceptance.py").write_text(fixtures[scenario], encoding="utf-8")


def worker_container_exit_code(result) -> int | None:
    for event in result.lifecycle_events:
        if event.event == "tests_completed":
            value = event.detail.get("returncode")
            return value if isinstance(value, int) else None
    return None


def execute(image: str, scenario: str) -> dict:
    with tempfile.TemporaryDirectory(prefix=f"workflo-{scenario}-") as folder:
        fixture = Path(folder) / "repository"
        fixture_for(scenario, fixture)

        executor = SandboxExecutor(worker_image=image, tmpfs_size_mb=128)
        spec = SandboxSpec(
            sandbox_id=f"wf-{scenario}-{uuid4().hex[:12]}",
            repo_url="https://example.invalid/workflo-controlled-fixture.git",
            repo_path=str(fixture),
            run_spec={
                "goal": "security",
                "markers": [],
                "targets": {"include": ["test_acceptance.py"]},
                "probe_groups": ["surface"],
            },
            timeout_seconds=10 if scenario == "timeout" else 90,
            memory_mb=1024,
            cpu_cores=1.0,
            dependency_install=False,
        )
        result = executor.run(spec)
        receipt = result.receipt
        proof = receipt.teardown_proof
        pytest_exit_code = result.report.pytest_exit_code
        container_exit_code = worker_container_exit_code(result)
        timed_out = any(e.event == "tests_timeout" for e in result.lifecycle_events)

        if scenario == "pass":
            assert result.success, result.error
            assert (result.report.total, result.report.passed, result.report.failed) == (2, 2, 0)
            assert not result.report.collection_error
            assert pytest_exit_code == 0
            assert container_exit_code == 0
        elif scenario == "fail":
            assert not result.success
            assert (result.report.total, result.report.passed, result.report.failed) == (2, 1, 1)
            assert not result.report.collection_error
            assert pytest_exit_code == 1
            assert container_exit_code == 0
        elif scenario == "empty":
            assert not result.success
            assert result.report.total == 0
            assert result.report.collection_error, "zero collected tests must never pass"
            assert pytest_exit_code == 5
            assert container_exit_code == 0
        elif scenario == "timeout":
            assert not result.success
            assert timed_out, "executor must explicitly record timeout"
            assert pytest_exit_code is None, "timed-out workload must not be reported as completed"
            assert container_exit_code is None
            assert result.error and "timed out" in result.error.lower()

        # A real in-container canary is required for completed scenarios.
        # The executor's fallback has request_succeeded=False too, so merely
        # checking False would incorrectly accept a missing worker canary.
        if scenario != "timeout":
            canary = receipt.canary_check
            assert canary.request_succeeded is False
            assert canary.target_host == "https://example.com"
            assert canary.error and "not checked" not in canary.error.lower()

        # CI runs this process as root. Refuse the non-tmpfs developer fallback.
        assert proof.filesystem_wipe_method == "tmpfs_umount", proof.filesystem_wipe_method
        assert proof.container_removed is True
        assert proof.filesystem_removed is True
        assert proof.no_snapshot_retained is True
        assert proof.container_id
        assert executor.runtime.exists(proof.container_id) is False
        assert receipt.signature
        assert verify_receipt_signature(receipt, executor.signer.public_key) is True

        return {
            "scenario": scenario,
            "execution": "timed_out" if timed_out else "completed",
            "success": result.success,
            "pytest_exit_code": pytest_exit_code,
            "worker_container_exit_code": container_exit_code,
            "total": result.report.total,
            "passed": result.report.passed,
            "failed": result.report.failed,
            "skipped": result.report.skipped,
            "collection_error": result.report.collection_error,
            "container_removed": proof.container_removed,
            "filesystem_removed": proof.filesystem_removed,
            "filesystem_wipe_method": proof.filesystem_wipe_method,
            "no_snapshot_retained": proof.no_snapshot_retained,
            "in_container_network_canary": (
                "blocked" if scenario != "timeout" else "not_reached_due_to_timeout"
            ),
            "receipt_signature_valid": True,
        }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", default="workflo-worker:ci")
    parser.add_argument(
        "--scenarios",
        default="pass,fail,empty,timeout",
        help="unique comma-separated subset of pass,fail,empty,timeout",
    )
    parser.add_argument("--output", type=Path, help="write a machine-readable result file")
    args = parser.parse_args()

    scenarios = [part.strip() for part in args.scenarios.split(",") if part.strip()]
    if not scenarios or len(scenarios) != len(set(scenarios)) or set(scenarios) - SCENARIOS:
        parser.error("scenarios must be a unique non-empty subset of pass,fail,empty,timeout")

    environment = docker_environment(args.image)
    reports = [execute(args.image, scenario) for scenario in scenarios]
    payload = {
        "qualification": "docker-development-only",
        "created_at": datetime.now(UTC).isoformat(),
        "environment": environment,
        "results": reports,
        "all_scenarios_passed": True,
    }
    rendered = json.dumps(payload, sort_keys=True, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
        args.output.chmod(0o644)
    print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
