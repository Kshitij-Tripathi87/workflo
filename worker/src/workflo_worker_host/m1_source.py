"""Bounded, exact Git source for the M1 read-only Firecracker drive."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
from tempfile import TemporaryFile
from threading import Timer
from typing import Annotated, Literal

from pydantic import Field

from workflo_schema.contracts.common import DigestString
from workflo_schema.contracts.m1_lease import LeaseWireModel

MAX_SOURCE_BYTES = 32 * 1024 * 1024
MAX_TREE_ENTRIES = 4096
MAX_OUTPUT_BYTES = 1024 * 1024
SOURCE_DEVICE = Path("/dev/vdc")
PYTEST_PROFILE = ("python-pytest", "1.0.0")
_OID = re.compile(r"[0-9a-f]{40}")
_MAX_OBJECT_BYTES = MAX_SOURCE_BYTES + 1024 * 1024


class SourceRejected(RuntimeError):
    """The source cannot safely be presented for execution."""


class PinnedGuestSource(LeaseWireModel):
    format: Literal["git-pack-sha1-v1"] = "git-pack-sha1-v1"
    commit: Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]
    artifact_digest: DigestString
    artifact_bytes: Annotated[int, Field(ge=32, le=_MAX_OBJECT_BYTES)]
    profile: Literal["python-pytest"] = "python-pytest"
    version: Literal["1.0.0"] = "1.0.0"


@dataclass(frozen=True)
class StagedSource:
    path: Path
    spec: PinnedGuestSource


@dataclass(frozen=True)
class _TreeEntry:
    mode: bytes
    oid: str
    path: PurePosixPath
    size: int


def _git(repo: Path, *args: str, content: bytes = b"", limit: int = 1024 * 1024) -> bytes:
    # Only use a local object store. Ignore ambient credentials, replacement
    # refs and user/system Git settings. The mirror itself is operator-owned.
    env = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP") if key in os.environ}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0",
               GIT_ALLOW_PROTOCOL="", LC_ALL="C")
    try:
        with TemporaryFile() as request:
            request.write(content)
            request.seek(0)
            with subprocess.Popen(["git", "--git-dir", str(repo), *args], stdin=request, env=env,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
                assert process.stdout is not None
                timer = Timer(30, process.kill)
                timer.start()
                try:
                    output = process.stdout.read(limit + 1)
                    if len(output) > limit:
                        process.kill()
                        raise SourceRejected("Git object output exceeds its size limit")
                    if process.wait() != 0:
                        raise SourceRejected("Local Git object verification failed")
                finally:
                    timer.cancel()
    except OSError:
        raise SourceRejected("Local Git object verification failed") from None
    return output


def _inventory(repo: Path, commit: str) -> tuple[list[_TreeEntry], set[str]]:
    if not _OID.fullmatch(commit) or _git(repo, "cat-file", "-t", commit) != b"commit\n":
        raise SourceRejected("Pinned object is not a SHA-1 commit")
    root = _git(repo, "rev-parse", "--verify", f"{commit}^{{tree}}").decode("ascii").strip()
    objects = {commit, root}
    files = []
    records = _git(repo, "ls-tree", "-r", "-t", "-l", "-z", "--full-tree", commit,
                   limit=MAX_TREE_ENTRIES * 1152).split(b"\0")
    if len(records) - 1 > MAX_TREE_ENTRIES:
        raise SourceRejected("Pinned tree has too many entries")
    total = 0
    seen = set()
    for record in records[:-1]:
        metadata, name = record.split(b"\t", 1)
        mode, kind, raw_oid, size = metadata.split()
        try:
            name = name.decode("utf-8")
        except UnicodeError:
            raise SourceRejected("Pinned tree path is not UTF-8") from None
        parts = name.split("/")
        if (len(parts) > 32 or len(name.encode()) > 1024 or "\\" in name
            or any(not p or p in {".", ".."} or len(p.encode()) > 255 for p in parts)
            or any(ord(c) < 32 or ord(c) == 127 for c in name)
            or any(p.casefold() == ".git" for p in parts)
            or name.casefold() in seen):
            raise SourceRejected("Unsafe or ambiguous path in pinned tree")
        seen.add(name.casefold())
        leaf = parts[-1].casefold()
        if (leaf == ".env" or leaf.startswith(".env.") and leaf not in {".env.example", ".env.sample"}
            or leaf in {".netrc", ".git-credentials", "id_rsa", "id_ed25519"}
            or leaf.endswith((".pem", ".p12", ".pfx", ".key"))):
            raise SourceRejected("Pinned tree contains a credential file path")
        oid = raw_oid.decode("ascii")
        objects.add(oid)
        if kind == b"tree" and mode == b"040000":
            continue
        if kind != b"blob" or mode not in {b"100644", b"100755"}:
            raise SourceRejected("Pinned tree contains a symlink or a submodule")
        length = int(size)
        total += length
        if total > MAX_SOURCE_BYTES:
            raise SourceRejected("Pinned tree exceeds the expanded size limit")
        files.append(_TreeEntry(mode, oid, PurePosixPath(name), length))
    return files, objects


def _blobs(repo: Path, files: list[_TreeEntry]):
    objects = b"".join(entry.oid.encode("ascii") + b"\n" for entry in files)
    data = _git(repo, "cat-file", "--batch", content=objects, limit=MAX_SOURCE_BYTES + len(files) * 64)
    offset = 0
    for entry in files:
        header = f"{entry.oid} blob {entry.size}\n".encode("ascii")
        start = offset + len(header)
        end = start + entry.size
        if data[offset:start] != header or data[end:end + 1] != b"\n":
            raise SourceRejected("Git blob disagrees with the verified tree")
        blob = data[start:end]
        if blob.startswith((b"version https://git-lfs.github.com/spec/v1\n", b"version https://git-lfs.github.com/spec/v1\r\n")):
            raise SourceRejected("Git LFS requires an approved source materializer")
        yield entry, blob
        offset = end + 1
    if offset != len(data):
        raise SourceRejected("Trailing bytes in Git blob stream")


def stage_source(mirror: Path, commit: str, output: Path) -> StagedSource:
    """Stage a pack containing only the signed commit and its current tree."""
    if _git(mirror, "rev-parse", "--is-bare-repository") != b"true\n":
        raise SourceRejected("Source must come from an approved bare mirror")
    files, objects = _inventory(mirror, commit)
    # Check file contents on the host before allowing the guest to see them.
    for _entry, _blob in _blobs(mirror, files):
        pass
    pack = _git(mirror, "pack-objects", "--stdout", "--no-reuse-object", "--no-reuse-delta",
                "--window=0", "--compression=0", content="\n".join(sorted(objects)).encode("ascii") + b"\n",
                limit=_MAX_OBJECT_BYTES)
    if not pack.startswith(b"PACK"):
        raise SourceRejected("Git did not produce a pinned source pack")
    with output.open("xb") as stream:
        stream.write(pack)
        stream.write(b"\0" * (-len(pack) % 512))
    output.chmod(0o444)
    return StagedSource(output, PinnedGuestSource(commit=commit, artifact_bytes=len(pack),
                                                 artifact_digest="sha256:" + sha256(pack).hexdigest()))


def materialize_source(device: Path, spec: PinnedGuestSource, workspace: Path) -> Path:
    """Verify the read-only source bytes and checkout exact regular Git blobs."""
    with device.open("rb") as stream:
        pack = stream.read(spec.artifact_bytes)
    if len(pack) != spec.artifact_bytes or "sha256:" + sha256(pack).hexdigest() != spec.artifact_digest:
        raise SourceRejected("Source drive bytes do not match the capability digest")
    git_dir = workspace / "objects.git"
    _git(git_dir, "init", "--bare", "--object-format=sha1", "--template=")
    git_dir.chmod(0o700)
    # The pack intentionally contains no history, refs, config or hooks.
    (git_dir / "shallow").write_text(spec.commit + "\n", encoding="ascii")
    _git(git_dir, "index-pack", "--strict", "--stdin", content=pack)
    _git(git_dir, "fsck", "--strict", "--no-reflogs", "--no-dangling", spec.commit)
    files, _ = _inventory(git_dir, spec.commit)
    checkout = workspace / "source"
    checkout.mkdir(mode=0o755)
    for entry, blob in _blobs(git_dir, files):
        target = checkout.joinpath(*entry.path.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(blob)
        target.chmod(0o755 if entry.mode == b"100755" else 0o644)
    return checkout
