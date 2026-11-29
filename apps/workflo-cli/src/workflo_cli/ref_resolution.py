"""Resolve a user-supplied Git ref without importing the rest of the CLI.

``--ref`` is resolved before a run starts so every execution path receives an
immutable, full commit SHA.  This module deliberately depends only on the
standard library: it is also useful in lightweight installation and test
environments where the optional sandbox/schema packages are not installed.
"""

from __future__ import annotations

import os
import re
import subprocess
from typing import Optional

DEFAULT_TIMEOUT_SECONDS = 60

_FULL_SHA_RE = re.compile(r"^[0-9a-fA-F]{40}$")
# Keep this in sync with the sandbox connector.  In particular, never allow a
# leading dash: refs are subprocess arguments and must not become Git options.
_SAFE_REF_RE = re.compile(r"^(?!-)[A-Za-z0-9._][A-Za-z0-9._/-]{0,199}$")
_URL_USERINFO_RE = re.compile(r"(?P<scheme>[A-Za-z][A-Za-z0-9+.-]*://)[^/@\s]+@")


class RefResolutionError(ValueError):
    """A safe, user-facing explanation of a ref resolution failure."""


def _validate_ref(ref: Optional[str]) -> str:
    ref = (ref or "").strip()
    if not ref:
        raise RefResolutionError("Git ref must not be empty.")
    if (
        not _FULL_SHA_RE.fullmatch(ref)
        and (
            not _SAFE_REF_RE.fullmatch(ref)
            or ".." in ref
            or ref.endswith("/")
            or "@{" in ref
        )
    ):
        raise RefResolutionError(f"Unsafe or invalid Git ref: {ref!r}.")
    return ref


def _redact_git_error(stderr: str, repo_url: str) -> str:
    """Keep Git's useful diagnostic without reflecting repository credentials."""
    message = stderr.replace(repo_url, "<repository>")
    message = _URL_USERINFO_RE.sub(r"\g<scheme><credentials>@", message)
    message = "".join(
        char for char in message if ord(char) >= 32 and ord(char) != 127
    )
    # Git diagnostics can be multi-line and can contain terminal control
    # characters.  Collapse them before including the bounded tail in a CLI
    # error; never include the full subprocess command (it contains repo_url).
    message = " ".join(message.split())
    return message[-500:] or "Git did not provide an error diagnostic."


def _select_commit(rows: dict[str, str], ref: str) -> Optional[str]:
    """Select one deterministic commit from exact ``ls-remote`` results.

    A short name that exists as both a branch and tag deterministically
    resolves as the branch.  Annotated tags use their peeled commit
    (``^{}``), not the tag object's SHA, so the result is always checkoutable
    as the requested commit.
    """
    if ref == "HEAD" or ref.startswith("refs/"):
        if ref.startswith("refs/tags/"):
            return rows.get(ref + "^{}") or rows.get(ref)
        return rows.get(ref)

    branch = rows.get(f"refs/heads/{ref}")
    if branch:
        return branch
    tag = rows.get(f"refs/tags/{ref}^{{}}") or rows.get(f"refs/tags/{ref}")
    if tag:
        return tag
    # Preserve support for exact remote names accepted by ``ls-remote`` while
    # avoiding wildcard ref lookups.
    return rows.get(ref)


def resolve_remote_ref(
    repo_url: str,
    ref: str,
    *,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
) -> str:
    """Resolve ``ref`` on ``repo_url`` to a full, lower-case commit SHA.

    Full 40-character SHAs are already immutable and pass through without
    network access; the pinned clone remains responsible for checking that the
    commit exists.  Other refs are looked up with exact ``git ls-remote``
    patterns only.  Git's interactive credential prompts are disabled so CI
    cannot hang waiting for input; configured non-interactive credential
    helpers continue to work.
    """
    ref = _validate_ref(ref)
    if _FULL_SHA_RE.fullmatch(ref):
        return ref.lower()
    if not repo_url or not repo_url.strip():
        raise RefResolutionError("Repository URL must not be empty.")
    repo_url = repo_url.strip()
    if len(repo_url) > 2048 or any(
        char in repo_url for char in ("\x00", "\n", "\r")
    ):
        raise RefResolutionError(
            "Repository URL is too long or contains control characters."
        )
    if timeout <= 0:
        raise RefResolutionError("Git ref resolution timeout must be positive.")

    if ref == "HEAD" or ref.startswith("refs/"):
        patterns = [ref]
        if ref.startswith("refs/tags/"):
            # An exact tag pattern alone returns only the tag object.  Asking
            # for its exact peeled name too avoids a second network round trip.
            patterns.append(ref + "^{}")
    else:
        # Querying all exact candidates in one process avoids repeated auth
        # handshakes.  _select_commit provides branch-before-tag precedence.
        patterns = [
            f"refs/heads/{ref}",
            f"refs/tags/{ref}",
            f"refs/tags/{ref}^{{}}",
            ref,
        ]

    env = os.environ.copy()
    env.update(
        {
            "GIT_TERMINAL_PROMPT": "0",
            # Prevent GUI askpass/credential-manager prompts as well.  Stdin is
            # closed below and the timeout remains the final hang boundary for
            # custom helpers that do not honour these conventional settings.
            "GCM_INTERACTIVE": "Never",
            "SSH_ASKPASS_REQUIRE": "never",
        }
    )
    # OpenSSH does not use GIT_TERMINAL_PROMPT for password/host-key prompts.
    # Use batch mode for the default transport, while respecting a caller's
    # explicitly configured SSH executable/command.
    if "GIT_SSH_COMMAND" not in env and "GIT_SSH" not in env:
        env["GIT_SSH_COMMAND"] = "ssh -oBatchMode=yes"
    try:
        proc = subprocess.run(
            ["git", "ls-remote", "--", repo_url, *patterns],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=env,
            check=False,
        )
    except FileNotFoundError as exc:
        raise RefResolutionError(
            "Git is required to resolve --ref but was not found on PATH."
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise RefResolutionError(
            f"Resolving Git ref {ref!r} timed out after {timeout} seconds. "
            "Check repository access and configured credentials."
        ) from exc
    except OSError as exc:
        raise RefResolutionError(f"Could not run Git to resolve {ref!r}: {exc}") from exc

    if proc.returncode != 0:
        diagnostic = _redact_git_error(proc.stderr or "", repo_url)
        raise RefResolutionError(
            f"Could not resolve Git ref {ref!r}: {diagnostic} "
            "Check that the ref exists and repository credentials are available "
            "non-interactively."
        )

    rows: dict[str, str] = {}
    for line in (proc.stdout or "").splitlines():
        parts = line.split()
        if len(parts) == 2 and _FULL_SHA_RE.fullmatch(parts[0]):
            rows[parts[1]] = parts[0].lower()
    commit = _select_commit(rows, ref)
    if commit is None:
        raise RefResolutionError(
            f"Git ref {ref!r} was not found on the remote repository."
        )
    return commit


# Short, discoverable name for callers that do not need to distinguish this
# function from the sandbox connector's resolver.
resolve_ref = resolve_remote_ref

__all__ = [
    "DEFAULT_TIMEOUT_SECONDS",
    "RefResolutionError",
    "resolve_ref",
    "resolve_remote_ref",
]
