#!/usr/bin/python3
"""Root-side allowlist for this one image QA run; no generic Docker access."""
import subprocess
import sys
from pathlib import Path

IMAGE = "docker.io/nginxinc/nginx-unprivileged@sha256:209331cfcaec00da781f5b8a38e0d1c0abd00cb2b51e6ad385a30abbbdb04e15"
STATE = Path("/var/lib/workflo-m1-rehearsal/customer-qa-broker")
SUITE_COMMANDS = [
    ["wget", "-qO-", "http://127.0.0.1:8080/"],
    ["wget", "-qO-", "http://127.0.0.1:8080/workflo-m1-missing"],
]
CREATE = ["create", "--pull", "never", "--network", "none", "--cap-drop", "ALL",
          "--security-opt", "no-new-privileges", "--memory", "512m", "--cpus", "1",
          "--pids-limit", "128", "--read-only", "--tmpfs", "/tmp:rw,nosuid,nodev,size=64m",
          "--log-driver", "none"]


def docker(args):
    result = subprocess.run(["/usr/bin/docker", *args], capture_output=True, timeout=120, check=False)
    if result.returncode == 0:
        sys.stdout.buffer.write(result.stdout)
    return result


def main():
    args = sys.argv[1:]
    if args in (
        ["buildx", "imagetools", "inspect", "--raw", IMAGE], ["pull", IMAGE],
        ["image", "inspect", "--format", "{{json .}}", IMAGE],
    ):
        return docker(args).returncode
    STATE.mkdir(mode=0o700, exist_ok=True)
    cid_file = STATE / "container"
    if len(args) == len(CREATE) + 1 and args[:-1] == CREATE:
        if cid_file.exists():
            raise ValueError("an unfinished QA container is already registered")
        config = subprocess.run(["/usr/bin/docker", "image", "inspect", "--format", "{{.Id}}", IMAGE],
                                capture_output=True, check=True, timeout=10).stdout.decode().strip()
        if args[-1] != config:
            raise ValueError("QA config differs from approved image")
        created = docker(args)
        if created.returncode == 0:
            cid_file.write_text(created.stdout.decode().strip())
        return created.returncode
    if not cid_file.exists():
        raise ValueError("no QA container owned by this broker")
    cid = cid_file.read_text()
    if args in (["start", cid], ["container", "inspect", "--format", "{{json .}}", cid]):
        return docker(args).returncode
    if args[:2] == ["exec", cid] and args[2:] in SUITE_COMMANDS:
        result = docker(args)
        return result.returncode
    if args == ["rm", "-f", cid]:
        result = docker(args)
        if result.returncode == 0:
            cid_file.unlink()
        return result.returncode
    raise ValueError("Docker operation outside the approved QA capability")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, subprocess.SubprocessError):
        sys.stderr.write("Customer QA capability denied or unavailable.\n")
        raise SystemExit(1)
