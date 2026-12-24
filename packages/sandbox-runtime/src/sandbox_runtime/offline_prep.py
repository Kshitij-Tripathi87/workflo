"""Offline, per-run wheel preparation. Never run a host installer."""
from __future__ import annotations

import hashlib
import importlib.util
import shutil
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

from sandbox_runtime.config import DepConfig, DepResult
from sandbox_runtime.process_cleanup import kill_and_reap

_PIN = re.compile(r"([A-Za-z0-9][A-Za-z0-9_.-]*)==([A-Za-z0-9][A-Za-z0-9._+]*) +--hash=sha256:([a-f0-9]{64})")
_LIMIT = 64 * 1024 * 1024


def _read(path: Path, limit: int) -> bytes:
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError("regular files required")
    with path.open("rb") as f:
        data = f.read(limit + 1)
    if len(data) > limit:
        raise ValueError("input exceeds preparation limit")
    return data


def _stage(config: DepConfig, dest: Path) -> str:
    repo = config.repo_path
    wheels = repo / "workflo-wheels"
    if config.lockfile not in (None, "requirements.txt") or not stat.S_ISDIR(wheels.lstat().st_mode):
        raise ValueError("expected requirements.txt and workflo-wheels/")
    if any((repo / f).exists() for f in ("package.json", "go.mod", "Cargo.toml", "Pipfile")):
        raise ValueError("mixed dependency ecosystems unsupported")
    lock = _read(repo / "requirements.txt", 65536)
    remaining = _LIMIT
    seen = set()
    for line in lock.decode("ascii").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        match = _PIN.fullmatch(line)
        if not match:
            raise ValueError("expected exact version and SHA-256 on each line")
        name, version, digest = match.groups()
        name = re.sub("[-_.]+", "_", name.lower())
        if name in seen or len(seen) >= 128:
            raise ValueError("duplicate or excessive package pins")
        seen.add(name)
        filename = f"{name}-{version}-py3-none-any.whl"
        data = _read(wheels / filename, remaining)
        remaining -= len(data)
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("wheel digest mismatch")
        (dest / filename).write_bytes(data)
    if not seen:
        raise ValueError("empty dependency lock")
    (dest / "requirements.txt").write_bytes(lock)
    return hashlib.sha256(lock).hexdigest()


def _install(inputs: Path, output: Path) -> None:
    # A new network namespace is mandatory. Leave even loopback down.
    # No checkout, home, host /tmp, credentials or package caches mounted.
    pip = importlib.util.find_spec("pip")
    if not pip or not pip.origin:
        raise ValueError("runner requires a provisioned pip")
    # Namespace root cannot traverse a runner-owned 0700 checkout or
    # venv. Stage only the trusted tool and worker, never the caller's home.
    tools = inputs.parent / "tools"
    shutil.copytree(Path(pip.origin).parent, tools / "pip",
                    ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copyfile(Path(__file__).with_name("_wheel_worker.py"), tools / "prepare.py")
    command = [
        "/usr/bin/unshare", "--user", "--map-root-user", "--net",
        "/usr/bin/bwrap", "--unshare-pid", "--unshare-ipc", "--unshare-uts",
        "--die-with-parent", "--cap-drop", "ALL", "--clearenv",
        "--setenv", "HOME", "/tmp", "--setenv", "PATH", "/usr/bin",
        "--ro-bind", "/usr/lib", "/usr/lib", "--symlink", "usr/lib", "lib",
        "--ro-bind-try", "/usr/lib64", "/usr/lib64", "--symlink", "usr/lib64", "lib64",
        "--ro-bind", "/usr/bin/python3", "/usr/bin/python3",
        "--ro-bind", str(tools), "/tools",
        "--ro-bind", str(inputs), "/inputs", "--bind", str(output), "/out",
        "--size", "268435456", "--tmpfs", "/tmp", "--dev", "/dev",
        "--chdir", "/tmp", "--", "/usr/bin/python3", "-ISB", "/tools/prepare.py",
    ]
    proc = subprocess.Popen(command, env={"PATH": "/usr/bin:/bin"}, cwd="/",
                            start_new_session=True, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        if proc.wait(timeout=60) != 0:
            raise ValueError("namespace setup or offline wheel validation/install failed")
    except subprocess.TimeoutExpired:
        kill_and_reap(proc)
        raise ValueError("preparation deadline exceeded") from None


def prepare(config: DepConfig) -> DepResult:
    try:
        if sys.platform != "linux":
            raise ValueError("Linux namespace support required")
        target = config.cache_dir
        if target.exists() or target.is_symlink():
            raise ValueError("fresh output directory required")
        with (tempfile.TemporaryDirectory(dir="/tmp") as tmp,
              tempfile.TemporaryDirectory(dir=target.parent) as staging):
            # Copy verified regular bytes into a host-only sibling directory
            # for atomic publication even across different filesystems.
            prepared = Path(staging) / "site"
            prepared.mkdir()
            inputs, output = Path(tmp) / "inputs", Path(tmp) / "out"
            inputs.mkdir()
            output.mkdir()
            lock = _stage(config, inputs)
            _install(inputs, output)
            manifest = hashlib.sha256()
            files = 0
            remaining = 128 * 1024 * 1024
            for path in sorted(output.rglob("*")):
                if stat.S_ISDIR(path.lstat().st_mode):
                    continue
                data = _read(path, remaining)
                remaining -= len(data)
                relative = path.relative_to(output)
                dest = prepared / relative
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)
                manifest.update(relative.as_posix().encode() + b"\0")
                manifest.update(hashlib.sha256(data).digest())
                files += 1
            if not files:
                raise ValueError("empty prepared dependencies")
            prepared.rename(target)
        return DepResult(mode=config.mode, network_policy="none", resolved=True,
                         lockfile_sha256=lock, cache_manifest_sha256=manifest.hexdigest())
    except (ValueError, OSError) as exc:
        raise RuntimeError(f"isolated dependency preparation failed: {exc}") from exc
