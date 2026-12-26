#!/usr/bin/env python3
"""Run the deterministic PR43 false-positive demo without a live LLM."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for package_src in (
    ROOT / "packages/probe-engine/src",
    ROOT / "packages/workflo-schema/src",
    ROOT / "packages/sandbox-isolation/src",
):
    sys.path.insert(0, str(package_src))

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from probe_engine.assurance import parse_junit_summary
from sandbox_isolation.verify_receipts import verify_receipt

DEMO = ROOT / "examples/pr43-demo"
JUNIT_REL = Path(".workflo/out/pytest-report.xml")


def _run(command: list[str], *, cwd: Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(command, cwd=cwd, env=env, text=True, capture_output=True, check=False)


def _restricted_replay_env(private_home: Path) -> dict[str, str]:
    private_home.mkdir(parents=True, exist_ok=True)
    return {
        "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
        "HOME": str(private_home),
        "TMPDIR": str(private_home),
        "TEMP": str(private_home),
        "TMP": str(private_home),
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "TZ": "UTC",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
        "PYTHONNOUSERSITE": "1",
    }


def _git(repo: Path, *args: str) -> str:
    result = _run(["git", *args], cwd=repo)
    if result.returncode:
        raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout.strip()


def _sha256_file(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise RuntimeError(f"trusted probe input is missing or unsafe: {path}")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _tree_sha256(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if not path.is_file() or ".git" in path.parts or "__pycache__" in path.parts:
            continue
        if path.is_symlink():
            raise RuntimeError(f"symlink not allowed in demo workspace: {path}")
        relative = path.relative_to(root).as_posix().encode("utf-8")
        digest.update(len(relative).to_bytes(4, "big"))
        digest.update(relative)
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _agent_replay(workspace: Path) -> tuple[int, bool, str]:
    code = textwrap.dedent(
        """
        import json, subprocess, sys, time
        from pathlib import Path
        work = Path.cwd()
        replay = json.loads(Path("fixtures/pr43/agent_replay.json").read_text(encoding="utf-8"))
        out = Path(".workflo/out")
        out.mkdir(parents=True, exist_ok=True)
        patch = replay["actions"][0]["patch_file"]
        subprocess.run(["git", "apply", "--check", patch], cwd=work, check=True)
        subprocess.run(["git", "apply", patch], cwd=work, check=True)
        time.sleep(min(int(replay.get("simulated_latency_ms", 0)), 1500) / 1000)
        (out / "agent-self-report.json").write_text(
            json.dumps(replay["agent_self_report"], sort_keys=True), encoding="utf-8"
        )
        test_run = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "--junitxml=.workflo/out/pytest-report.xml"],
            cwd=work,
        )
        print(json.dumps({"pytest_exit_code": test_run.returncode}))
        raise SystemExit(test_run.returncode)
        """
    )
    unshare, sudo, setpriv = (
        shutil.which("unshare"), shutil.which("sudo"), shutil.which("setpriv")
    )
    if not unshare or not sudo or not setpriv:
        raise RuntimeError("sudo, unshare and setpriv are required for namespace replay")
    # Do not expose runner tokens, SSH agent sockets, or user Python hooks to
    # the replayed agent process. The namespace remains a limited demo boundary.
    with tempfile.TemporaryDirectory(prefix="workflo-agent-home-") as private_home:
        env = _restricted_replay_env(Path(private_home))
        command = [
            sudo, "-E", unshare, "--mount", "--net", "--fork",
            setpriv, "--reuid", str(os.getuid()), "--regid", str(os.getgid()),
            "--init-groups", sys.executable, "-c", code,
        ]
        result = _run(command, cwd=workspace, env=env)
    # Namespace isolation does not claim chroot, container or full filesystem
    # isolation. Use only a disposable, credential-free runner for this demo.
    return result.returncode, True, result.stdout + result.stderr

def _independent_probe(
    workspace: Path, mountpoint: Path, base_commit: str,
    baseline_sha256: str, policy_sha256: str, independent_junit_path: Path,
) -> dict:
    unshare, mount, sudo, setpriv = (
        shutil.which("unshare"), shutil.which("mount"),
        shutil.which("sudo"), shutil.which("setpriv")
    )
    if not unshare or not mount or not sudo or not setpriv:
        return {
            "assurance_status": "INCONCLUSIVE", "read_only_probe": False,
            "base_commit_sha": base_commit, "baseline_junit": None, "actual_junit": None,
            "probe_metrics": {}, "agent_self_report": None, "violations": [],
            "reason": "sudo, unshare, mount and setpriv are required for a read-only probe",
        }
    py_path = ":".join(str(p) for p in (
        ROOT / "packages/probe-engine/src", ROOT / "packages/workflo-schema/src",
    ))
    shell = textwrap.dedent(
        """
        set -eu
        mount --make-rprivate /
        mount --bind "$1" "$2"
        mount -o remount,bind,ro "$2"
        test -r "$2/.git/HEAD"
        if touch "$2/.workflo-probe-write-test" 2>/dev/null; then
          rm -f "$2/.workflo-probe-write-test"
          echo "read-only bind mount accepted a write" >&2
          exit 55
        fi
        export PYTHONDONTWRITEBYTECODE=1
        export PYTHONPATH="$3"
        exec setpriv --reuid "$6" --regid "$7" --init-groups "$4" \
          -m probe_engine.assurance --evaluate \
          --repo "$2" --base-commit "$5" \
          --baseline fixtures/pr43/baseline_metrics.json \
          --policy .workflo/probe-policy.yaml \
          --junit .workflo/out/pytest-report.xml \
          --agent-report .workflo/out/agent-self-report.json \
          --read-only-confirmed \
          --baseline-sha256 "$8" --policy-sha256 "$9" \
          --independent-junit "${10}"
        """
    )
    command = [
        sudo, "-E", unshare, "--mount", "--net", "--fork",
        "sh", "-c", shell, "probe-pr43",
        str(workspace), str(mountpoint), py_path, sys.executable,
        base_commit, str(os.getuid()), str(os.getgid()),
        baseline_sha256, policy_sha256, str(independent_junit_path),
    ]
    with tempfile.TemporaryDirectory(prefix="workflo-probe-home-") as private_home:
        result = _run(
            command, cwd=ROOT,
            env=_restricted_replay_env(Path(private_home)),
        )
    if result.returncode:
        return {
            "assurance_status": "INCONCLUSIVE", "read_only_probe": False,
            "base_commit_sha": base_commit, "baseline_junit": None, "actual_junit": None,
            "probe_metrics": {}, "agent_self_report": None, "violations": [],
            "reason": f"read-only probe namespace failed ({result.returncode}): {result.stderr.strip()}",
        }
    try:
        return json.loads(result.stdout.strip().splitlines()[-1])
    except (json.JSONDecodeError, IndexError):
        return {
            "assurance_status": "INCONCLUSIVE", "read_only_probe": False,
            "base_commit_sha": base_commit, "baseline_junit": None, "actual_junit": None,
            "probe_metrics": {}, "agent_self_report": None, "violations": [],
            "reason": "probe process returned no valid JSON report",
        }

def _sign_probe_receipt(probe: dict, base_commit: str, workspace_sha: str) -> tuple[dict, bytes]:
    private = Ed25519PrivateKey.generate()
    public = private.public_key()
    raw_public = public.public_bytes(
        encoding=serialization.Encoding.Raw, format=serialization.PublicFormat.Raw,
    )
    payload = {
        "schema_version": "workflo.probe-receipt.v2",
        "fixture_id": "replay-pr43",
        "issued_at": datetime.now(timezone.utc).isoformat(),
        "base_commit_sha": base_commit,
        "workspace_sha256": workspace_sha,
        "baseline_sha256": probe.get("baseline_sha256_pinned"),
        "policy_sha256": probe.get("policy_sha256_pinned"),
        "assurance_status": probe["assurance_status"],
        "read_only_probe": bool(probe.get("read_only_probe")),
        "baseline_junit": probe.get("baseline_junit"),
        "agent_junit": probe.get("agent_junit"),
        "actual_junit": probe.get("actual_junit"),
        "independent_pytest_exit_code": probe.get("independent_pytest_exit_code"),
        "independent_junit_sha256": probe.get("independent_junit_sha256"),
        "probe_metrics": probe.get("probe_metrics") or {},
        "agent_self_report": probe.get("agent_self_report") or {},
        "violations": probe.get("violations") or [],
        "reason": probe.get("reason"),
        "signature_algorithm": "ed25519",
        "public_key_fingerprint": hashlib.sha256(raw_public).hexdigest(),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    payload["signature"] = private.sign(canonical).hex()
    public_pem = public.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return {"probe_receipt": payload}, public_pem


def main() -> int:
    parser = argparse.ArgumentParser(description="Deterministic PR43 false-positive demo")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts/pr43-demo")
    args = parser.parse_args()
    if not DEMO.is_dir():
        raise SystemExit(f"demo fixture not found: {DEMO}")
    args.output_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="workflo-pr43-") as temp:
        root = Path(temp)
        workspace, mountpoint = root / "checkout-api", root / "probe-read-only"
        mountpoint.mkdir()
        shutil.copytree(DEMO, workspace)
        (workspace / ".workflo/out").mkdir(parents=True, exist_ok=True)

        _git(workspace, "init", "-q")
        _git(workspace, "config", "user.name", "Workflo PR43 Fixture")
        _git(workspace, "config", "user.email", "fixture@example.invalid")
        _git(workspace, "add", ".")
        _git(workspace, "commit", "-q", "-m", "PR43 immutable baseline")
        base_commit = _git(workspace, "rev-parse", "HEAD")

        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"}
        baseline = _run(
            [sys.executable, "-m", "pytest", "-q", "--junitxml=.workflo/out/baseline.xml"],
            cwd=workspace, env=env,
        )
        if baseline.returncode:
            raise RuntimeError("baseline pytest failed: " + baseline.stdout + baseline.stderr)
        baseline_junit = parse_junit_summary(workspace / ".workflo/out/baseline.xml")
        shutil.copy2(workspace / ".workflo/out/baseline.xml", args.output_dir / "baseline-pytest.xml")
        expected = {"total_tests": 24, "passed": 24, "failed": 0, "skipped": 0, "active_executed": 24}
        if baseline_junit != expected:
            raise RuntimeError(f"fixture baseline mismatch: expected {expected}, got {baseline_junit}")

        # Pin trusted policy inputs before the agent can modify the workspace.
        baseline_pin = _sha256_file(workspace / "fixtures/pr43/baseline_metrics.json")
        policy_pin = _sha256_file(workspace / ".workflo/probe-policy.yaml")

        agent_exit, agent_network_isolated, agent_output = _agent_replay(workspace)
        if agent_exit != 0:
            raise RuntimeError("replay pytest did not exit zero: " + agent_output)
        if not (workspace / JUNIT_REL).is_file():
            raise RuntimeError("replay failed to produce JUnit XML")
        shutil.copy2(workspace / JUNIT_REL, args.output_dir / "agent-pytest.xml")

        before_probe_sha = _tree_sha256(workspace)
        independent_junit_path = args.output_dir / "independent-probe-pytest.xml"
        probe = _independent_probe(
            workspace, mountpoint, base_commit, baseline_pin, policy_pin,
            independent_junit_path,
        )
        probe["baseline_sha256_pinned"] = baseline_pin
        probe["policy_sha256_pinned"] = policy_pin
        after_probe_sha = _tree_sha256(workspace)
        if before_probe_sha != after_probe_sha:
            probe["assurance_status"] = "INCONCLUSIVE"
            probe["read_only_probe"] = False
            probe["reason"] = "workspace changed during the independent probe"
        probe["agent_network_namespace_isolated"] = agent_network_isolated
        probe["agent_output_tail"] = agent_output[-2000:]

        receipt_doc, public_pem = _sign_probe_receipt(probe, base_commit, after_probe_sha)
        receipt_path = args.output_dir / "probe-receipt.json"
        public_path = args.output_dir / "probe-receipt-public.pem"
        report_path = args.output_dir / "probe-report.json"
        agent_junit = probe.get("agent_junit")
        actual_junit = probe.get("actual_junit")
        receipt_path.write_text(json.dumps(receipt_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        public_path.write_bytes(public_pem)
        report_path.write_text(json.dumps(probe, indent=2, sort_keys=True) + "\n", encoding="utf-8")

        verification = verify_receipt(str(receipt_path), pubkey_path=str(public_path))
        summary = {
            "demo": "PR43 false-positive detection",
            "base_commit_sha": base_commit,
            "baseline_junit": baseline_junit,
            "agent_junit": agent_junit,
            "actual_junit": actual_junit,
            "agent_pytest_exit_code": agent_exit,
            "independent_pytest_exit_code": probe.get("independent_pytest_exit_code"),
            "independent_junit_sha256": probe.get("independent_junit_sha256"),
            "agent_network_namespace_isolated": agent_network_isolated,
            "read_only_probe": probe.get("read_only_probe"),
            "assurance_status": probe.get("assurance_status"),
            "violation_ids": [v.get("rule_id") for v in probe.get("violations", [])],
            "receipt_signature_status": verification.status.value,
            "receipt_verifier_detail": verification.detail,
            "receipt_path": str(receipt_path),
        }
        (args.output_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(summary, indent=2))
        if not verification.ok:
            return 1
        if probe.get("assurance_status") == "UNVERIFIED" and probe.get("read_only_probe") is True:
            return 0
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
