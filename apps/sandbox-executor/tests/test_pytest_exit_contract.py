"""Contract tests for pytest status in the signed sandbox run report."""

import json

from workflo_executor import SandboxExecutor
from workflo_executor.docker_runner import ContainerResult


def test_parser_preserves_pytest_exit_code_and_timeout_flag():
    executor = SandboxExecutor()
    output = "WORKFLO_REPORT: " + json.dumps(
        {
            "total": 2,
            "passed": 1,
            "failed": 1,
            "skipped": 0,
            "pytest_exit_code": 1,
            "pytest_timed_out": False,
        }
    )
    result = ContainerResult(
        container_id="fixture-container",
        returncode=0,
        stdout=output,
        stderr="",
    )

    report = executor._parse_run_report(result, "fixture-sandbox", 1.25)

    assert report is not None
    assert report.pytest_exit_code == 1
    assert report.pytest_timed_out is False
    assert (report.total, report.passed, report.failed) == (2, 1, 1)


def test_parser_defaults_legacy_report_to_unknown_exit_code():
    result = ContainerResult(
        container_id="legacy-container",
        returncode=0,
        stdout='WORKFLO_REPORT: {"total": 1, "passed": 1, "failed": 0}',
        stderr="",
    )
    report = SandboxExecutor()._parse_run_report(result, "legacy-sandbox", 0.5)

    assert report is not None
    assert report.pytest_exit_code is None
    assert report.pytest_timed_out is False
