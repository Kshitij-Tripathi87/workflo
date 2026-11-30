"""Resolve a symbolic git ref to an immutable full commit SHA (GLM-04).

Workflo must bind every admitted run to an immutable, full-length commit SHA.
A branch or tag name is a *mutable* pointer: it can move between the moment a
user submits a run and the moment the runner clones the source. Forwarding a
branch name to the runner is a time-of-check/time-of-use hole, so the CLI
resolves the symbolic ref to a full 40- or 64-character hex SHA *before*
admission and fails closed when it cannot.

Guarantees:

* A full 40/64-char hex string is already immutable and is returned unchanged
  (lowercased for canonical comparison).
* A branch, tag, or abbreviated SHA must resolve to a full SHA, or the run is
  rejected.
* Resolution runs only read-only git plumbing (``rev-parse`` / ``ls-remote``).
  It never checks out, fetches into the working tree, or executes repository
  content.
* No credentials are read, logged, or forwarded. Resolution is anonymous for
  remote URLs and local for ``file://`` / filesystem inputs.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from typing import Optional

__all__ = [
    "RefResolutionError",
    "is_full_sha",
    "resolve_ref",
]

# A full SHA-1 is 40 hex chars; a full SHA-256 object id is 64. Anything
# shorter is ambiguous and must not be forwarded as a run binding.
_FULL_SHA_RE = re.compile(r"^[0-9a-f]{40}$|^[0-9a-f]{64}$")

_DEFAULT_TIMEOUT_SECONDS = 30


class RefResolutionError(Exception):
    """Raised when a symbolic ref cannot be resolved to a full commit SHA."""


def is_full_sha(value: str) -> bool:
    """Return True when *value* is a full 40- or 64-char lowercase hex SHA."""
    if not isinstance(value, str):
        return False
    return bool(_FULL_SHA_RE.match(value.strip().lower()))


def _run_git(args: list[str], *, cwd: Optional[Path] = None,
             timeout: int = _DEFAULT_TIMEOUT_SECONDS) -> str:
    if shutil.which("git") is None:
        raise RefResolutionError(
            "git is not installed or not on PATH; cannot resolve a symbolic ref "
            "to an immutable commit SHA. Install git or pass a full 40/64-char "
            "--commit-sha."
        )
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(cwd) if cwd is not None else None,
            capture_output=True,
            text=True,
            timeout=timeout,
            # Never prompt for credentials; anonymous or fail.
            env={"GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "echo"},
        )
    except subprocess.TimeoutExpired as exc:
        raise RefResolutionError(
            f"git {' '.join(args)} timed out after {timeout}s"
        ) from exc
    except OSError as exc:
        raise RefResolutionError(f"failed to run git: {exc}") from exc
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()
        detail = detail[-1] if detail else "unknown error"
        raise RefResolutionError(f"git {' '.join(args)} failed: {detail}")
    return proc.stdout.strip()


def _local_repo_path(repo_url: str) -> Optional[Path]:
    """Return the filesystem path for a ``file://`` or local-path input."""
    if repo_url.lower().startswith("file://"):
        return Path(repo_url[len("file://"):])
    # A bare local path (no scheme) is also treated as local.
    if "://" not in repo_url:
        return Path(repo_url)
    return None


def _resolve_local(ref: str, repo_path: Path, timeout: int) -> str:
    if not repo_path.exists():
        raise RefResolutionError(f"local repository path does not exist: {repo_path}")
    out = _run_git(
        ["-C", str(repo_path), "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"],
        timeout=timeout,
    )
    return out.strip().lower()


def _resolve_remote(ref: str, repo_url: str, timeout: int) -> str:
    # Ask only for the refs we care about. Prefer a peeled tag line (the
    # commit an annotated tag points at) over the tag object id.
    patterns = [
        "refs/heads/" + ref,
        "refs/tags/" + ref,
        "refs/tags/" + ref + "^{}",
        ref,
        "HEAD",
    ]
    out = _run_git(["ls-remote", repo_url, *patterns], timeout=timeout)
    candidates: dict[str, str] = {}
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) != 2:
            continue
        sha, name = parts[0].strip().lower(), parts[1].strip()
        candidates[name] = sha

    preferred = [
        "refs/tags/" + ref + "^{}",
        "refs/heads/" + ref,
        "refs/tags/" + ref,
        ref,
        "HEAD",
    ]
    for name in preferred:
        sha = candidates.get(name)
        if sha and is_full_sha(sha):
            return sha
    raise RefResolutionError(
        f"could not resolve ref {ref!r} on {repo_url} to a full commit SHA"
    )


def resolve_ref(ref: str, *, repo_url: Optional[str] = None,
                timeout: int = _DEFAULT_TIMEOUT_SECONDS) -> str:
    """Resolve *ref* to a full, immutable commit SHA.

    A full SHA is returned unchanged (lowercased). A branch, tag, or
    abbreviated SHA is resolved against *repo_url* (local or remote) and must
    produce a full SHA, otherwise :class:`RefResolutionError` is raised.
    """
    if not isinstance(ref, str) or not ref.strip():
        raise RefResolutionError("ref must be a non-empty string")
    ref = ref.strip()

    # Already immutable -> no resolution, no git, no network.
    if is_full_sha(ref):
        return ref.lower()

    if not repo_url:
        raise RefResolutionError(
            f"cannot resolve symbolic ref {ref!r} without a repository; "
            "pass a full 40/64-char commit SHA instead"
        )

    local = _local_repo_path(repo_url)
    if local is not None:
        return _resolve_local(ref, local, timeout)
    return _resolve_remote(ref, repo_url, timeout)
