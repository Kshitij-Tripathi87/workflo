"""Local Git object materialization for the sealed development profile."""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from fnmatch import fnmatchcase
from pathlib import Path
from tempfile import TemporaryDirectory

from workflo_schema.contracts.canonical import digest_of, sha256_digest
from workflo_schema.contracts.dispatch import Assignment
from workflo_schema.dev_check import (
    MAX_SOURCE_BYTES,
    MAX_SOURCE_FILES,
    LocalSnapshot,
    SnapshotFile,
    validate_revision,
    validate_source_path,
)

from sandbox_runtime.snapshot import SECRET_PATTERNS

MAX_TREE_BYTES = 1024 * 1024
MAX_DEPTH = 32


class SourceRejected(ValueError):
    """The requested revision cannot be admitted by this profile."""


def _excluded(path: str) -> bool:
    parts = path.split("/")
    suffixes = ["/".join(parts[i:]) for i in range(len(parts))]
    return any(
        candidate.startswith(pattern)
        if pattern.endswith("/")
        else fnmatchcase(candidate, pattern)
        for pattern in SECRET_PATTERNS
        for candidate in suffixes
    )


def materialize_pinned_source(
    repo: Path,
    commit: str,
    dest: Path,
    *,
    cancel_event: threading.Event | None = None,
) -> LocalSnapshot:
    """Read tracked blobs, never a checkout, smudge filter, hook or remote fetch.

    The local object database is a developer-controlled input. Ignore Git
    environment overrides and replacement refs; never copy .git into the guest.
    """
    validate_revision(commit)
    if cancel_event is not None and cancel_event.is_set():
        raise SourceRejected("source acquisition cancelled")
    env = {
        key: value for key, value in os.environ.items() if not key.startswith("GIT_")
    }
    env.update(
        {
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_ALLOW_PROTOCOL": "",
            "GIT_NO_LAZY_FETCH": "1",
        }
    )

    deadline = time.monotonic() + 60

    def git(*args: str, limit: int = 256) -> bytes:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise SourceRejected("source acquisition deadline exceeded")
        with subprocess.Popen(
            ["git", "--no-replace-objects", "-C", str(repo), *args],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
        ) as process:
            timer = threading.Timer(min(remaining, 30), process.kill)
            watcher_stop = threading.Event()

            def stop_on_cancel() -> None:
                if cancel_event is None:
                    return
                while not watcher_stop.wait(0.05):
                    if cancel_event.is_set():
                        try:
                            process.kill()
                        except OSError:
                            pass
                        return

            watcher = threading.Thread(
                target=stop_on_cancel,
                name="workflo-source-cancel",
                daemon=True,
            )
            timer.start()
            watcher.start()
            try:
                assert process.stdout is not None
                data = process.stdout.read(limit + 1)
                if cancel_event is not None and cancel_event.is_set():
                    raise SourceRejected("source acquisition cancelled")
                if len(data) > limit:
                    process.kill()
                    raise SourceRejected("Git output exceeds source size limit")
                if process.wait():
                    if cancel_event is not None and cancel_event.is_set():
                        raise SourceRejected("source acquisition cancelled")
                    raise SourceRejected(
                        f"could not read pinned Git revision ({args[0]}); fetch or verify it locally first"
                    )
                return data
            finally:
                timer.cancel()
                watcher_stop.set()
                watcher.join(timeout=1)
                timer.join()

    # Git normally walks up to a parent worktree if the configured root is missing.
    if git("rev-parse", "--show-prefix").rstrip(b"\n"):
        raise SourceRejected("expected the configured repository root")
    if git("rev-parse", "--verify", f"{commit}^{{commit}}").strip() != commit.encode(
        "ascii"
    ):
        raise SourceRejected("revision does not name the exact commit object")
    listing = git("ls-tree", "-rlz", "--full-tree", commit, limit=MAX_TREE_BYTES)
    files = []
    bytes_total = 0
    for record in listing.split(b"\0")[:-1]:
        if cancel_event is not None and cancel_event.is_set():
            raise SourceRejected("source acquisition cancelled")
        header, path_raw = record.split(b"\t", 1)
        mode, kind, oid, size = header.decode("ascii").split()
        path = validate_source_path(path_raw.decode("utf-8"))
        if path.count("/") > MAX_DEPTH:
            raise SourceRejected("source path exceeds snapshot depth limit")
        if mode not in ("100644", "100755") or kind != "blob":
            raise SourceRejected(
                "development snapshots do not allow symlinks or submodules"
            )
        if _excluded(path):
            continue
        bytes_total += int(size)
        if len(files) >= MAX_SOURCE_FILES or bytes_total > MAX_SOURCE_BYTES:
            raise SourceRejected(
                "pinned snapshot exceeds the development profile's size limits"
            )
        files.append((path, mode, oid, int(size)))

    dest.mkdir(parents=True, exist_ok=False, mode=0o700)
    try:
        manifest = []
        for path, mode, oid, size in sorted(files):
            if cancel_event is not None and cancel_event.is_set():
                raise SourceRejected("source acquisition cancelled")
            data = git("cat-file", "blob", oid, limit=size)
            if data.startswith(
                (
                    b"version https://git-lfs.github.com/spec/",
                    b"version https://hawser.github.com/spec/",
                )
            ):
                raise SourceRejected(
                    "Git LFS pointers require a separate acquisition policy"
                )
            if len(data) != size:
                raise SourceRejected("Git blob size differs from the pinned tree")
            output = dest / path
            output.parent.mkdir(parents=True, exist_ok=True)
            with output.open("xb") as file:
                file.write(data)
            output.chmod(0o755 if mode == "100755" else 0o644)
            manifest.append(
                SnapshotFile(
                    path=path, sha256=sha256_digest(data), size_bytes=size, mode=mode
                )
            )
        return LocalSnapshot(commit=commit, files=tuple(manifest))
    except BaseException:
        shutil.rmtree(dest)
        raise


@contextmanager
def stage_assigned_source(
    assignment: Assignment,
    *,
    repository: str,
    root: Path,
    scratch: Path,
    policy_digest: str,
    cancel_event: threading.Event | None = None,
) -> Iterator[tuple[Path, LocalSnapshot]]:
    """Stage a preflighted development claim from one host-configured local root.

    The controller owns lease renewal, source authorization and signing checks.
    Never turn the repository string from the wire into a path or a remote.
    """
    request = assignment.request
    if cancel_event is not None and cancel_event.is_set():
        raise SourceRejected("source acquisition cancelled")
    if (
        not root.is_absolute()
        or root.is_symlink()
        or request.project_id != assignment.project_id
        or request.repository != repository
        or assignment.policy.repository != repository
        or request.pool != assignment.policy.pool
        or request.profile != assignment.policy.profile
        or request.policy_digest != policy_digest
        or digest_of(assignment.policy.model_dump(mode="json")) != policy_digest
    ):
        raise SourceRejected(
            "assignment differs from the configured repository or policy"
        )
    expiry = datetime.fromisoformat(assignment.expires_at)
    if expiry.tzinfo is None or expiry <= datetime.now(UTC):
        raise SourceRejected("source lease expired")
    with TemporaryDirectory(prefix="wf-source-", dir=scratch) as workspace:
        dest = Path(workspace) / "repo"
        snapshot = materialize_pinned_source(
            root, request.commit, dest, cancel_event=cancel_event
        )
        if cancel_event is not None and cancel_event.is_set():
            raise SourceRejected("source acquisition cancelled")
        if expiry <= datetime.now(UTC):
            raise SourceRejected("source lease expired during acquisition")
        yield dest, snapshot
