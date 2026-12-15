from uuid import uuid4

import pytest
from pydantic import ValidationError

from workflo_schema.contracts.dispatch import Completion


def passing_payload():
    return {
        "schema_version": "2",
        "lease_id": uuid4(),
        "generation": 1,
        "sequence": 1,
        "qa": "pass",
        "source_digest": "sha256:" + "a" * 64,
        "image_digest": "sha256:" + "b" * 64,
        "report_digest": "sha256:" + "c" * 64,
        "receipt_digest": "sha256:" + "d" * 64,
        "pytest_exit_code": 0,
        "pytest_timed_out": False,
        "total": 3,
        "passed": 2,
        "failed": 0,
        "skipped": 1,
        "duration_ms": 120,
        "test_results": [
            {
                "nodeid": "tests/test_api.py::test_create",
                "status": "passed",
                "duration_ms": 30,
            },
            {
                "nodeid": "tests/test_api.py::test_read",
                "status": "passed",
                "duration_ms": 40,
            },
            {
                "nodeid": "tests/test_api.py::test_optional",
                "status": "skipped",
                "duration_ms": 0,
            },
        ],
        "test_results_truncated": False,
    }


def test_completion_accepts_consistent_evidence_backed_qa_pass():
    result = Completion(**passing_payload())

    assert result.qa == "pass"
    assert result.total == 3
    assert result.passed == 2
    assert result.failed == 0
    assert len(result.test_results) == 3


@pytest.mark.parametrize(
    "changes",
    [
        {"pytest_exit_code": 1},
        {"pytest_timed_out": True},
        {"total": 0, "passed": 0, "skipped": 0, "test_results": []},
        {"failed": 1, "passed": 1},
        {"total": 4},
        {"duration_ms": -1},
        {"source_digest": ""},
        {"receipt_digest": ""},
        {"test_results": []},
        {
            "test_results": [
                {
                    "nodeid": "tests/test_api.py::test_create",
                    "status": "failed",
                    "duration_ms": 30,
                },
                {
                    "nodeid": "tests/test_api.py::test_read",
                    "status": "passed",
                    "duration_ms": 40,
                },
                {
                    "nodeid": "tests/test_api.py::test_optional",
                    "status": "skipped",
                    "duration_ms": 0,
                },
            ]
        },
        {"test_results_truncated": True},
    ],
)
def test_completion_rejects_unsubstantiated_qa_pass(changes):
    payload = passing_payload()
    payload.update(changes)

    with pytest.raises(ValidationError):
        Completion(**payload)


def test_completion_accepts_consistent_truncated_qa_pass():
    payload = passing_payload()
    payload.update(
        {
            "total": 251,
            "passed": 250,
            "failed": 0,
            "skipped": 1,
            "test_results": [
                {
                    "nodeid": f"tests/test_api.py::test_case_{index}",
                    "status": "passed",
                    "duration_ms": 1,
                }
                for index in range(250)
            ],
            "test_results_truncated": True,
        }
    )

    result = Completion(**payload)

    assert result.total == 251
    assert result.test_results_truncated is True
    assert len(result.test_results) == 250


def test_completion_counts_error_cases_as_failed():
    payload = passing_payload()
    payload["test_results"][0]["status"] = "error"

    with pytest.raises(ValidationError):
        Completion(**payload)
