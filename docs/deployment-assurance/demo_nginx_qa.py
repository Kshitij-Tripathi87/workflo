#!/usr/bin/env python3
"""Independent demo suite for the approved unprivileged nginx container."""
import hashlib
import json
import re
import subprocess
import sys

container = sys.argv[1]
if not re.fullmatch(r"[a-f0-9]{64}", container):
    raise SystemExit("expected one Docker container ID")
body = subprocess.run(
    ["docker", "exec", container, "wget", "-qO-", "http://127.0.0.1:8080/"],
    check=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10,
).stdout
if b"Welcome to nginx!" not in body or len(body) > 65536:
    raise SystemExit("unexpected application response")
missing = subprocess.run(
    ["docker", "exec", container, "wget", "-qO-", "http://127.0.0.1:8080/workflo-m1-missing"],
    check=False, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10,
)
if missing.returncode == 0:
    raise SystemExit("missing route unexpectedly succeeded")
print(json.dumps({
    "suite": "workflo-m1-nginx-http-v1",
    "checks": ["root page contains the nginx welcome text", "missing route is rejected"],
    "root_body_sha256": hashlib.sha256(body).hexdigest(),
    "result": "pass",
}, sort_keys=True))
