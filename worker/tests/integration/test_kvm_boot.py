"""Gate B integration (Linux/KVM only) — real microVM proof.

These tests are the seed of Gate B (brief §18): boot a pinned Firecracker
microVM on real KVM, prove forbidden host access fails, enforce resources,
verify teardown. They are SKIPPED — with an explicit reason — on any host
without Linux+KVM; a skip is a documented non-proof, never a pass.

Full boot evidence requires the pinned release artifacts (Firecracker/
jailer binaries, guest kernel, rootfs) supplied by the release pipeline;
until those exist, this file documents and probes what CAN be probed
honestly on the current host.
"""

from __future__ import annotations

import platform

import pytest
from workflo_worker_host.admission import probe_capabilities

pytestmark = [
    pytest.mark.skipif(
        platform.system() != "Linux",
        reason="secure execution hosts are Linux/KVM only (ADR-0022); "
        "this skip is a documented non-proof, never a pass",
    ),
]


def _require_kvm():
    import os
    from pathlib import Path

    if not Path("/dev/kvm").exists():
        pytest.skip("/dev/kvm not present on this host (documented non-proof)")
    if not os.access("/dev/kvm", os.R_OK | os.W_OK):
        # Same condition the probe checks: a kvm device this identity
        # cannot use is a documented non-proof, not a pass and not a
        # probe failure (CI runners often ship /dev/kvm without access).
        pytest.skip(
            "/dev/kvm not rw-accessible to this identity (documented non-proof)"
        )


def test_probe_reports_kvm_honestly():
    _require_kvm()
    caps = probe_capabilities()
    assert caps.kvm_available is True
    assert caps.kvm_unavailable_reason is None


def test_probe_reports_pinned_toolchain_when_present():
    _require_kvm()
    caps = probe_capabilities()
    # The probe must never fabricate versions: absent binaries are None.
    if caps.firecracker_path is None:
        pytest.skip("Firecracker binary not installed on this host")
    assert caps.firecracker_version is not None
    assert caps.jailer_version is not None


# ---------------------------------------------------------------------------
# Full slice e2e: one real guest, fixed workload, host evidence, verified
# termination. Requires the complete KVM toolchain + prepared artifacts —
# every missing piece is an explicit skip (documented non-proof).
# ---------------------------------------------------------------------------


def _require_slice_env():
    """Return (kernel_path, rootfs_path) or skip with the missing piece."""
    import os
    import shutil
    from pathlib import Path

    if not Path("/dev/kvm").exists():
        pytest.skip("/dev/kvm not present (documented non-proof)")
    if shutil.which("nft") is None:
        pytest.skip("nft not installed — egress cannot be enforced (non-proof)")
    if os.geteuid() != 0:
        pytest.skip("slice e2e needs root (jailer chroot + nftables)")
    kernel = os.environ.get("WORKFLO_SLICE_KERNEL")
    rootfs = os.environ.get("WORKFLO_SLICE_ROOTFS")
    if not kernel or not rootfs:
        pytest.skip(
            "WORKFLO_SLICE_KERNEL/WORKFLO_SLICE_ROOTFS not set — pinned "
            "guest images required (documented non-proof)"
        )
    for path in (kernel, rootfs):
        if not Path(path).exists():
            pytest.skip(f"guest image missing: {path} (documented non-proof)")
    # The rootfs must contain the guest runtime (python + workflo_worker_host).
    # The provision script builds it; without it the guest cannot dial in.
    if os.environ.get("WORKFLO_SLICE_ROOTFS_READY") != "1":
        pytest.skip(
            "rootfs not confirmed to contain the guest runtime "
            "(set WORKFLO_SLICE_ROOTFS_READY=1 after provisioning)"
        )
    return kernel, rootfs


