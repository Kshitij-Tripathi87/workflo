"""Run the local model in the existing non-root seccomp profile."""

import json
import os
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from workflo_worker_host.neural_edit import MODEL


@dataclass(frozen=True)
class EditPermission:
    scope: str
    model: str
    deadline_ms: int
    files: tuple[str, ...]
    literal: str


def propose(permission, scope, files, instruction):
    if (
        not permission
        or not scope
        or scope != permission.scope
        or permission.model != MODEL
        or not 1 <= len(files) <= 4
        or sorted(files) != sorted(permission.files)
        or permission.deadline_ms <= time.time() * 1000
        or os.geteuid() == 0
    ):
        raise PermissionError("local model policy")
    data = json.dumps(
        {
            "files": files,
            "targets": sorted(files),
            "permission": "propose",
            "literal": permission.literal,
            "instruction": instruction,
        }
    ).encode()
    if len(data) > 65536:
        raise ValueError("input too large")
    with tempfile.TemporaryDirectory() as directory:
        for name in ("roles.py", "edit_weights.py", "investigate.py", "neural_edit.py"):
            (Path(directory) / name).write_bytes(
                Path(__file__).with_name(name).read_bytes()
            )
        result = subprocess.run(
            [sys.executable, "-ISB", "neural_edit.py"],
            input=data,
            capture_output=True,
            env={},
            cwd=directory,
            check=True,
            timeout=6,
        )
    output = json.loads(result.stdout)
    if (
        output["model"] != permission.model
        or permission.deadline_ms <= time.time() * 1000
        or [change["file"] for change in output["changes"]] != sorted(files)
    ):
        raise PermissionError("invalid inference")
    return output
