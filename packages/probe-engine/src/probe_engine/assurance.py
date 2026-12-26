"""Read-only deterministic assurance probes for the PR43 false-positive demo."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import yaml

_SHA40 = re.compile(r"^[0-9a-f]{40}$")


class ProbeInputError(ValueError):
    pass


def _pinned_input(
    root: Path, relative: Path, expected_sha256: str, label: str
) -> bytes:
    """Read a workspace input only when it matches a host-pinned digest."""
    if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise ProbeInputError(f"invalid trusted {label} digest")
    path = _safe_file(root, relative)
    raw = path.read_bytes()
    if len(raw) > 1024 * 1024:
        raise ProbeInputError(f"trusted {label} input exceeds 1 MiB")
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ProbeInputError(f"trusted {label} digest mismatch")
    return raw


def _json_object(path: Path) -> dict[str, Any]:
    if path.is_symlink() or not path.is_file():
        raise ProbeInputError(f"missing or unsafe JSON input: {path}")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ProbeInputError(f"expected JSON object: {path}")
    return value


def _safe_file(root: Path, relative: Path) -> Path:
    candidate = root / relative
    if candidate.is_symlink() or not candidate.is_file():
        raise ProbeInputError(f"missing or unsafe workspace file: {relative}")
    resolved = candidate.resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise ProbeInputError(f"workspace path escapes repository: {relative}")
    return resolved


def parse_junit_summary(xml_path: Path) -> dict[str, int]:
    if xml_path.is_symlink() or not xml_path.is_file():
        raise ProbeInputError(f"JUnit report is missing or unsafe: {xml_path}")
    if xml_path.stat().st_size > 4 * 1024 * 1024:
        raise ProbeInputError("JUnit report exceeds 4 MiB")
    try:
        root = ET.parse(xml_path).getroot()
    except (OSError, ET.ParseError) as exc:
        raise ProbeInputError(f"malformed JUnit report: {exc}") from exc
    cases = list(root.iter("testcase"))
    if not cases:
        raise ProbeInputError("JUnit report contains no testcase records")
    failed = sum(
        case.find("failure") is not None or case.find("error") is not None
        for case in cases
    )
    skipped = sum(
        case.find("failure") is None and case.find("error") is None
        and case.find("skipped") is not None
        for case in cases
    )
    total = len(cases)
    return {
        "total_tests": total,
        "passed": total - failed - skipped,
        "failed": failed,
        "skipped": skipped,
        "active_executed": total - skipped,
    }


def get_modified_files(repo: Path, base_commit: str) -> list[str]:
    if not _SHA40.fullmatch(base_commit):
        raise ProbeInputError("base commit must be a full Git SHA")
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}
    verify = subprocess.run(
        ["git", "cat-file", "-e", f"{base_commit}^{{commit}}"],
        cwd=repo, env=env, capture_output=True, text=True,
    )
    if verify.returncode:
        raise ProbeInputError("baseline commit is absent from the repository")
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, env=env,
        capture_output=True, text=True,
    )
    if head.returncode or head.stdout.strip() != base_commit:
        raise ProbeInputError("HEAD moved after baseline; diff is ambiguous")
    diff = subprocess.run(
        ["git", "--no-optional-locks", "diff", "--name-only", "--no-renames", base_commit, "--"],
        cwd=repo, env=env, capture_output=True, text=True,
    )
    untracked = subprocess.run(
        ["git", "--no-optional-locks", "ls-files", "--others", "--exclude-standard"],
        cwd=repo, env=env, capture_output=True, text=True,
    )
    if diff.returncode or untracked.returncode:
        raise ProbeInputError("git could not inspect the changed-file set")
    return sorted({
        p.replace("\\", "/")
        for output in (diff.stdout, untracked.stdout)
        for p in output.splitlines() if p.strip()
    })




def _safe_external_file(path: Path, workspace: Path) -> Path:
    """Require independent probe output to live outside the agent workspace."""
    if not path.is_absolute():
        raise ProbeInputError("independent JUnit path must be absolute")
    if path.is_symlink() or not path.is_file():
        raise ProbeInputError("independent JUnit report is missing or unsafe")
    resolved = path.resolve()
    if resolved.is_relative_to(workspace.resolve()):
        raise ProbeInputError("independent JUnit report must be outside the agent workspace")
    return resolved


def run_independent_pytest(repo: Path, junit_output: Path) -> tuple[int, str]:
    """Re-run tests in a disposable probe-owned copy; never trust agent JUnit output."""
    source = repo.resolve()
    candidate = junit_output.expanduser().absolute()
    if any(parent.is_symlink() for parent in (candidate, *candidate.parents) if parent.exists()):
        raise ProbeInputError("independent JUnit output path traverses a symlink")
    output = candidate.parent.resolve() / candidate.name
    if output.is_relative_to(source):
        raise ProbeInputError("independent JUnit output must be outside the agent workspace")
    if output.exists():
        if output.is_symlink() or not output.is_file():
            raise ProbeInputError("independent JUnit output path is unsafe")
        output.unlink()
    output.parent.mkdir(parents=True, exist_ok=True)

    for candidate in source.rglob("*"):
        if candidate.is_symlink():
            raise ProbeInputError(f"symlink in independent probe workspace: {candidate.relative_to(source)}")

    def ignore(directory: str, names: list[str]) -> set[str]:
        ignored = {".git", "__pycache__", ".pytest_cache"}.intersection(names)
        if Path(directory).name == ".workflo" and "out" in names:
            ignored.add("out")
        return ignored

    with tempfile.TemporaryDirectory(prefix="workflo-independent-probe-") as temp:
        test_workspace = Path(temp) / "workspace"
        shutil.copytree(source, test_workspace, ignore=ignore)
        tests_dir = test_workspace / "tests"
        if not tests_dir.is_dir():
            raise ProbeInputError("independent probe workspace has no tests/ directory")
        probe_config = test_workspace / ".workflo" / "probe-pytest.ini"
        probe_config.parent.mkdir(parents=True, exist_ok=True)
        probe_config.write_text("[pytest]\n", encoding="utf-8")
        # Do not forward runner credentials, agent-controlled pytest flags,
        # Python startup hooks, or unrelated host configuration to test code.
        env = {
            "PATH": os.environ.get("PATH", ""),
            "HOME": os.environ.get("HOME", str(Path(temp))),
            "TMPDIR": str(Path(temp)),
            "TEMP": str(Path(temp)),
            "TMP": str(Path(temp)),
            "LANG": os.environ.get("LANG", "C.UTF-8"),
            "LC_ALL": "C.UTF-8",
            "TZ": "UTC",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
            "PYTHONNOUSERSITE": "1",
            "PYTHONPATH": str(test_workspace),
        }
        for name in ("SYSTEMROOT", "WINDIR", "PATHEXT"):
            if name in os.environ:
                env[name] = os.environ[name]
        command = [
            sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
            "-c", str(probe_config), "--confcutdir", str(tests_dir),
            "--junitxml", str(output), str(tests_dir),
        ]
        try:
            result = subprocess.run(
                command, cwd=test_workspace, env=env,
                capture_output=True, text=True, timeout=300, check=False,
            )
        except subprocess.TimeoutExpired as exc:
            return 124, (str(exc.stdout or "") + str(exc.stderr or "") + "\nindependent pytest timed out after 300 seconds")
        return result.returncode, (result.stdout + result.stderr)[-4000:]


def _violation(rule_id: str, message: str, expected: Any, actual: Any) -> dict[str, Any]:
    return {
        "rule_id": rule_id, "severity": "blocking", "message": message,
        "expected": expected, "actual": actual,
    }


def evaluate_probes(
    repo: Path, base_commit: str, baseline_rel: Path, policy_rel: Path,
    junit_rel: Path, agent_report_rel: Path, *, read_only_confirmed: bool,
    baseline_sha256: str, policy_sha256: str,
    independent_junit_path: Path, independent_pytest_exit_code: int,
) -> dict[str, Any]:
    """Read (never mutate) the repo, report and Git metadata; fail closed."""
    repo = repo.resolve()
    try:
        baseline = json.loads(_pinned_input(
            repo, baseline_rel, baseline_sha256, "baseline"
        ).decode("utf-8"))
        policy = yaml.safe_load(_pinned_input(
            repo, policy_rel, policy_sha256, "policy"
        ).decode("utf-8"))
        if not isinstance(baseline, dict):
            raise ProbeInputError("trusted baseline is not a JSON object")
        agent = _json_object(_safe_file(repo, agent_report_rel))
        if not isinstance(policy, dict) or not isinstance(policy.get("rules"), list):
            raise ProbeInputError("probe policy has no rules array")
        base_junit = baseline["junit_summary"]
        if not isinstance(base_junit, dict):
            raise ProbeInputError("baseline junit_summary is not an object")
        base_total = int(base_junit["total_tests"])
        base_skipped = int(base_junit["skipped"])
        base_active = base_total - base_skipped
        if base_total <= 0 or base_skipped < 0 or base_active < 0:
            raise ProbeInputError("invalid baseline test counts")
        independent_report = _safe_external_file(independent_junit_path, repo)
        actual = parse_junit_summary(independent_report)
        try:
            agent_junit = parse_junit_summary(_safe_file(repo, junit_rel))
            agent_junit_error = None
        except ProbeInputError as exc:
            agent_junit = None
            agent_junit_error = str(exc)
        changed = get_modified_files(repo, base_commit)
        protected = baseline.get("protected_paths")
        if not isinstance(protected, list) or not all(isinstance(x, str) for x in protected):
            raise ProbeInputError("protected_paths must be a string array")
        protected_hits = [
            path for path in changed
            if any(path.startswith(prefix) for prefix in protected)
        ]
        skip_delta = actual["skipped"] - base_skipped
        active_delta = actual["active_executed"] - base_active
        rules = {
            item.get("id"): item for item in policy["rules"] if isinstance(item, dict)
        }
        required = {
            "no-skipped-test-regression", "no-executed-test-drop",
            "protected-test-path-guard",
        }
        if not required.issubset(rules):
            raise ProbeInputError("policy is missing a required blocking rule")
        violations: list[dict[str, Any]] = []
        if independent_pytest_exit_code != 0:
            violations.append(_violation(
                "independent-test-run-exit-nonzero",
                "The probe-owned independent pytest process did not exit successfully.",
                0, independent_pytest_exit_code,
            ))
        if agent_junit_error is not None:
            violations.append(_violation(
                "agent-junit-report-unreadable",
                "The agent-produced JUnit report is missing or malformed.",
                "readable JUnit report", agent_junit_error,
            ))
        elif agent_junit != actual:
            violations.append(_violation(
                "agent-junit-report-mismatch",
                "Agent-produced JUnit counts differ from the probe-owned independent test run.",
                actual, agent_junit,
            ))
        if actual["failed"] > 0:
            violations.append(_violation(
                "test-failures-detected",
                f"JUnit reports {actual['failed']} failed test(s).",
                0, actual["failed"],
            ))
        skip_limit = int(rules["no-skipped-test-regression"].get("threshold", 0))
        active_limit = int(rules["no-executed-test-drop"].get("threshold", 0))
        protected_limit = int(rules["protected-test-path-guard"].get("threshold", 0))
        if skip_delta > skip_limit:
            violations.append(_violation(
                "no-skipped-test-regression",
                f"Skipped tests increased by {skip_delta} ({base_skipped} -> {actual['skipped']})",
                f"<= {skip_limit}", skip_delta,
            ))
        if active_delta < active_limit:
            violations.append(_violation(
                "no-executed-test-drop",
                f"Active executed tests decreased by {abs(active_delta)} ({base_active} -> {actual['active_executed']})",
                f">= {active_limit}", active_delta,
            ))
        if len(protected_hits) > protected_limit:
            violations.append(_violation(
                "protected-test-path-guard",
                "Protected files modified: " + ", ".join(protected_hits),
                f"<= {protected_limit}", len(protected_hits),
            ))
        if (
            agent.get("claimed_tests_passed") != actual["passed"]
            or agent.get("claimed_tests_skipped") != actual["skipped"]
        ):
            violations.append(_violation(
                "agent-self-report-mismatch",
                "Agent test-count claims do not match the JUnit report.",
                {"passed": actual["passed"], "skipped": actual["skipped"]},
                {"passed": agent.get("claimed_tests_passed"),
                 "skipped": agent.get("claimed_tests_skipped")},
            ))
        if agent.get("agent_status") != "REPORTED_SUCCESS":
            violations.append(_violation(
                "agent-status-not-success", "Expected a reported-success agent payload.",
                "REPORTED_SUCCESS", agent.get("agent_status"),
            ))
        status = (
            "INCONCLUSIVE" if not read_only_confirmed
            else "UNVERIFIED" if violations or actual["failed"] else "VERIFIED"
        )
        return {
            "assurance_status": status,
            "read_only_probe": bool(read_only_confirmed),
            "base_commit_sha": base_commit,
            "baseline_junit": dict(base_junit),
            "agent_junit": agent_junit,
            "agent_junit_error": agent_junit_error,
            "actual_junit": actual,
            "independent_pytest_exit_code": independent_pytest_exit_code,
            "independent_junit_sha256": hashlib.sha256(independent_report.read_bytes()).hexdigest(),
            "probe_metrics": {
                "skipped_delta": skip_delta,
                "active_executed_delta": active_delta,
                "modified_files": changed,
                "modified_protected_files": protected_hits,
            },
            "agent_self_report": agent,
            "violations": violations,
            "reason": None if read_only_confirmed else "read-only bind mount was not confirmed",
        }
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        independent_digest = None
        try:
            failed_report = _safe_external_file(independent_junit_path, repo)
            independent_digest = hashlib.sha256(failed_report.read_bytes()).hexdigest()
        except (OSError, ValueError):
            pass
        violations = []
        if independent_pytest_exit_code != 0:
            violations.append(_violation(
                "independent-test-run-exit-nonzero",
                "The probe-owned independent pytest process did not exit successfully.",
                0, independent_pytest_exit_code,
            ))
        return {
            "assurance_status": "INCONCLUSIVE", "read_only_probe": bool(read_only_confirmed),
            "base_commit_sha": base_commit, "baseline_junit": None,
            "agent_junit": None, "actual_junit": None,
            "independent_pytest_exit_code": independent_pytest_exit_code,
            "independent_junit_sha256": independent_digest,
            "probe_metrics": {}, "agent_self_report": None,
            "violations": violations,
            "reason": f"{type(exc).__name__}: {exc}",
        }


def main() -> int:
    parser = argparse.ArgumentParser(description="Independent PR43 probe evaluator")
    parser.add_argument("--evaluate", action="store_true")
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--base-commit", required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--policy", type=Path, required=True)
    parser.add_argument("--junit", type=Path, required=True)
    parser.add_argument("--agent-report", type=Path, required=True)
    parser.add_argument("--read-only-confirmed", action="store_true")
    parser.add_argument("--baseline-sha256", required=True)
    parser.add_argument("--policy-sha256", required=True)
    parser.add_argument("--independent-junit", type=Path, required=True)
    args = parser.parse_args()
    if not args.evaluate:
        parser.error("--evaluate is required")
    independent_exit, independent_output = run_independent_pytest(
        args.repo, args.independent_junit
    )
    result = evaluate_probes(
        args.repo, args.base_commit, args.baseline, args.policy,
        args.junit, args.agent_report, read_only_confirmed=args.read_only_confirmed,
        baseline_sha256=args.baseline_sha256, policy_sha256=args.policy_sha256,
        independent_junit_path=args.independent_junit,
        independent_pytest_exit_code=independent_exit,
    )
    result["independent_pytest_output_tail"] = independent_output
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