def test_slice_end_to_end_on_kvm(tmp_path):
    """Real Firecracker boot + fixed workload + verified teardown.

    This is the Gate B slice proof: it runs ONLY on a provisioned KVM host
    with pinned artifacts. On any lesser host it skips — a skip is a
    documented non-proof, never a pass (ADR-0022: mocks do not satisfy
    Gate B).
    """
    import json
    import os
    from pathlib import Path

    from workflo_schema.contracts.outcomes import TrustVerificationStatus
    from workflo_worker_host.admission import probe_capabilities
    from workflo_worker_host.assignment import SandboxAssignmentV1
    from workflo_worker_host.firecracker_client import JailerFirecrackerClient
    from workflo_worker_host.network import apply_nftables, remove_nftables
    from workflo_worker_host.shadow_admission import Admission, Grant
    from workflo_worker_host.slice import run_slice

    kernel_path, rootfs_path = _require_slice_env()

    import hashlib
    import shutil

    scratch = Path("/var/lib/workflo/scratch")
    manifest = Path("/opt/workflo/release.json").read_bytes()
    assert hashlib.sha256(manifest).hexdigest() == os.environ["WORKFLO_RELEASE_SHA256"]
    release = json.loads(manifest)
    assert release["release"] == "v1.18.0"
    for role, name in (
        ("firecracker", shutil.which("firecracker")),
        ("jailer", shutil.which("jailer")),
        ("rootfs", rootfs_path),
        ("kernel", kernel_path),
    ):
        record = release["artifacts"][role]
        assert name and record["path"] == name
        artifact = Path(name)
        assert artifact.resolve(strict=True) == artifact
        for entry in (artifact, *artifact.parents):
            assert entry.stat().st_uid == 0 and not entry.stat().st_mode & 0o022
        with artifact.open("rb") as f:
            assert hashlib.file_digest(f, "sha256").hexdigest() == record["sha256"]
    caps = probe_capabilities(total_disk_mib=shutil.disk_usage(scratch).free // 1048576)
    assert caps.kvm_available is True
    assert caps.firecracker_path and caps.jailer_path

    kernel_digest = "sha256:" + release["artifacts"]["kernel"]["sha256"]
    rootfs_digest = "sha256:" + release["artifacts"]["rootfs"]["sha256"]
    caps.guest_images = {
        kernel_digest: kernel_path,
        rootfs_digest: rootfs_path,
    }

    from workflo_worker_host.admission import PinnedRuntime

    pinned = PinnedRuntime(
        firecracker_version=caps.firecracker_version,
        jailer_version=caps.jailer_version,
        firecracker_path=caps.firecracker_path,
        jailer_path=caps.jailer_path,
        guest_images=dict(caps.guest_images),
    )

    # The test operator installs the trust anchor and scheduler expectation
    # separately from the untrusted delivery. Never mint them in this test.
    trusted = Path("/etc/workflo/shadow")
    for path in (trusted, trusted / "issuer.hex", trusted / "expected.json"):
        assert path.resolve(strict=True) == path
        assert path.stat().st_uid == 0 and not path.stat().st_mode & 0o022
    grant = Grant(**json.loads((trusted / "expected.json").read_text()))
    admission = Admission(
        grant,
        bytes.fromhex((trusted / "issuer.hex").read_text()),
        Path("/var/lib/workflo/admission"),
    )
    assignment = SandboxAssignmentV1.model_validate_json(
        Path(os.environ["WORKFLO_SIGNED_ASSIGNMENT"]).read_bytes()
    )
    sandbox_id = assignment.sandbox_id
    assert assignment.guest_image.kernel_sha256 == kernel_digest
    assert assignment.guest_image.rootfs_sha256 == rootfs_digest
    assert assignment.guest_image.kernel_path == kernel_path
    assert assignment.guest_image.rootfs_path == rootfs_path

    client = JailerFirecrackerClient(
        pinned=pinned,
        chroot_base="/srv/jailer",
        work_dir=str(tmp_path / "vmm"),
        uid=grant.uid,
        gid=grant.gid,
        stop_grace_seconds=10.0,
    )

    # The guest image's init must run the guest runtime (main()); until the
    # rootfs is confirmed to contain it, this test skips above.
    report = run_slice(
        assignment=assignment,
        client=client,
        pinned=pinned,
        capabilities=caps,
        output_dir=tmp_path / "reports",
        apply_network=apply_nftables,
        remove_network=remove_nftables,
        require_signed_assignment=True,
        admission=admission,
        guest_ready_timeout_seconds=60,
        workload_timeout_seconds=60,
        shutdown_grace_seconds=15,
        scratch_dir=str(scratch),
        vsock_dir="/run/wf",
        uid=grant.uid,
        gid=grant.gid,
    )

    # The three axes must each be honest on real hardware.
    assert report.execution_status == "completed", report.error
    assert report.qa_status == "pass", report.workload_result
    assert report.trust_status == TrustVerificationStatus.VERIFIED_CLEAN.value
    assert report.termination in ("graceful", "forced")
    assert report.workload_result["ok"] is True
    # Serial log captured as host evidence.
    serial_entries = [
        e for e in report.host_evidence if e.get("event") == "vmm_lifecycle"
    ]
    assert serial_entries and serial_entries[0]["serial_log_sha256"]
    # Nothing left running.
    assert not client.is_running(sandbox_id)
