"""Restart the actual API with customer-published public receipt material."""

import json
import os
import pwd
import shutil
import signal
import subprocess
import time
from pathlib import Path

BASE = Path("/var/lib/workflo-m1-rehearsal")
PRIVATE = BASE / "repair905-private"
EVIDENCE = BASE / "repair905-evidence"


def main():
    os.umask(0o077)
    uid = pwd.getpwnam("m1-control").pw_uid
    candidates = []
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        try:
            argv = proc.joinpath("cmdline").read_bytes().split(b"\0")[:-1]
            if proc.stat().st_uid == uid and b"uvicorn" in argv:
                candidates.append((proc, argv))
        except (FileNotFoundError, PermissionError):
            continue
    if len(candidates) != 1:
        raise ValueError("expected exactly one sandbox API")
    proc, argv = candidates[0]
    env = dict(
        item.split("=", 1)
        for item in proc.joinpath("environ").read_bytes().decode().split("\0")
        if item
    )
    public = PRIVATE / "m1-control/published"
    public.mkdir(mode=0o700, exist_ok=True)
    os.chown(public, uid, uid)
    session = json.loads((PRIVATE / "m1-control/session.json").read_text())
    for source, name in [
        (EVIDENCE / "trust.json", "trust.json"),
        (BASE / "private/public.pem", "public.pem"),
        (
            EVIDENCE / "published" / (session["action_id"] + ".json"),
            session["action_id"] + ".json",
        ),
    ]:
        target = public / name
        shutil.copyfile(source, target)
        os.chown(target, uid, uid)
        target.chmod(0o400)
    env.update(
        DEPLOYMENT_RECEIPT_DIR=str(public),
        DEPLOYMENT_RECEIPT_TRUST_PATH=str(public / "trust.json"),
        DEPLOYMENT_RECEIPT_PUBLIC_KEY_PATH=str(public / "public.pem"),
    )
    # Keep runtime credentials within root-only WSL storage for controlled recovery.
    (PRIVATE / "api-runtime.json").write_text(
        json.dumps({"env": env, "argv": [v.decode() for v in argv]})
    )
    os.kill(int(proc.name), signal.SIGTERM)
    for _ in range(50):
        if not proc.exists():
            break
        time.sleep(0.1)
    with (EVIDENCE / "api-publication.log").open("wb") as log:
        process = subprocess.Popen(
            ["runuser", "-u", "m1-control", "--", *[v.decode() for v in argv]],
            env=env,
            cwd="/srv/workflo-m1-sandbox/repair-source/apps/control-plane",
            stdout=log,
            stderr=log,
        )
        try:
            print(
                "Actual API restarted with independently published receipt.", flush=True
            )
            process.wait(timeout=1200)
        except subprocess.TimeoutExpired:
            process.terminate()
            process.wait(timeout=15)


if __name__ == "__main__":
    main()
