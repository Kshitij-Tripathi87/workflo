"""Two-stage static planning over a host-approved in-memory snapshot only."""

import ast
import ctypes
import errno
import hashlib
import json
import os
import resource
import sys
from pathlib import PurePosixPath


def confine():
    if os.geteuid() == 0 or sys.platform != "linux":
        raise PermissionError("non-root Linux required")
    for key, size in [
        (resource.RLIMIT_CORE, 0),
        (resource.RLIMIT_CPU, 2),
        (resource.RLIMIT_AS, 128 * 1024**2),
    ]:
        resource.setrlimit(key, (size, size))
    lib = ctypes.CDLL("libseccomp.so.2")
    lib.seccomp_init.restype = ctypes.c_void_p
    ctx = ctypes.c_void_p(lib.seccomp_init(0x00050000 | errno.EPERM))
    if not ctx:
        raise PermissionError("filter unavailable")
    for name in [
        "read",
        "write",
        "close",
        "fstat",
        "brk",
        "mmap",
        "munmap",
        "mremap",
        "madvise",
        "mprotect",
        "futex",
        "clock_gettime",
        "getrandom",
        "rt_sigaction",
        "rt_sigreturn",
        "rt_sigprocmask",
        "getpid",
        "gettid",
        "exit",
        "exit_group",
    ]:
        nr = lib.seccomp_syscall_resolve_name(name.encode())
        if nr < 0 or lib.seccomp_rule_add(ctx, 0x7FFF0000, nr, 0):
            raise PermissionError(name)
    if lib.seccomp_load(ctx):
        raise PermissionError("filter installation failed")


def investigate(req, planner):
    if set(req) != {"files", "targets", "permissions"} or req["permissions"] != [
        "inspect",
        "plan",
    ]:
        raise PermissionError("inspection and planning only")
    files = req["files"]
    targets = req["targets"]
    if not 1 <= len(targets) <= 4 or not 2 <= len(files) <= 12:
        raise ValueError("snapshot budget")
    trees = {}
    for name, src in files.items():
        path = PurePosixPath(name)
        if (
            str(path) != name
            or path.is_absolute()
            or ".." in path.parts
            or path.suffix != ".py"
            or len(name) > 120
            or len(src) > 32768
            or not src.isascii()
        ):
            raise ValueError("invalid source")
        trees[name] = ast.parse(src)
    changes = []
    edges = []
    budget = 32
    for symbol, cases in sorted(targets.items()):
        result = planner(files, symbol, cases, budget=budget)
        budget -= len(result["trace"])
        owner = result["file"]
        if any(x["file"] == owner for x in changes):
            raise ValueError("overlapping edits")
        changes.append(result)
        module = owner[:-3].replace("/", ".")
        for name, tree in trees.items():
            for node in tree.body:
                if (
                    not isinstance(node, ast.ImportFrom)
                    or node.level
                    or node.module != module
                ):
                    continue
                for alias in node.names:
                    if alias.name != symbol:
                        continue
                    for call in ast.walk(tree):
                        if (
                            isinstance(call, ast.Call)
                            and isinstance(call.func, ast.Name)
                            and call.func.id == (alias.asname or symbol)
                        ):
                            edges.append(
                                {
                                    "caller": name,
                                    "line": call.lineno,
                                    "definition": owner,
                                    "symbol": symbol,
                                }
                            )
                            if len(edges) > 32:
                                raise ValueError("reference budget")
    return {
        "changes": changes,
        "references": edges,
        "files": {k: hashlib.sha256(v.encode()).hexdigest() for k, v in files.items()},
    }


if __name__ == "__main__":
    # Only the trusted launcher supplies the pinned planner module.
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from engineering import plan

    confine()
    raw = sys.stdin.buffer.read(65537)
    if len(raw) > 65536:
        raise ValueError("request over budget")
    print(json.dumps(investigate(json.loads(raw), plan)))
