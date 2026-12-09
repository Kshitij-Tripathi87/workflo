"""Worker admission: host eligibility probing (brief §8.4, §3.8).

A worker that lacks KVM, runs an unpinned Firecracker/jailer, lacks the
approved guest image, or cannot satisfy the assignment's resource limits is
INELIGIBLE. The run stays pending or fails with an explicit infrastructure
reason. There is no fallback: Docker and bwrap never substitute for the
microVM boundary (ADR-0022), and a failed admission check is never silent.
"""

from __future__ import annotations

import platform
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from workflo_worker_host.assignment import SandboxAssignmentV1

__all__ = [
    "ELIGIBILITY_BLOCKERS",
    "HostProbeError",
    "PinnedRuntime",
    "WorkerCapabilities",
    "check_eligibility",
    "probe_capabilities",
]


@dataclass(frozen=True)
class PinnedRuntime:
    """The ONLY versions this worker may run (release-pinned)."""

    firecracker_version: str
    jailer_version: str
    firecracker_path: str
    jailer_path: str
    # Guest image allowlist: digest -> artifact path.
    guest_images: dict = field(default_factory=dict)


@dataclass
class WorkerCapabilities:
    """What this host honestly reports about itself."""

    platform: str
    machine: str
    kernel_release: str
    kvm_available: bool
    kvm_unavailable_reason: str | None
    firecracker_path: str | None
    firecracker_version: str | None
    jailer_path: str | None
    jailer_version: str | None
    guest_images: dict
    available_vcpus: int
    available_memory_mib: int
    available_disk_mib: int
    healthy: bool = True
    notes: list = field(default_factory=list)


class HostProbeError(RuntimeError):
    """The host could not be probed honestly; treat as ineligible."""


def _run_version(command: list) -> str | None:
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip() or result.stderr.strip() or None


def _kvm_available() -> tuple:
    """Require the KVM API and VM creation, then close every acquired descriptor.

    Device permissions alone do not establish usable hardware virtualization.
    No vCPU is started and no guest code executes during this probe.
    """
    kvm = Path("/dev/kvm")
    if not kvm.exists():
        return False, "/dev/kvm does not exist"
    # NOTE (defect fix): pathlib has no PosixPath.is_device() — the API is
    # is_char_device(); the old name raised AttributeError on any host
    # where /dev/kvm exists (caught only once CI ran worker tests).
    if not kvm.is_char_device():
        return False, "/dev/kvm is not a character device"
    import os

    if not os.access(kvm, os.R_OK | os.W_OK):
        return False, "/dev/kvm is not rw-accessible to this service identity"
    try:
        import fcntl

        descriptor = os.open(kvm, os.O_RDWR | os.O_CLOEXEC)
        try:
            if fcntl.ioctl(descriptor, 0xAE00, 0) != 12:  # KVM_GET_API_VERSION
                return False, "unsupported KVM API version (expected 12)"
            vm = fcntl.ioctl(descriptor, 0xAE01, 0)  # KVM_CREATE_VM, no guest started
            os.close(vm)
        finally:
            os.close(descriptor)
    except (ImportError, OSError) as error:
        return False, f"KVM API or VM creation unavailable ({type(error).__name__}, errno={getattr(error, 'errno', None)})"
    return True, None


def probe_capabilities(
    *,
    reserved_vcpus: int = 0,
    reserved_memory_mib: int = 0,
    reserved_disk_mib: int = 0,
    total_memory_mib: int | None = None,
    total_disk_mib: int | None = None,
) -> WorkerCapabilities:
    """Probe the host for real. No value is ever assumed available."""
    system = platform.system()
    kvm_ok, kvm_reason = (
        _kvm_available() if system == "Linux" else (False, f"platform {system} is not a secure execution host (ADR-0022)")
    )

    fc_path = shutil.which("firecracker")
    jailer_path = shutil.which("jailer")
    fc_version = (
        _run_version([fc_path, "--version"]) if fc_path and system == "Linux" else None
    )
    jailer_version = (
        _run_version([jailer_path, "--version"])
        if jailer_path and system == "Linux"
        else None
    )

    try:
        import os

        cpu_count = os.cpu_count() or 1
        available_vcpus = max(0, cpu_count - reserved_vcpus)
        mem_mib = total_memory_mib
        if mem_mib is None:
            try:
                with open("/proc/meminfo", encoding="ascii") as handle:
                    for line in handle:
                        if line.startswith("MemTotal:"):
                            mem_mib = int(line.split()[1]) // 1024
                            break
            except OSError:
                mem_mib = 0
        disk_mib = total_disk_mib or 0
    except Exception as exc:
        raise HostProbeError(f"host probe failed: {type(exc).__name__}: {exc}") from exc

    return WorkerCapabilities(
        platform=system,
        machine=platform.machine(),
        kernel_release=platform.release(),
        kvm_available=kvm_ok,
        kvm_unavailable_reason=kvm_reason,
        firecracker_path=fc_path,
        firecracker_version=fc_version,
        jailer_path=jailer_path,
        jailer_version=jailer_version,
        guest_images={},
        available_vcpus=available_vcpus,
        available_memory_mib=max(0, (mem_mib or 0) - reserved_memory_mib),
        available_disk_mib=max(0, disk_mib - reserved_disk_mib),
    )


