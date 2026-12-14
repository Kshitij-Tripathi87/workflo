from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.qualify_shared_runner import QualificationError, validate_completed_run  # noqa: E402


RUN_ID = "00000000-0000-4000-8000-000000000001"
COMMIT = "a" * 40
POLICY = "sha256:" + "f" * 64
EVIDENCE = {
    "source_digest": "sha256:" + "1" * 64,
    "image_digest": "sha256:" + "2" * 64,
    "report_digest": "sha256:" + "3" * 64,
    "receipt_digest": "sha256:" + "4" * 64,
}


def run_detail(*, qa="pass"):
    if qa == "pass":
        pytest_result = {
            "exit_code": 0,
            "timed_out": False,
            "total": 2,
            "passed": 2,
            "failed": 0,
            "skipped": 0,
            "duration_ms": 150,
            "test_results": [
                {"nodeid": "tests/test_one.py::test_one", "status": "passed", "duration_ms": 70},
                {"nodeid": "tests/test_two.py::test_two", "status": "passed", "duration_ms": 80},
            ],
            "test_results_truncated": False,
        }
    elif qa == "fail":
        pytest_result = {
            "exit_code": 1,
            "timed_out": False,
            "total": 2,
            "passed": 1,
            "failed": 1,
            "skipped": 0,
            "duration_ms": 150,
            "test_results": [
                {"nodeid": "tests/test_one.py::test_one", "status": "passed", "duration_ms": 70},
                {"nodeid": "tests/test_two.py::test_two", "status": "failed", "duration_ms": 80},
            ],
            "test_results_truncated": False,
        }
    else:
        pytest_result = {
            "exit_code": 5,
            "timed_out": False,
            "total": 0,
            "passed": 0,
            "failed": 0,
            "skipped": 0,
            "duration_ms": 0,
            "test_results": [],
            "test_results_truncated": False,
        }

    return {
        "id": RUN_ID,
        "status": "completed",
        "attempt_id": "00000000-0000-4000-8000-000000000002",
        "commit": COMMIT,
        "policy_digest": POLICY,
        "summary_json": {
            "execution": "completed",
            "qa": qa,
            "trust": "unknown",
            "host_stop_confirmed": True,
            "pytest": pytest_result,
            "evidence": dict(EVIDENCE),
        },
    }


def validate(detail, expected="pass"):
    return validate_completed_run(
        detail,
        run_id=RUN_ID,
        commit=COMMIT,
        policy_digest=POLICY,
        expected_qa=expected,
    )


def test_live_qualification_accepts_evidence_backed_pass():
    result = validate(run_detail())

    assert result["execution"] == "completed"
    assert result["qa"] == "pass"
    assert result["trust"] == "unknown"
    assert result["host_stop_confirmed"] is True
    assert result["pytest"]["passed"] == 2
    assert result["evidence"] == EVIDENCE


def test_live_qualification_accepts_a_real_test_failure_as_qa_fail():
    result = validate(run_detail(qa="fail"), expected="fail")

    assert result["execution"] == "completed"
    assert result["qa"] == "fail"
    assert result["pytest"]["failed"] == 1


def test_live_qualification_accepts_zero_tests_only_as_inconclusive():
    result = validate(run_detail(qa="inconclusive"), expected="inconclusive")

    assert result["qa"] == "inconclusive"
    assert result["pytest"]["total"] == 0


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d["summary_json"].update(host_stop_confirmed=False),
        lambda d: d["summary_json"].update(trust="verified_clean"),
        lambda d: d["summary_json"].update(execution="infrastructure_failed"),
        lambda d: d["summary_json"]["evidence"].update(receipt_digest=""),
        lambda d: d["summary_json"]["pytest"].update(exit_code=1),
        lambda d: d["summary_json"]["pytest"].update(failed=1),
        lambda d: d["summary_json"]["pytest"]["test_results"][0].update(status="failed"),
        lambda d: d.update(commit="b" * 40),
        lambda d: d.update(policy_digest="sha256:" + "e" * 64),
        lambda d: d.update(status="infrastructure_failed"),
    ],
)
def test_live_qualification_rejects_inconsistent_or_untrusted_pass(mutate):
    detail = run_detail()
    mutate(detail)

    with pytest.raises(QualificationError):
        validate(detail)


def test_live_qualification_rejects_wrong_expected_qa():
    with pytest.raises(QualificationError, match="expected QA"):
        validate(run_detail(qa="fail"), expected="pass")
