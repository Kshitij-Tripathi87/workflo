"""The pinned pytest profile and its bounded, guest-reported observations."""

from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import os
from pathlib import Path
import selectors
import signal
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from typing import Annotated, Literal

from pydantic import Field

from workflo_schema.contracts.common import DigestString
from workflo_schema.contracts.m1_lease import LeaseWireModel
from workflo_worker_host.m1_source import MAX_OUTPUT_BYTES, SOURCE_DEVICE, PinnedGuestSource, SourceRejected, materialize_source

_WORKLOAD_UID = 65534
_WORKLOAD_GID = 65534
_LAUNCH = """
import ctypes, os, resource, sys
if ctypes.CDLL(None).prctl(38, 1, 0, 0, 0) != 0:
    sys.exit(125)
resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
limit = int(sys.argv[1])
resource.setrlimit(resource.RLIMIT_FSIZE, (limit, limit))
os.execv(sys.executable, (sys.executable, '-I', '-m', 'pytest', '-q', '--junitxml=' + sys.argv[2]))
"""


class OutputDigest(LeaseWireModel):
    digest: DigestString
    size: Annotated[int, Field(ge=0, le=MAX_OUTPUT_BYTES)]


class PinnedPytestResult(LeaseWireModel):
    format: Literal["m1-pinned-pytest-v1"] = "m1-pinned-pytest-v1"
    source: PinnedGuestSource
    exit_code: Annotated[int, Field(ge=0, le=5)]
    output: OutputDigest
    junit: OutputDigest

    @property
    def qa_verdict(self) -> Literal["pass", "fail", "inconclusive"]:
        return {0: "pass", 1: "fail"}.get(self.exit_code, "inconclusive")


def _hash_output(stream, limit: int) -> OutputDigest:
    contents = stream.read(limit + 1)
    if len(contents) > limit:
        raise SourceRejected("Pytest exceeded the combined output budget")
    return OutputDigest(digest="sha256:" + sha256(contents).hexdigest(), size=len(contents))


def _read_report(path: Path, limit: int) -> OutputDigest:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as report:
        metadata = os.fstat(report.fileno())
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1:
            raise SourceRejected("Pytest report is not a regular private file")
        return _hash_output(report, limit)


def _run_pytest(checkout: Path, output: Path, deadline: float) -> tuple[int, OutputDigest, OutputDigest]:
    report = output / "report.xml"
    if deadline <= monotonic():
        raise SourceRejected("Pinned pytest expired before launch")
    with subprocess.Popen(
        [sys.executable, "-I", "-c", _LAUNCH, str(MAX_OUTPUT_BYTES), str(report)],
        cwd=checkout, user=_WORKLOAD_UID, group=_WORKLOAD_GID, extra_groups=[], umask=0o077,
        env={"HOME": str(output), "TMPDIR": str(output),
             "PATH": f"{Path(sys.executable).parent}:/usr/bin:/bin", "LANG": "C.UTF-8",
             "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "PYTEST_ADDOPTS": "-p no:cacheprovider"},
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True,
    ) as process, selectors.DefaultSelector() as selector:
        assert process.stdout is not None
        digest = sha256()
        total = 0
        fd = process.stdout.fileno()
        selector.register(fd, selectors.EVENT_READ)
        try:
            while True:
                remaining = deadline - monotonic()
                if remaining <= 0 or not selector.select(remaining):
                    raise SourceRejected("Pinned pytest exceeded the capability deadline")
                chunk = os.read(fd, 65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_OUTPUT_BYTES:
                    raise SourceRejected("Pinned pytest exceeded the output budget")
                digest.update(chunk)
            exit_code = process.wait(timeout=max(0, deadline - monotonic()))
        finally:
            # Terminate residual descendants in the workload process group.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
    if exit_code not in range(6):
        raise SourceRejected("Pinned pytest did not return a supported exit status")
    log = OutputDigest(digest="sha256:" + digest.hexdigest(), size=total)
    junit = _read_report(report, MAX_OUTPUT_BYTES - total)
    if junit.size == 0:
        raise SourceRejected("Pinned pytest produced an empty report")
    return exit_code, log, junit


def run_pinned_pytest(spec: PinnedGuestSource, device: Path, workspace: Path, expires_at: str) -> dict:
    if sys.platform != "linux" or os.geteuid() != 0:
        raise SourceRejected("Pinned pytest requires a privileged Linux guest supervisor")
    if device == SOURCE_DEVICE and (not stat.S_ISBLK(device.stat().st_mode)
        or (Path("/sys/class/block") / device.name / "ro").read_text().strip() != "1"):
        raise SourceRejected("Pinned source requires a read-only guest block device")
    remaining = (datetime.fromisoformat(expires_at) - datetime.now(timezone.utc)).total_seconds()
    deadline = monotonic() + remaining
    with TemporaryDirectory(prefix="m1-", dir=workspace) as directory:
        attempt = Path(directory)
        attempt.chmod(0o755)
        checkout = materialize_source(device, spec, attempt)
        output = attempt / "output"
        output.mkdir(mode=0o700)
        os.chown(output, _WORKLOAD_UID, _WORKLOAD_GID)
        exit_code, log, junit = _run_pytest(checkout, output, deadline)
        return PinnedPytestResult(source=spec, exit_code=exit_code, output=log, junit=junit).model_dump(mode="json")
