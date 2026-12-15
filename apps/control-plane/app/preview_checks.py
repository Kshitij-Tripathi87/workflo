"""Read-only manifest checks. Never import, check out or run the selected source."""

import http.client
import json
import os
import subprocess
import time
import tomllib
from pathlib import Path

from workflo_schema.preview import Plan
from workflo_schema.contracts.canonical import (
    canonical_bytes as encode,
    sha256_hex as digest,
)


def git(root, *args):
    # Explicit Git metadata prevents discovery of a parent checkout on removal.
    metadata = root / ".git"
    if root.resolve() != root or metadata.is_symlink() or not metadata.exists():
        raise OSError("Checkout unavailable")
    env = {
        k: v
        for k, v in os.environ.items()
        if k in ("PATH", "SYSTEMROOT", "SystemRoot", "WINDIR")
    }
    env.update(
        GIT_NO_REPLACE_OBJECTS="1",
        GIT_NO_LAZY_FETCH="1",
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_TERMINAL_PROMPT="0",
        GIT_ALLOW_PROTOCOL="",
    )
    return subprocess.run(
        [
            "git",
            "--no-pager",
            "-C",
            str(root),
            "--git-dir=.git",
            "-c",
            "core.fsmonitor=false",
            *args,
        ],
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=4,
        check=True,
    ).stdout


def repository(path):
    root = Path(path).resolve(strict=True)
    if not (root / ".git").exists():
        raise ValueError("Choose a local Git checkout root")
    return digest(str(root).encode()), root


def plan(paths, model, consent):
    if not consent or not model:
        return paths, {"status": "Off", "calls": 0}
    kinds = sorted({p.split(".")[-1] for p in paths})
    record = {
        "status": "Denied",
        "model": model,
        "calls": 1,
        "provider": "local llama.cpp",
        "max_tokens": 32,
        "tools": [],
        "timeout": 4,
    }
    conn = http.client.HTTPConnection("127.0.0.1", 8080, timeout=4)
    try:
        body = {
            "model": model,
            "messages": [
                {
                    "role": "user",
                    "content": 'Suggest the first manifest category. Reply as JSON {"first":"category"}. Options '
                    + str(kinds),
                }
            ],
            "max_tokens": 32,
            "temperature": 0,
            "response_format": {"type": "json_object"},
        }
        conn.request(
            "POST",
            "/v1/chat/completions",
            encode(body),
            {"Content-Type": "application/json"},
        )
        response = conn.getresponse()
        raw = response.read(8193)
        if len(raw) > 8192:
            return paths, record
        answer = json.loads(raw)
        if response.status == 200 and answer["model"] == model:
            proposal = Plan.model_validate_json(
                answer["choices"][0]["message"]["content"]
            )
            if proposal.first in kinds:
                record.update(status="Accepted", first=proposal.first)
                return sorted(
                    paths, key=lambda p: not p.endswith("." + proposal.first)
                ), record
    except (
        OSError,
        http.client.HTTPException,
        ValueError,
        IndexError,
        KeyError,
        TypeError,
        RecursionError,
    ):
        pass
    finally:
        conn.close()
    return paths, record


def reject_constant(_):
    raise ValueError("invalid JSON number")


def check(root, job, model):
    sha = job["commit"]
    policy = job["snapshot"]
    paths, activity = plan(policy["paths"], model, job["consent"])
    artifacts = []
    deadline = time.monotonic() + 30
    for path in paths:
        if time.monotonic() > deadline:
            raise TimeoutError
        entry = git(root, "ls-tree", "-z", sha, "--", path)
        item = {"path": path, "result": "Missing"}
        artifacts.append(item)
        if not entry:
            continue
        info, name = entry.rstrip(b"\0").split(b"\t", 1)
        mode, kind, oid = info.split()
        if (
            name != path.encode()
            or mode not in (b"100644", b"100755")
            or kind != b"blob"
        ):
            item["result"] = "Unsupported entry"
            continue
        size = int(git(root, "cat-file", "-s", oid.decode()))
        item["bytes"] = size
        if size > policy["limit_kib"] * 1024:
            item["result"] = "Size limit exceeded"
            continue
        raw = git(root, "cat-file", "blob", oid.decode())
        item["sha256"] = digest(raw)
        try:
            text = raw.decode("utf-8")
            if path.endswith(".json"):
                json.loads(text, parse_constant=reject_constant)
            else:
                tomllib.loads(text)
            item["result"] = "Passed"
        except (ValueError, RecursionError, OverflowError):
            item["result"] = "Invalid syntax or encoding"
    return artifacts, activity
