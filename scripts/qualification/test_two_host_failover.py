from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import pytest

from scripts.qualification.primary_two_host_failover import (
    validate_distinct_host_pair,
    validate_qualification_commit,
    validate_takeover_history,
)
from scripts.qualification.verify_two_host_evidence import verify_reports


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

def valid_host_reports() -> tuple[dict, dict]:
    primary_host = "a" * 64
    standby_host = "b" * 64
    primary_runner = "11111111-1111-4111-8111-111111111111"
    standby_runner = "22222222-2222-4222-8222-222222222222"
    commit_sha = "c" * 40
    cycles = [
        {
            "cycle": index,
            "run_id": f"run-{index}",
            "attempt_id": f"attempt-{index}",
            "graph_id": f"graph-{index}",
            "primary_lease_generation": 1,
            "standby_lease_generation": 2,
            "primary_history_status": "expired",
            "standby_history_status": "completed",
            "primary_lease_expires_epoch": 1_000,
            "standby_generation_2_observed_epoch": 1_005,
            "observed_after_expiry_seconds": 5,
            "stale_primary_completion_http_status": 409,
            "final_graph_state": "completed",
            "final_task_state": "completed",
            "primary_runner_id": primary_runner,
            "standby_runner_id": standby_runner,
        }
        for index in range(1, 4)
    ]
    primary = {
        "passed": True,
        "passed_cycles": 3,
        "repeat_count": 3,
        "commit_sha": commit_sha,
        "primary_host_id": primary_host,
        "primary_machine_fingerprint": primary_host,
        "primary_runner_id": primary_runner,
        "primary_runner_name": "host-a-runner",
        "standby_host_id": standby_host,
        "standby_runner_id": standby_runner,
        "standby_runner_name": "host-b-runner",
        "cycles": cycles,
    }
    started_at = datetime(2026, 12, 26, 0, 0, tzinfo=timezone.utc)
    standby = {
        "standby_worker_window": "completed",
        "commit_sha": commit_sha,
        "standby_runner_name": "host-b-runner",
        "started_at": started_at.isoformat(),
        "completed_at": (started_at + timedelta(seconds=420)).isoformat(),
        "duration_seconds": 420,
        "measured_duration_seconds": 420,
        "standby_host_id": standby_host,
        "standby_runner_id": standby_runner,
        "primary_host_id": primary_host,
        "primary_runner_id": primary_runner,
    }
    return primary, standby


def test_joined_host_reports_require_cross_matched_distinct_hosts() -> None:
    primary, standby = valid_host_reports()
    result = verify_reports(primary, standby, "c" * 40)
    assert result["passed"] is True
    assert result["distinct_machine_identity_pair"] is True
    assert result["physical_host_attestation_required"] is True
    assert result["cross_report_identity_match"] is True
    assert result["stale_primary_results_rejected"] == 3


@pytest.mark.parametrize(
    ("tamper", "message"),
    [
        ("standby-host", "Host A's expected Host B fingerprint"),
        ("primary-host", "Host B's expected Host A fingerprint"),
        ("runner", "Host B's measured runner ID"),
        ("same-host", "identical"),
        ("cycle", "stale primary completion"),
        ("commit", "standby report commit SHA"),
        ("runner-name", "Host B runner name"),
        ("expiry", "not observed after primary lease expiry"),
    ],
)
def test_joined_host_reports_reject_cross_identity_or_cycle_failures(
    tamper: str, message: str
) -> None:
    primary, standby = valid_host_reports()
    if tamper == "standby-host":
        standby["standby_host_id"] = "d" * 64
    elif tamper == "primary-host":
        standby["primary_host_id"] = "e" * 64
    elif tamper == "runner":
        standby["standby_runner_id"] = "33333333-3333-4333-8333-333333333333"
    elif tamper == "same-host":
        primary["standby_host_id"] = primary["primary_machine_fingerprint"]
        standby["standby_host_id"] = primary["primary_machine_fingerprint"]
    elif tamper == "commit":
        standby["commit_sha"] = "d" * 40
    elif tamper == "runner-name":
        standby["standby_runner_name"] = "unexpected-runner"
    elif tamper == "expiry":
        primary["cycles"][1]["standby_generation_2_observed_epoch"] = 999
        primary["cycles"][1]["observed_after_expiry_seconds"] = 0
    else:
        primary["cycles"][1]["stale_primary_completion_http_status"] = 200
    with pytest.raises(RuntimeError, match=message):
        verify_reports(primary, standby, "c" * 40)

def test_joined_host_reports_reject_inverted_wall_clock_timestamps() -> None:
    primary, standby = valid_host_reports()
    standby["completed_at"] = (
        datetime.fromisoformat(standby["started_at"]) - timedelta(seconds=1)
    ).isoformat()
    with pytest.raises(RuntimeError, match="420-second window"):
        verify_reports(primary, standby, "c" * 40)

def test_two_host_workflow_uses_one_explicit_commit_for_all_jobs() -> None:
    workflow_path = (
        Path(__file__).resolve().parents[2]
        / ".github"
        / "workflows"
        / "two-host-failover-qualification.yml"
    )
    workflow = workflow_path.read_text(encoding="utf-8")
    selected = "${{ inputs.commit_sha || github.sha }}"
    assert workflow.count(f"ref: {selected}") == 3
    assert workflow.count(f"WORKFLO_QUALIFICATION_CHECKOUT_SHA: {selected}") == 2
    assert f'--commit-sha "{selected}"' in workflow


def test_two_host_workflow_gates_both_self_hosted_jobs() -> None:
    workflow_path = (
        Path(__file__).resolve().parents[2]
        / ".github"
        / "workflows"
        / "two-host-failover-qualification.yml"
    )
    workflow = workflow_path.read_text(encoding="utf-8")
    assert workflow.count("environment: two-host-qualification") == 2
    assert workflow.count("WORKFLO_TWO_HOST_ENV_GUARD: ${{ secrets.WORKFLO_TWO_HOST_ENV_GUARD }}") == 2
    assert "workflo-host-a" in workflow
    assert "workflo-host-b" in workflow
    assert "verify-host-pair-evidence:" in workflow

    host_b = workflow.split("  standby-host-b:", 1)[1].split("  primary-host-a:", 1)[0]
    host_a = workflow.split("  primary-host-a:", 1)[1].split("  verify-host-pair-evidence:", 1)[0]
    for host_job in (host_a, host_b):
        guard = host_job.index("Fail closed unless protected Environment is provisioned")
        checkout = host_job.index("uses: actions/checkout@")
        assert guard < checkout
        assert 'test "${WORKFLO_TWO_HOST_ENV_GUARD:-}" = "workflo-two-host-qualification-v1"' in host_job

def test_joined_host_reports_reject_short_monotonic_standby_window() -> None:
    primary, standby = valid_host_reports()
    standby["measured_duration_seconds"] = 60
    with pytest.raises(RuntimeError, match="420-second window"):
        verify_reports(primary, standby, "c" * 40)

