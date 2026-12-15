"""Tests proving pytest's status is distinct from the worker container status."""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from workflo_schema import RunSummary
from workflo_worker import executor


class Recorder:
    def __init__(self):
        self.lines: list[str] = []

    def log(self, value: str) -> None:
        self.lines.append(value)


@pytest.mark.parametrize(
    ("exit_code", "total", "passed", "failed", "has_collection_error"),
    [
        (0, 2, 2, 0, False),
        (1, 2, 1, 1, False),
        (5, 0, 0, 0, True),
    ],
)
def test_pytest_exit_code_is_preserved_in_worker_report(
    monkeypatch, tmp_path, exit_code, total, passed, failed, has_collection_error
):
    monkeypatch.setenv("WORKFLO_REPO_PATH", str(tmp_path / "no-repo"))
    monkeypatch.setenv("PROBE_GROUPS", '["surface"]')
    original_mkstemp = tempfile.mkstemp

    def make_results_file(*, suffix, prefix):
        return original_mkstemp(suffix=suffix, prefix=prefix, dir=tmp_path)

    monkeypatch.setattr(executor.tempfile, "mkstemp", make_results_file)
    monkeypatch.setattr(
        executor,
        "_parse_results",
        lambda _: RunSummary(total=total, passed=passed, failed=failed),
    )
    monkeypatch.setattr(
        executor.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=exit_code, stdout="pytest output", stderr="pytest diagnostic"
        ),
    )
    monkeypatch.setattr(
        executor,
        "_run_canary_check",
        lambda: {
            "attempted_at": "2026-12-14T00:00:00+00:00",
            "target_host": "https://example.com",
            "request_succeeded": False,
            "error": "network is unreachable",
        },
    )

    recorder = Recorder()
    summary = executor.execute_run({"goal": "security", "markers": []}, recorder)

    assert summary.pytest_exit_code == exit_code
    assert summary.pytest_timed_out is False
    assert bool(summary.collection_error) is has_collection_error
    report_line = next(line for line in recorder.lines if line.startswith("WORKFLO_REPORT:"))
    report = json.loads(report_line.partition(":")[2])
    assert report["pytest_exit_code"] == exit_code
    assert report["pytest_timed_out"] is False
    assert (report["total"], report["passed"], report["failed"]) == (
        total,
        passed,
        failed,
    )


def test_pytest_timeout_is_explicit_and_not_a_clean_zero_result(monkeypatch, tmp_path):
    monkeypatch.setenv("WORKFLO_REPO_PATH", str(tmp_path / "no-repo"))
    monkeypatch.setenv("PROBE_GROUPS", '["surface"]')
    original_mkstemp = tempfile.mkstemp

    def make_results_file(*, suffix, prefix):
        return original_mkstemp(suffix=suffix, prefix=prefix, dir=tmp_path)

    monkeypatch.setattr(executor.tempfile, "mkstemp", make_results_file)
    monkeypatch.setattr(executor, "_parse_results", lambda _: RunSummary())

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd=args[0], timeout=kwargs["timeout"])

    monkeypatch.setattr(executor.subprocess, "run", timeout)
    monkeypatch.setattr(
        executor,
        "_run_canary_check",
        lambda: {
            "attempted_at": "2026-12-14T00:00:00+00:00",
            "target_host": "https://example.com",
            "request_succeeded": False,
            "error": "network is unreachable",
        },
    )

    recorder = Recorder()
    summary = executor.execute_run({"goal": "security", "markers": []}, recorder)

    assert summary.pytest_exit_code is None
    assert summary.pytest_timed_out is True
    assert summary.collection_error and "timeout" in summary.collection_error.lower()
    report_line = next(line for line in recorder.lines if line.startswith("WORKFLO_REPORT:"))
    report = json.loads(report_line.partition(":")[2])
    assert report["pytest_exit_code"] is None
    assert report["pytest_timed_out"] is True
    assert "timeout" in report["collection_error"].lower()
