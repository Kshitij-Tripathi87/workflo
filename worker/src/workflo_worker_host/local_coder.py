"""Offline Qwen proposal gateway for operator-approved Python method edits."""

import ctypes
import errno
import hashlib
import json
import os
import re
import resource
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

MODEL = "1d9614638d18024d0fbb36575a15f1302a3adf044df10345688ec4f6e1c4ff32"


def propose(runtime, weights, scope, grant, lines):
    if (
        os.geteuid() == 0
        or not scope
        or grant["scope"] != scope
        or grant["mode"] != "shadow"
        or grant["model"] != MODEL
        or not 2 <= len(lines) <= 4
        or sorted(lines) != sorted(grant["files"])
        or not 0 < grant["expires"] - time.time() <= 240
    ):
        raise PermissionError("local coding grant denied")
    requests = []
    for path, line in sorted(lines.items()):
        if (
            not re.fullmatch(r"(?:[a-zA-Z_][a-zA-Z_0-9]*/)*[a-zA-Z_]\w*\.py", path)
            or len(line) > 400
            or not line.isprintable()
            or line.count(".matches(") != 1
            or hashlib.sha256(line.encode()).hexdigest() != grant["files"][path]
        ):
            raise ValueError("unauthorized context")
        requests.append([path, line])
    instruction = grant["instruction"]
    if not instruction.isprintable() or not 1 <= len(instruction) <= 300:
        raise ValueError("invalid task")
    with tempfile.TemporaryDirectory() as directory:
        result = subprocess.run(
            [
                str(Path(runtime).absolute()),
                "-IB",
                str(Path(__file__).resolve()),
                str(Path(weights).absolute()),
            ],
            cwd=directory,
            env={"OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "2"},
            input=json.dumps([instruction, requests]).encode(),
            capture_output=True,
            timeout=min(120, max(0, grant["expires"] - time.time())),
            check=True,
        )
    outputs = json.loads(result.stdout)
    if grant["expires"] <= time.time() or len(outputs) != len(requests):
        raise PermissionError("expired or incomplete")
    edits = {}
    for (path, line), item in zip(requests, outputs, strict=True):
        name = item["method"]
        if not re.fullmatch("[a-z][a-z0-9_]{0,39}", name) or name == "matches":
            raise ValueError("model did not supply a single replacement identifier")
        edits[path] = {**item, "line": line.replace(".matches(", f".{name}(")}
    return edits


def restrict(*, larger=False, memory=4, cpu_seconds=None):
    if sys.platform != "linux" or os.geteuid() == 0:
        raise PermissionError("non-root Linux required")
    for key, limit in [
        (resource.RLIMIT_CORE, 0),
        (resource.RLIMIT_CPU, cpu_seconds or (480 if larger else 100)),
        (resource.RLIMIT_AS, memory * 1024**3),
    ]:
        resource.setrlimit(key, (limit, limit))
    lib = ctypes.CDLL("libseccomp.so.2")
    lib.seccomp_init.restype = ctypes.c_void_p
    ctx = ctypes.c_void_p(lib.seccomp_init(0x7FFF0000))
    if not ctx:
        raise PermissionError("seccomp")
    for name in (
        "socket",
        "socketpair",
        "connect",
        "execve",
        "execveat",
        "io_uring_setup",
    ):
        nr = lib.seccomp_syscall_resolve_name(name.encode())
        if nr < 0 or lib.seccomp_rule_add(ctx, 0x50000 | errno.EPERM, nr, 0):
            raise PermissionError("seccomp rule")
    if lib.seccomp_load(ctx):
        raise PermissionError("seccomp activation")
    try:
        socket.socket()
    except PermissionError:
        return
    raise PermissionError("socket still allowed")


def infer():
    restrict()
    import llama_cpp

    if llama_cpp.__version__ != "0.3.38":
        raise ValueError("runtime drift")
    with open(sys.argv[1], "rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != MODEL:
            raise ValueError("weight drift")
        llm = llama_cpp.Llama(
            model_path=f"/proc/self/fd/{f.fileno()}",
            verbose=False,
            n_ctx=512,
            n_threads=3,
            n_threads_batch=3,
            n_gpu_layers=0,
            seed=25,
        )
        instruction, requests = json.load(sys.stdin)
        out = []
        for path, line in requests:
            prompt = (
                "<|im_start|>system\nYou are a Python coding assistant. Return only the missing Python str method name, no punctuation.<|im_end|>\n"
                f"<|im_start|>user\n{instruction}\n# {path}\n{line.replace('.matches(', '.____(')}\nWhich string method fills the blank?<|im_end|>\n<|im_start|>assistant\n"
            )
            answer = llm(
                prompt, temperature=0, max_tokens=12, stop=["<|im_end|>", "\n", "("]
            )
            out.append(
                {
                    "method": answer["choices"][0]["text"].strip().strip("`"),
                    "tokens": answer["usage"]["total_tokens"],
                    "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
                }
            )
        print(json.dumps(out))


if __name__ == "__main__":
    infer()