def _pin_version_matches(reported: str | None, pinned: str) -> bool:
    """Compare complete version tokens, not arbitrary substrings.

    Accept bare versions or the conventional Firecracker/jailer prefix. This
    is only a version check; it does not authenticate the executable.
    """
    pattern = r"(?:(?:Firecracker|Jailer) )?(v[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.-]+)?)"
    expected = re.fullmatch(pattern, pinned or "")
    observed = re.fullmatch(pattern, reported or "")
    return bool(expected and observed and expected.group(1) == observed.group(1))


def check_eligibility(
    caps: WorkerCapabilities,
    assignment: SandboxAssignmentV1,
    pinned: PinnedRuntime,
) -> list:
    """Return the list of blockers; EMPTY means eligible. Fail closed."""
    blockers: list = []
    if caps.platform != "Linux":
        blockers.append(
            f"platform {caps.platform} is not a supported secure execution host"
        )
    if caps.machine != "x86_64":
        blockers.append("production M1 host requires x86_64 (KVM test-host requirements)")
    if caps.platform == "Linux" and any(marker in caps.kernel_release.casefold() for marker in ("microsoft", "wsl")):
        blockers.append("nested WSL is diagnostic-only and cannot qualify a production host (KVM test-host requirements)")
    if not caps.kvm_available:
        blockers.append(
            f"KVM unavailable ({caps.kvm_unavailable_reason}); "
            "no fallback backend is permitted (ADR-0022)"
        )
    if not _pin_version_matches(caps.firecracker_version, pinned.firecracker_version):
        blockers.append(
            f"Firecracker version mismatch: reported {caps.firecracker_version!r}, "
            f"pinned {pinned.firecracker_version!r}"
        )
    if not _pin_version_matches(caps.jailer_version, pinned.jailer_version):
        blockers.append(
            f"jailer version mismatch: reported {caps.jailer_version!r}, "
            f"pinned {pinned.jailer_version!r}"
        )
    for name, reported_path, pinned_path in (
        ("Firecracker", caps.firecracker_path, pinned.firecracker_path),
        ("jailer", caps.jailer_path, pinned.jailer_path),
    ):
        if not pinned_path or not Path(pinned_path).is_absolute() or reported_path != pinned_path:
            blockers.append(f"{name} path does not match the configured absolute pin")
    if not caps.healthy:
        blockers.append("host health check failed")

    limits = assignment.resource_limits
    if caps.available_vcpus < limits.vcpus:
        blockers.append(
            f"insufficient vCPUs: need {limits.vcpus}, have {caps.available_vcpus}"
        )
    if caps.available_memory_mib < limits.memory_mib:
        blockers.append(
            f"insufficient memory: need {limits.memory_mib} MiB, "
            f"have {caps.available_memory_mib} MiB"
        )
    if caps.available_disk_mib < limits.disk_mib:
        blockers.append(
            f"insufficient disk: need {limits.disk_mib} MiB, "
            f"have {caps.available_disk_mib} MiB"
        )

    # The path consumed by the VM must match both the release allowlist and
    # the host's capability report. These comparisons are not file hashing.
    for kind, digest, path in (
        ("kernel", assignment.guest_image.kernel_sha256, assignment.guest_image.kernel_path),
        ("rootfs", assignment.guest_image.rootfs_sha256, assignment.guest_image.rootfs_path),
    ):
        if (not Path(path).is_absolute() or pinned.guest_images.get(digest) != path
                or caps.guest_images.get(digest) != path):
            blockers.append(
                f"guest {kind} {digest} and path do not match the approved image allowlist"
            )
    return blockers


# The blockers that gate release (manual §3.8): a worker missing ANY of
# these must not receive customer work. Exported for the doctor/gate tooling.
ELIGIBILITY_BLOCKERS: frozenset = frozenset(
    {
        "platform",
        "kvm",
        "firecracker_version",
        "jailer_version",
        "capacity",
        "guest_image",
        "health",
    }
)
