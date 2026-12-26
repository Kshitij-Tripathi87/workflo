"""Test sandbox workload - runs pytest/Vitest/etc."""

from __future__ import annotations

import asyncio
import json
import os
import stat
import subprocess
import time
from pathlib import Path

from sandbox_runtime.process_cleanup import kill_and_reap
from sandbox_runtime.config import BwrapConfig, RunConfig, WorkloadType, NetworkMode
from sandbox_runtime.bwrap import run_bwrap
from sandbox_runtime.seccomp import get_seccomp_profile
from sandbox_runtime.landlock import rules_for_workload
from sandbox_runtime.evidence import EvidenceCollector
from sandbox_runtime.workloads.util import cgroup_procs_for
from sandbox_runtime.process_control import kill_process_tree


async def run_test_workload(config: RunConfig, evidence: EvidenceCollector) -> dict:
    """Run test suite in isolated sandbox.

    Only the evidence *artifacts* directory is bound into the sandbox
    (at /workflo/artifacts) — the hash-chained ledger (events.jsonl),
    logs and traces stay host-side so the sandbox cannot tamper with
    them. Everything the test run writes to /workflo/artifacts therefore
    lands in the hash-covered artifacts directory.
    """

    # Host-side directories for this sandbox run
    run_dir = evidence.evidence_dir.parent
    workspace = run_dir / "workspace"
    tmp = run_dir / "tmp"
    home = run_dir / "home"

    # Build test command based on probe groups
    test_cmd = _build_test_command(config.probe_groups)

    bwrap_config = BwrapConfig(
        sandbox_id=f"{config.sandbox_id}-test",
        workload_type=WorkloadType.TEST,
        readonly_root=config.runtime_image,
        workspace_dir=workspace,
        evidence_dir=evidence.artifacts_dir,
        tmp_dir=tmp,
        home_dir=home,
        memory_mb=config.memory_mb,
        cpu_cores=config.cpu_cores,
        network_mode=NetworkMode.NONE,
        seccomp_profile=get_seccomp_profile(WorkloadType.TEST),
        landlock_rules=(
            rules_for_workload(WorkloadType.TEST)
            if getattr(config, "landlock_requested", False) else []
        ),
        landlock_mode=getattr(config, "security_mode", "compatible"),
        command=test_cmd,
        env={
            "WORKFLO_SANDBOX_ID": config.sandbox_id,
            "PROBE_GROUPS": json.dumps(config.probe_groups),
            # Runtime site-packages first (pytest + json-report plugin),
            # then the repo under test.
            "PYTHONPATH": "/opt/workflo/site:/workspace/repo:/workspace/prepared-site",
            "PATH": "/usr/bin:/bin",
            "HOME": "/home/workflo",
        },
        workdir="/workspace/repo",
        cgroup_procs=cgroup_procs_for(config),
    )

    started = time.monotonic()
    proc = run_bwrap(bwrap_config)

    # Drain pipes via communicate() — a bare wait() would risk deadlock
    # once the pytest JSON report grows past the pipe buffer size.
    loop = asyncio.get_event_loop()
    try:
        stdout, stderr = await loop.run_in_executor(
            None, lambda: proc.communicate(timeout=config.timeout_seconds)
        )
    except subprocess.TimeoutExpired:
        kill_process_tree(proc)
        raise TimeoutError(f"Tests timed out after {config.timeout_seconds}s")

    duration = time.monotonic() - started

    # Parse test results — the report was written by the sandbox process
    # to /workflo/artifacts/pytest-report.json, which is the host-side
    # artifacts dir bound into the sandbox.
    results = _parse_test_output(evidence.artifacts_dir, stdout, stderr, proc.returncode)

    evidence.write_event("TESTS_COMPLETED", {
        "returncode": proc.returncode,
        "count_source": "workload_reported",
        "collection_error": results["collection_error"],
        "total": results.get("total", 0),
        "passed": results.get("passed", 0),
        "failed": results.get("failed", 0),
    })

    # Write test output as artifact
    evidence.write_artifact("test_stdout.txt", stdout or b"")
    evidence.write_artifact("test_stderr.txt", stderr or b"")

    return {
        "proc": proc,
        "pid": proc.pid,
        "returncode": proc.returncode,
        "duration_seconds": duration,
        **results,
    }


def _build_test_command(probe_groups: list) -> list[str]:
    """Build test command based on probe groups."""
    cmd = ["python", "-m", "pytest", "-v", "--json-report", "--json-report-file=/workflo/artifacts/pytest-report.json"]

    # Add markers based on probe groups
    if "deep" in probe_groups or "aggressive" in probe_groups:
        # Model-generated tests will be in tests/
        pass

    return cmd


_MAX_REPORT = 16 * 1024 * 1024


def _unique_fields(items):
    fields = dict(items)
    if len(fields) != len(items):
        raise ValueError("duplicate JSON field")
    return fields


def _report_counts(report: dict, returncode: int) -> dict:
    """Check internal consistency only. The workload controls every JSON field."""
    if not isinstance(report, dict) or type(report.get("exitcode")) is not int:
        raise ValueError("missing report exit code")
    if report["exitcode"] != returncode:
        raise ValueError("conflicting exit codes")
    summary, cases = report.get("summary"), report.get("tests")
    if not isinstance(summary, dict) or not isinstance(cases, list) or not cases:
        raise ValueError("missing test cases")
    if any(type(n) is not int or n < 0 for n in summary.values()):
        raise ValueError("invalid count")
    if summary.get("total") != len(cases) or summary.get("collected") != len(cases):
        raise ValueError("incomplete collection")
    if any(summary.get(key, 0) for key in summary.keys() - {
        "total", "collected", "passed", "failed", "skipped"
    }):
        raise ValueError("unsupported result category")
    counts = dict(passed=0, failed=0, skipped=0)
    seen = set()
    for case in cases:
        node, outcome = case["nodeid"], case["outcome"]
        if not isinstance(node, str) or not node.strip() or node in seen:
            raise ValueError("invalid test identity")
        seen.add(node)
        counts[outcome] += 1
        if case["teardown"]["outcome"] != "passed":
            raise ValueError("teardown error")
        if outcome == "skipped" and case["setup"]["outcome"] == "skipped":
            if "call" in case:
                raise ValueError("unexpected call")
        elif case["setup"]["outcome"] != "passed" or case["call"]["outcome"] != outcome:
            raise ValueError("inconsistent test phases")
    if any(summary.get(k, 0) != v for k, v in counts.items()):
        raise ValueError("inconsistent summary")
    if not counts["passed"] + counts["failed"] or bool(counts["failed"]) != bool(returncode):
        raise ValueError("no executed tests or conflicting process status")
    return dict(total=len(cases), **counts, collection_error=None)


def _parse_test_output(artifacts_dir: Path, stdout: bytes, stderr: bytes, returncode: int) -> dict:
    """Never infer success from console output or an uncorroborated summary."""
    empty = dict(total=0, passed=0, failed=0, skipped=0)
    if type(returncode) is not int or returncode not in (0, 1):
        return dict(empty, collection_error=f"pytest did not complete (process exit {returncode})")
    try:
        path = artifacts_dir / "pytest-report.json"
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size > _MAX_REPORT:
                raise ValueError("invalid report file")
            raw = stream.read(_MAX_REPORT + 1)
        if len(raw) > _MAX_REPORT:
            raise ValueError("report too large")
        return _report_counts(json.loads(raw, object_pairs_hook=_unique_fields), returncode)
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        return dict(empty, collection_error="Missing, incomplete or inconsistent pytest evidence")
