from __future__ import annotations

import pytest

from scripts.qualification.primary_two_host_failover import (
    validate_distinct_host_pair,
    validate_qualification_commit,
    validate_takeover_history,
)


def valid_task(second_status: str = "completed") -> dict:
    return {
        "generation": 2,
        "history": [
            {"runner_id": "primary-runner", "status": "expired", "expires": 100},
            {"runner_id": "standby-runner", "status": second_status, "expires": 160},
        ],
    }


def test_distinct_host_and_runner_pair_is_accepted() -> None:
    validate_distinct_host_pair("host-a-fingerprint", "host-b-fingerprint", "primary-runner", "standby-runner")


@pytest.mark.parametrize(
    "values",
    [
        ("same", "same", "primary", "standby"),
        ("host-a", "host-b", "same", "same"),
        ("", "host-b", "primary", "standby"),
    ],
)
def test_same_or_missing_host_or_runner_identity_is_rejected(values: tuple[str, str, str, str]) -> None:
    with pytest.raises(RuntimeError):
        validate_distinct_host_pair(*values)


def test_takeover_requires_expired_primary_generation_and_standby_generation_two() -> None:
    history = validate_takeover_history(valid_task(), "primary-runner", "standby-runner", final=True)
    assert len(history) == 2
    assert history[0]["status"] == "expired"
    assert history[1]["status"] == "completed"


@pytest.mark.parametrize(
    "task",
    [
        {"generation": 1, "history": [{"runner_id": "primary-runner", "status": "expired"}]},
        {
            "generation": 2,
            "history": [
                {"runner_id": "primary-runner", "status": "leased"},
                {"runner_id": "standby-runner", "status": "completed"},
            ],
        },
        {
            "generation": 2,
            "history": [
                {"runner_id": "primary-runner", "status": "expired"},
                {"runner_id": "other-runner", "status": "completed"},
            ],
        },
    ],
)
def test_incorrect_lease_history_is_rejected(task: dict) -> None:
    with pytest.raises(RuntimeError):
        validate_takeover_history(task, "primary-runner", "standby-runner", final=True)


def test_nonterminal_standby_generation_may_be_observed_before_final_completion() -> None:
    history = validate_takeover_history(
        valid_task("leased"), "primary-runner", "standby-runner", final=False
    )
    assert history[1]["status"] == "leased"
    with pytest.raises(RuntimeError):
        validate_takeover_history(valid_task("leased"), "primary-runner", "standby-runner", final=True)

def test_qualification_commit_must_match_checked_out_sha() -> None:
    sha = "a" * 40
    assert validate_qualification_commit(sha.upper(), sha) == sha


@pytest.mark.parametrize(
    "commit, checked_out",
    [
        ("0" * 40, "a" * 40),
        ("a" * 39, "a" * 40),
        ("b" * 40, "a" * 40),
        ("a" * 40, ""),
    ],
)
def test_qualification_rejects_unpinned_commit(commit: str, checked_out: str) -> None:
    with pytest.raises(RuntimeError):
        validate_qualification_commit(commit, checked_out)
