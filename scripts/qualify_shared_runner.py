#!/usr/bin/env python3
"""Qualify one real shared run through an already-enrolled development runner.

This command intentionally submits customer code for execution. It therefore
requires an explicit confirmation flag, uses a user token from the environment,
pins the current project policy and an immutable commit, and verifies the
host-confirmed teardown plus API/CLI result parity. It does NOT qualify
Firecracker/KVM, production trust, or public-beta readiness.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import ssl
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import httpx
from pydantic import ValidationError

from workflo_schema.contracts.canonical import digest_of
from workflo_schema.contracts.dispatch import Admission, Admitted, Policy

_SHA256 = re.compile(r"sha256:[0-9a-f]{64}")
_COMMIT = re.compile(r"[0-9a-f]{40}")
_CASE_STATES = {"passed", "failed", "skipped", "error"}


class QualificationError(RuntimeError):
    """The live shared run did not satisfy its acceptance contract."""


def _digest(value: Any, name: str) -> str:
    if not isinstance(value, str) or not _SHA256.fullmatch(value):
        raise QualificationError(f"{name} is missing or is not a SHA-256 digest")
    return value


def validate_completed_run(
    detail: dict[str, Any],
    *,
    run_id: str,
    commit: str,
    policy_digest: str,
    expected_qa: str,
) -> dict[str, Any]:
    """Validate the persisted result without promoting development trust."""
    if detail.get("id") != run_id:
        raise QualificationError("the returned run ID does not match the admitted run")
    if detail.get("commit") != commit or detail.get("policy_digest") != policy_digest:
        raise QualificationError("the final run no longer matches its admitted source or policy")
    if detail.get("status") != "completed":
        raise QualificationError(
            f"the run did not complete successfully (status={detail.get('status')!r})"
        )

    summary = detail.get("summary_json")
    if not isinstance(summary, dict):
        raise QualificationError("the control plane has no persisted run summary")
    if summary.get("execution") != "completed":
        raise QualificationError("execution did not reach the completed state")
    if summary.get("host_stop_confirmed") is not True:
        raise QualificationError("host-confirmed teardown is missing")
    if summary.get("trust") != "unknown":
        raise QualificationError(
            "development Docker runs must remain explicitly untrusted"
        )
    qa = summary.get("qa")
    if qa not in {"pass", "fail", "inconclusive"}:
        raise QualificationError(f"unexpected QA outcome: {qa!r}")
    if qa != expected_qa:
        raise QualificationError(f"expected QA {expected_qa!r}, received {qa!r}")

    evidence = summary.get("evidence")
    if not isinstance(evidence, dict):
        raise QualificationError("the persisted evidence digest record is missing")
    for name in ("source_digest", "image_digest", "report_digest", "receipt_digest"):
        _digest(evidence.get(name), name)

    pytest_result = summary.get("pytest")
    if not isinstance(pytest_result, dict):
        raise QualificationError("the persisted pytest summary is missing")
    total = pytest_result.get("total")
    passed = pytest_result.get("passed")
    failed = pytest_result.get("failed")
    skipped = pytest_result.get("skipped")
    exit_code = pytest_result.get("exit_code")
    timed_out = pytest_result.get("timed_out")
    duration_ms = pytest_result.get("duration_ms")
    results = pytest_result.get("test_results")
    truncated = pytest_result.get("test_results_truncated")

    for name, value in (
        ("total", total),
        ("passed", passed),
        ("failed", failed),
        ("skipped", skipped),
        ("exit_code", exit_code),
        ("duration_ms", duration_ms),
    ):
        if isinstance(value, bool) or not isinstance(value, int):
            raise QualificationError(f"pytest {name} is absent or is not an integer")
    if not isinstance(timed_out, bool) or not isinstance(truncated, bool):
        raise QualificationError("pytest timeout/truncation markers are invalid")
    if total < 0 or passed < 0 or failed < 0 or skipped < 0 or duration_ms < -1:
        raise QualificationError("pytest counts or duration are outside their valid range")
    if not isinstance(results, list) or len(results) > 250:
        raise QualificationError("bounded per-test result list is missing or oversized")
    for item in results:
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("nodeid"), str)
            or item.get("status") not in _CASE_STATES
            or isinstance(item.get("duration_ms"), bool)
            or not isinstance(item.get("duration_ms"), int)
            or item["duration_ms"] < 0
        ):
            raise QualificationError("a persisted per-test outcome is malformed")

    if total <= 250 and not truncated and len(results) != total:
        raise QualificationError("the persisted per-test list is incomplete")
    if total > 250 and (not truncated or len(results) != 250):
        raise QualificationError("the bounded per-test truncation marker is inconsistent")

    if qa == "pass":
        if exit_code != 0 or timed_out:
            raise QualificationError("QA pass requires pytest exit 0 and no timeout")
        if total <= 0 or passed <= 0 or failed != 0:
            raise QualificationError("QA pass requires collected, passing tests and zero failures")
        if total != passed + failed + skipped or duration_ms < 0:
            raise QualificationError("QA pass counts or duration are inconsistent")
        if total <= 250:
            observed = {
                "passed": sum(item["status"] == "passed" for item in results),
                "failed": sum(item["status"] in {"failed", "error"} for item in results),
                "skipped": sum(item["status"] == "skipped" for item in results),
            }
            if observed != {"passed": passed, "failed": failed, "skipped": skipped}:
                raise QualificationError("per-test outcomes do not match aggregate QA counts")
    elif qa == "fail":
        if exit_code != 1 or timed_out or total <= 0 or failed <= 0:
            raise QualificationError("QA fail requires pytest exit 1 and at least one failing test")
        if not any(item["status"] in {"failed", "error"} for item in results):
            raise QualificationError("QA fail has no corresponding failing per-test outcome")
        if total != passed + failed + skipped:
            raise QualificationError("QA fail aggregate counts are inconsistent")
        if total <= 250:
            observed = {
                "passed": sum(item["status"] == "passed" for item in results),
                "failed": sum(item["status"] in {"failed", "error"} for item in results),
                "skipped": sum(item["status"] == "skipped" for item in results),
            }
            if observed != {"passed": passed, "failed": failed, "skipped": skipped}:
                raise QualificationError("per-test failure outcomes do not match aggregate QA counts")

    return {
        "run_id": run_id,
        "attempt_id": str(detail.get("attempt_id", "")),
        "status": detail.get("status"),
        "execution": summary["execution"],
        "qa": qa,
        "trust": summary["trust"],
        "host_stop_confirmed": summary["host_stop_confirmed"],
        "pytest": {
            "exit_code": exit_code,
            "timed_out": timed_out,
            "total": total,
            "passed": passed,
            "failed": failed,
            "skipped": skipped,
            "duration_ms": duration_ms,
            "test_results": len(results),
            "test_results_truncated": truncated,
        },
        "evidence": evidence,
    }


def _origin(value: str) -> str:
    try:
        parsed = httpx.URL(value)
    except httpx.InvalidURL:
        raise QualificationError("control-plane origin is not a valid URL") from None
    if (
        parsed.scheme != "https"
        or not parsed.host
        or parsed.userinfo
        or parsed.raw_path != b"/"
        or parsed.query
        or parsed.fragment
    ):
        raise QualificationError("control-plane origin must be an HTTPS origin without path or credentials")
    return str(parsed).rstrip("/")


def _read_cli_detail(
    *,
    origin: str,
    org: str,
    project: str,
    run_id: str,
    ca_file: str | None,
    token: str,
    cwd: Path,
) -> dict[str, Any]:
    args = [
        sys.executable,
        "-c",
        "from workflo_cli.main import cli; cli()",
        "shared",
        "--origin",
        origin,
        "--org",
        org,
        "--project",
        project,
    ]
    if ca_file:
        args.extend(["--ca", ca_file])
    args.extend(["status", run_id])
    env = dict(os.environ)
    env["WORKFLO_SHARED_TOKEN"] = token
    result = subprocess.run(
        args,
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=45,
        check=False,
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout)[-2000:]
        raise QualificationError(
            "Python CLI status command failed; install the repository's CLI package "
            f"and retry. CLI output: {detail}"
        )
    try:
        value = json.loads(result.stdout)
    except json.JSONDecodeError:
        raise QualificationError("Python CLI did not return valid JSON run detail") from None
    if not isinstance(value, dict):
        raise QualificationError("Python CLI returned an unexpected run detail shape")
    return value


def qualify(args: argparse.Namespace) -> dict[str, Any]:
    if not args.authorize_execution:
        raise QualificationError(
            "refusing to submit code: pass --authorize-execution after reviewing the target project and commit"
        )

    try:
        org = str(UUID(args.org))
        project = str(UUID(args.project))
    except ValueError:
        raise QualificationError("--org and --project must be valid UUIDs") from None
    if not _COMMIT.fullmatch(args.commit) or args.commit == "0" * 40:
        raise QualificationError("--commit must be a nonzero, full lowercase 40-character SHA")
    origin = _origin(args.origin)
    token = os.environ.get(args.token_env, "").strip()
    if not token or not token.isascii() or not token.isprintable() or any(ch.isspace() for ch in token):
        raise QualificationError(
            f"set {args.token_env} to a valid user access token; tokens are never accepted as CLI arguments"
        )
    if args.timeout_seconds < 30 or args.timeout_seconds > 3600:
        raise QualificationError("--timeout-seconds must be between 30 and 3600")
    try:
        tls = ssl.create_default_context(cafile=args.ca)
    except (OSError, ssl.SSLError):
        raise QualificationError("could not load the configured CA certificate") from None

    key = args.idempotency_key or str(uuid4())
    try:
        key = str(UUID(key))
    except ValueError:
        raise QualificationError("--idempotency-key must be a UUID") from None

    headers = {"Authorization": "Bearer " + token}
    params = {"org": org}
    cwd = Path(__file__).resolve().parents[1]
    with httpx.Client(
        base_url=origin,
        headers=headers,
        verify=tls,
        follow_redirects=False,
        trust_env=False,
        timeout=httpx.Timeout(20.0, connect=10.0),
    ) as client:
        try:
            response = client.get(f"/v2/projects/{project}/policy", params=params)
            response.raise_for_status()
            pin = response.json()
            policy = Policy.model_validate(pin["policy"])
            policy_digest = str(pin["digest"])
        except (httpx.HTTPError, ValueError, KeyError, TypeError, ValidationError):
            raise QualificationError(
                "could not read and validate the project's current pinned runner policy"
            ) from None

        if digest_of(policy.model_dump(mode="json")) != policy_digest:
            raise QualificationError("project policy digest does not match its canonical policy body")
        if policy.profile != "python-pytest@1.0.0":
            raise QualificationError("this MVP qualification command supports python-pytest@1.0.0 only")
        if not _SHA256.fullmatch(policy.image):
            raise QualificationError("project policy must pin an immutable worker image digest")

        admission = Admission(
            schema_version="2",
            project_id=project,
            repository=policy.repository,
            commit=args.commit,
            policy_digest=policy_digest,
            profile=policy.profile,
            pool=policy.pool,
        )
        print(f"Submission idempotency key: {key}", flush=True)
        try:
            submitted = client.post(
                "/v2/runs",
                params=params,
                headers={"Idempotency-Key": key},
                json=admission.model_dump(mode="json"),
            )
            submitted.raise_for_status()
            admitted = Admitted.model_validate(submitted.json())
        except (httpx.HTTPError, ValueError, ValidationError):
            raise QualificationError(
                f"submission was not confirmed; retry with --idempotency-key {key}"
            ) from None

        run_id = str(admitted.run_id)
        print(f"Admitted run: {run_id}; waiting for the enrolled runner.", flush=True)
        deadline = time.monotonic() + args.timeout_seconds
        detail: dict[str, Any] | None = None
        last_state = None
        while time.monotonic() < deadline:
            try:
                current = client.get(
                    f"/v2/runs/{run_id}",
                    params={"org": org, "project": project},
                )
                current.raise_for_status()
                detail = current.json()
            except (httpx.HTTPError, ValueError):
                raise QualificationError("could not read the admitted run from the control plane") from None

            state = (detail.get("status"), detail.get("state"))
            if state != last_state:
                print(
                    f"Run state: status={state[0]} dispatch={state[1]}",
                    flush=True,
                )
                last_state = state
            summary = detail.get("summary_json")
            if isinstance(summary, dict) and summary.get("host_stop_confirmed") is True:
                break
            if detail.get("status") in {
                "execution_failed",
                "infrastructure_failed",
                "cancelled",
                "withdrawn",
            }:
                break
            time.sleep(args.poll_seconds)

    if detail is None:
        raise QualificationError("the control plane did not return a run detail")
    result = validate_completed_run(
        detail,
        run_id=run_id,
        commit=args.commit,
        policy_digest=policy_digest,
        expected_qa=args.expect_qa,
    )

    cli_detail = _read_cli_detail(
        origin=origin,
        org=org,
        project=project,
        run_id=run_id,
        ca_file=args.ca,
        token=token,
        cwd=cwd,
    )
    if cli_detail != detail:
        raise QualificationError(
            "Python CLI detail differs from the canonical control-plane run detail"
        )
    result["api_cli_parity"] = True
    result["strict_production_qualified"] = False
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True, help="HTTPS control-plane origin")
    parser.add_argument("--org", required=True, help="Organization UUID")
    parser.add_argument("--project", required=True, help="Project UUID")
    parser.add_argument("--commit", required=True, help="Full immutable source commit SHA")
    parser.add_argument("--ca", help="Optional private CA certificate")
    parser.add_argument(
        "--token-env",
        dest="token_env",
        default="WORKFLO_SHARED_TOKEN",
        help="Environment variable containing the user access token (default: WORKFLO_SHARED_TOKEN)",
    )
    parser.add_argument(
        "--idempotency-key",
        help="UUID to reuse when recovering an ambiguous submission",
    )
    parser.add_argument(
        "--expect-qa",
        choices=("pass", "fail", "inconclusive"),
        default="pass",
    )
    parser.add_argument("--timeout-seconds", type=int, default=960)
    parser.add_argument("--poll-seconds", type=float, default=2.0)
    parser.add_argument(
        "--authorize-execution",
        action="store_true",
        help="Explicitly authorize executing the selected commit in the development Docker runner",
    )
    args = parser.parse_args()
    if args.poll_seconds < 0.25 or args.poll_seconds > 30:
        parser.error("--poll-seconds must be between 0.25 and 30")

    try:
        result = qualify(args)
    except (QualificationError, OSError, subprocess.SubprocessError) as exc:
        print(f"Shared runner qualification BLOCKED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
