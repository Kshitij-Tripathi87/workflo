#!/usr/bin/env python3
"""Join primary and standby artifacts into one fail-closed host-pair verdict."""
from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any


_SHA40 = re.compile(r"^[0-9a-f]{40}$")
_SHA64 = re.compile(r"^[0-9a-f]{64}$")


def _load_object(path: Path, label: str) -> dict[str, Any]:
    if path.is_symlink() or not path.is_file():
        raise RuntimeError(f"{label} evidence file is missing or unsafe")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"{label} evidence file is invalid JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise RuntimeError(f"{label} evidence must be a JSON object")
    return value


def verify_reports(
    primary: dict[str, Any],
    standby: dict[str, Any],
    expected_commit_sha: str,
) -> dict[str, Any]:
    """Verify both reports describe the same two distinct physical-host identities."""
    commit = expected_commit_sha.lower()
    if not _SHA40.fullmatch(commit) or commit == "0" * 40:
        raise RuntimeError("expected commit SHA must be a full non-zero Git SHA")

    if primary.get("passed") is not True:
        raise RuntimeError("primary report does not declare all failover cycles passed")
    if primary.get("commit_sha") != commit:
        raise RuntimeError("primary report commit SHA does not match the workflow checkout")
    if primary.get("repeat_count") != 3 or primary.get("passed_cycles") != 3:
        raise RuntimeError("primary report must contain exactly three successful cycles")
    if standby.get("standby_worker_window") != "completed":
        raise RuntimeError("standby worker window did not complete")
    if standby.get("commit_sha") != commit:
        raise RuntimeError("standby report commit SHA does not match the selected workflow checkout")
    try:
        started_at = datetime.fromisoformat(str(standby["started_at"]).replace("Z", "+00:00"))
        completed_at = datetime.fromisoformat(str(standby["completed_at"]).replace("Z", "+00:00"))
    except (KeyError, TypeError, ValueError) as exc:
        raise RuntimeError("standby worker timestamps are missing or invalid") from exc
    if started_at.tzinfo is None or completed_at.tzinfo is None:
        raise RuntimeError("standby worker timestamps must include a timezone")
    wall_clock_window_seconds = (completed_at - started_at).total_seconds()
    measured_window_seconds = standby.get("measured_duration_seconds")
    if (
        standby.get("duration_seconds") != 420
        or type(measured_window_seconds) is not int
        or not 400 <= measured_window_seconds <= 600
        or wall_clock_window_seconds <= 0
    ):
        raise RuntimeError("standby worker did not remain active for the required 420-second window")

    primary_host = primary.get("primary_machine_fingerprint")
    primary_configured = primary.get("primary_host_id")
    standby_expected = primary.get("standby_host_id")
    standby_actual = standby.get("standby_host_id")
    primary_expected_by_standby = standby.get("primary_host_id")
    primary_runner = primary.get("primary_runner_id")
    standby_runner = primary.get("standby_runner_id")
    primary_runner_name = primary.get("primary_runner_name")
    expected_standby_runner_name = primary.get("standby_runner_name")
    actual_standby_runner_name = standby.get("standby_runner_name")

    if not all(isinstance(v, str) and v.strip() for v in (
        primary_host, primary_configured, standby_expected, standby_actual,
        primary_expected_by_standby, primary_runner, standby_runner,
        primary_runner_name, expected_standby_runner_name, actual_standby_runner_name,
    )):
        raise RuntimeError("host-pair reports are missing host fingerprints or runner IDs")
    for label, fingerprint in (
        ("Host A", primary_host),
        ("Host B", standby_actual),
        ("Host A configured", primary_configured),
        ("Host B expected", standby_expected),
        ("Host A expected by Host B", primary_expected_by_standby),
    ):
        if not _SHA64.fullmatch(fingerprint):
            raise RuntimeError(f"{label} machine fingerprint is not a lowercase SHA-256 digest")
    if primary_host != primary_configured:
        raise RuntimeError("Host A configured identity differs from its measured fingerprint")
    if standby_expected != standby_actual:
        raise RuntimeError("Host A's expected Host B fingerprint differs from Host B's measured fingerprint")
    if primary_expected_by_standby != primary_host:
        raise RuntimeError("Host B's expected Host A fingerprint differs from Host A's measured fingerprint")
    if primary_host == standby_actual:
        raise RuntimeError("primary and standby machine fingerprints are identical")
    if primary_runner == standby_runner:
        raise RuntimeError("primary and standby runner IDs are identical")
    if standby.get("primary_runner_id") != primary_runner:
        raise RuntimeError("Host B's configured primary runner ID does not match Host A")
    if standby.get("standby_runner_id") != standby_runner:
        raise RuntimeError("Host B's measured runner ID does not match Host A's standby assignment")
    if expected_standby_runner_name != actual_standby_runner_name:
        raise RuntimeError("Host B runner name does not match Host A's configured standby runner")
    if primary_runner_name == actual_standby_runner_name:
        raise RuntimeError("Primary and standby GitHub runner names are identical")

    cycles = primary.get("cycles")
    if not isinstance(cycles, list) or len(cycles) != 3:
        raise RuntimeError("primary report does not contain three cycle records")
    cycle_ids = []
    for expected_index, cycle in enumerate(cycles, start=1):
        if not isinstance(cycle, dict) or cycle.get("cycle") != expected_index:
            raise RuntimeError("cycle records are malformed or out of order")
        if cycle.get("final_graph_state") != "completed" or cycle.get("final_task_state") != "completed":
            raise RuntimeError(f"cycle {expected_index} did not finish its graph and task")
        if cycle.get("primary_history_status") != "expired":
            raise RuntimeError(f"cycle {expected_index} did not fence the expired primary lease")
        if cycle.get("standby_history_status") != "completed":
            raise RuntimeError(f"cycle {expected_index} did not complete on standby generation 2")
        if cycle.get("primary_lease_generation") != 1 or cycle.get("standby_lease_generation") != 2:
            raise RuntimeError(f"cycle {expected_index} has unexpected lease generations")
        lease_expiry = cycle.get("primary_lease_expires_epoch")
        standby_observed = cycle.get("standby_generation_2_observed_epoch")
        observed_delta = cycle.get("observed_after_expiry_seconds")
        if any(type(value) is not int for value in (lease_expiry, standby_observed, observed_delta)):
            raise RuntimeError(f"cycle {expected_index} is missing integer lease-expiry observations")
        if standby_observed < lease_expiry or observed_delta != standby_observed - lease_expiry:
            raise RuntimeError(f"cycle {expected_index} standby claim was not observed after primary lease expiry")
        if cycle.get("stale_primary_completion_http_status") not in (403, 409):
            raise RuntimeError(f"cycle {expected_index} did not reject the stale primary completion")
        if cycle.get("primary_runner_id") != primary_runner or cycle.get("standby_runner_id") != standby_runner:
            raise RuntimeError(f"cycle {expected_index} runner identity differs from the host-pair report")
        for field in ("run_id", "attempt_id", "graph_id"):
            if not isinstance(cycle.get(field), str) or not cycle[field].strip():
                raise RuntimeError(f"cycle {expected_index} is missing {field}")
        cycle_ids.append(cycle["graph_id"])

    if len(set(cycle_ids)) != 3:
        raise RuntimeError("each failover cycle must use a fresh graph ID")

    return {
        "schema_version": "workflo.two-host-evidence-join.v1",
        "passed": True,
        "commit_sha": commit,
        "primary_host_fingerprint": primary_host,
        "standby_host_fingerprint": standby_actual,
        "primary_runner_id": primary_runner,
        "standby_runner_id": standby_runner,
        "passed_cycles": 3,
        "stale_primary_results_rejected": 3,
        "distinct_machine_identity_pair": True,
        "physical_host_attestation_required": True,
        "cross_report_identity_match": True,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify joined physical two-host failover evidence")
    parser.add_argument("--primary", type=Path, required=True)
    parser.add_argument("--standby", type=Path, required=True)
    parser.add_argument("--commit-sha", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = verify_reports(
            _load_object(args.primary, "primary"),
            _load_object(args.standby, "standby"),
            args.commit_sha,
        )
    except Exception as exc:
        result = {
            "schema_version": "workflo.two-host-evidence-join.v1",
            "passed": False,
            "error_type": type(exc).__name__,
            "error": str(exc),
        }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("passed") is True else 1


if __name__ == "__main__":
    raise SystemExit(main())
