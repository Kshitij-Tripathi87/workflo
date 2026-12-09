"""Freeze source and non-secret M1 evidence without touching the cluster."""
import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs/deployment-assurance/evidence/signer-closure"
PREP = "a6da54d"
TARGET = "ab4cbcc"


def git(*args):
    result = subprocess.run(["git", *args], cwd=ROOT, text=True, capture_output=True, check=False)
    return {"exit": result.returncode, "stdout": result.stdout.strip()}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    files = [ROOT / "docs/deployment-assurance/M1_LOCAL_REHEARSAL.md",
             ROOT / "docs/deployment-assurance/demo_nginx_qa.py"]
    files.extend(p for p in (ROOT / "docs/deployment-assurance").rglob("*")
                 if p.is_file() and p.suffix in {".xml", ".json", ".txt"} and OUT not in p.parents)
    digests = [{"path": p.relative_to(ROOT).as_posix(), "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
               for p in sorted(set(files))]
    record = {
        "preparation": git("rev-parse", PREP),
        "target": git("rev-parse", TARGET),
        "branch": git("branch", "--show-current"),
        "head": git("rev-parse", "HEAD"),
        "merge_base": git("merge-base", PREP, TARGET),
        "preparation_is_target_ancestor": git("merge-base", "--is-ancestor", PREP, TARGET),
        "changed_files": git("diff", "--name-only", TARGET, PREP),
        "status": git("status", "--short"),
        "diff_check": git("diff", "--check"),
        "artifact_sha256": digests,
        "seed_image": "docker.io/nginxinc/nginx-unprivileged@sha256:28d91bdce70ad09025ea901458fdd149259d8e05982ade79d4ef2c0d9470eb48",
        "update_image": "docker.io/nginxinc/nginx-unprivileged@sha256:209331cfcaec00da781f5b8a38e0d1c0abd00cb2b51e6ad385a30abbbdb04e15",
        "cluster": "workflo-m1-local",
        "context": "kind-workflo-m1-local",
        "namespace": "workflo-m1-demo",
        "deployment": "workflo-m1-target",
        "container": "application",
        "signer_status": "BLOCKED_BACKEND_APPROVAL_AND_PROVISIONING",
        "rehearsal_command_status": "Runbook has per-process commands. A fully instantiated command requires approved signer and host configuration.",
    }
    path = OUT / "baseline.json"
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(f"Recorded {len(digests)} artifact hashes in {path.name}")


if __name__ == "__main__":
    main()
