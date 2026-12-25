"""Host observations constrain reports. Workload counts remain untrusted."""
import json
import os

import pytest

from sandbox_runtime.workloads.test import _parse_test_output


def sample():
    return {"exitcode": 0, "summary": {"total": 1, "collected": 1, "passed": 1},
            "tests": [{"nodeid": "test_example.py::test_sample", "outcome": "passed",
                       "setup": {"outcome": "passed"}, "call": {"outcome": "passed"},
                       "teardown": {"outcome": "passed"}}]}


def parse(tmp_path, report, code=0):
    (tmp_path / "pytest-report.json").write_text(json.dumps(report))
    return _parse_test_output(tmp_path, b"250 passed", b"", code)


@pytest.mark.parametrize("code", [1, 2, 3, 4, 5, -9, 159])
def test_process_exit_overrules_pass(tmp_path, code):
    result = parse(tmp_path, sample(), code)
    assert result["collection_error"] and result["passed"] == 0


@pytest.mark.parametrize("change", ["empty", "forged", "duplicate", "skips", "fixture",
                                    "missing", "collection", "negative", "boolean", "phase"])
def test_reject_incomplete_evidence(tmp_path, change):
    data = sample()
    case, summary = data["tests"][0], data["summary"]
    if change == "empty":
        data["tests"] = []
        summary.update(total=0, collected=0, passed=0)
    elif change == "forged":
        summary.update(passed=250, total=250, collected=250)
    elif change == "duplicate":
        data["tests"].append(case)
        summary.update(passed=2, total=2, collected=2)
    elif change == "skips":
        case["call"]["outcome"] = case["outcome"] = "skipped"
        summary.update(passed=0, skipped=1)
    elif change == "fixture":
        case["teardown"]["outcome"] = "failed"
    elif change == "missing":
        del case["call"]
    elif change == "collection":
        summary["error"] = 1
    elif change == "negative":
        summary["skipped"] = -1
    elif change == "boolean":
        summary["passed"] = True
    else:
        case["call"]["outcome"] = "failed"
    result = parse(tmp_path, data)
    assert result["collection_error"] and result["passed"] == 0


@pytest.mark.parametrize("code", [0, 1])
def test_matching_outcomes(tmp_path, code):
    data = sample()
    if code:
        data["exitcode"] = 1
        data["summary"].update(failed=1, passed=0)
        case = data["tests"][0]
        case["outcome"] = case["call"]["outcome"] = "failed"
    result = parse(tmp_path, data, code)
    assert not result["collection_error"]
    assert result["failed"] == code and result["passed"] == 1 - code


@pytest.mark.parametrize("kind", ["missing", "json", "duplicate", "oversize", "link", "pipe"])
def test_report_file_boundary(tmp_path, kind):
    path = tmp_path / "pytest-report.json"
    if kind == "link":
        target = tmp_path / "other"
        target.write_text(json.dumps(sample()))
        path.symlink_to(target)
    elif kind == "pipe":
        os.mkfifo(path)
    elif kind == "json":
        path.write_bytes(b"{")
    elif kind == "oversize":
        with path.open("wb") as f:
            f.truncate(17 << 20)
    elif kind == "duplicate":
        path.write_text('{"exitcode":1,' + json.dumps(sample())[1:])
    assert _parse_test_output(tmp_path, b"", b"", 0)["collection_error"]


def test_host_log_replaces_link_without_writing_target(tmp_path):
    from sandbox_runtime.evidence import EvidenceCollector

    evidence = EvidenceCollector(tmp_path / "bundle")
    target = tmp_path / "unrelated"
    target.write_bytes(b"untouched")
    path = evidence.artifacts_dir / "test_stdout.txt"
    path.symlink_to(target)
    evidence.write_artifact(path.name, b"captured")
    assert path.read_bytes() == b"captured" and not path.is_symlink()
    assert target.read_bytes() == b"untouched"


def test_rejected_report_link_is_not_followed_during_finalization(tmp_path):
    from sandbox_runtime.evidence import EvidenceCollector

    evidence = EvidenceCollector(tmp_path / "bundle")
    (evidence.artifacts_dir / "pytest-report.json").symlink_to(tmp_path / "outside")
    with pytest.raises(ValueError, match="unsafe evidence"):
        evidence.finalize([], "run", "sandbox")
