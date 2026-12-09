"""Worker admission / eligibility tests — fail-closed, no fallback."""

from __future__ import annotations

from workflo_worker_host.admission import check_eligibility


def test_fully_qualified_host_is_eligible(
    make_assignment, make_pinned, make_capabilities
):
    blockers = check_eligibility(make_capabilities(), make_assignment(), make_pinned())
    assert blockers == []


def test_non_linux_platform_blocks(make_assignment, make_pinned, make_capabilities):
    caps = make_capabilities(
        platform="Windows", kvm_available=False, kvm_unavailable_reason="not linux"
    )
    blockers = check_eligibility(caps, make_assignment(), make_pinned())
    assert any("not a supported secure execution host" in b for b in blockers)
    assert any("KVM unavailable" in b for b in blockers)


def test_missing_kvm_blocks_and_names_no_fallback(
    make_assignment, make_pinned, make_capabilities
):
    caps = make_capabilities(
        kvm_available=False, kvm_unavailable_reason="/dev/kvm does not exist"
    )
    blockers = check_eligibility(caps, make_assignment(), make_pinned())
    assert any("no fallback backend is permitted" in b for b in blockers)


def test_firecracker_version_mismatch_blocks(
    make_assignment, make_pinned, make_capabilities
):
    caps = make_capabilities(firecracker_version="Firecracker v1.6.0")
    blockers = check_eligibility(caps, make_assignment(), make_pinned())
    assert any("Firecracker version mismatch" in b for b in blockers)


def test_jailer_version_mismatch_blocks(
    make_assignment, make_pinned, make_capabilities
):
    caps = make_capabilities(jailer_version="v1.5.0")
    blockers = check_eligibility(caps, make_assignment(), make_pinned())
    assert any("jailer version mismatch" in b for b in blockers)


def test_missing_firecracker_binary_blocks(
    make_assignment, make_pinned, make_capabilities
):
    caps = make_capabilities(firecracker_version=None)
    blockers = check_eligibility(caps, make_assignment(), make_pinned())
    assert any("Firecracker version mismatch" in b for b in blockers)


def test_capacity_shortage_blocks_each_resource(
    make_assignment, make_pinned, make_capabilities
):
    caps = make_capabilities(
        available_vcpus=1, available_memory_mib=512, available_disk_mib=1024
    )
    blockers = check_eligibility(caps, make_assignment(), make_pinned())
    assert any("insufficient vCPUs" in b for b in blockers)
    assert any("insufficient memory" in b for b in blockers)
    assert any("insufficient disk" in b for b in blockers)


def test_unapproved_guest_image_blocks(make_assignment, make_pinned, make_capabilities):
    caps = make_capabilities(guest_images={})
    blockers = check_eligibility(caps, make_assignment(), make_pinned())
    assert any("guest kernel" in b for b in blockers)
    assert any("guest rootfs" in b for b in blockers)


def test_unhealthy_host_blocks(make_assignment, make_pinned, make_capabilities):
    caps = make_capabilities(healthy=False)
    blockers = check_eligibility(caps, make_assignment(), make_pinned())
    assert any("health check failed" in b for b in blockers)


def test_kvm_probe_device_branch_never_raises(monkeypatch):
    """Regression: _kvm_available() called PosixPath.is_device() — no such
    pathlib API — and crashed with AttributeError on ANY host where
    /dev/kvm exists (e.g. CI runners). The device branch must return an
    honest verdict instead of raising."""
    from pathlib import Path

    from workflo_worker_host.admission import _kvm_available

    # Force the device-exists branch; stat still fails (device absent in
    # this environment) -> is_char_device() must degrade to False.
    monkeypatch.setattr(Path, "exists", lambda self: True)
    monkeypatch.setattr(Path, "is_char_device", lambda self: False)
    ok, reason = _kvm_available()
    assert ok is False
    assert isinstance(reason, str) and reason


def test_kvm_probe_absent_device_is_honest():
    from pathlib import Path

    from workflo_worker_host.admission import _kvm_available

    if Path("/dev/kvm").exists():
        ok, reason = _kvm_available()
        assert ok in (True, False)
        assert (reason is None) is ok
    else:
        ok, reason = _kvm_available()
        assert ok is False
        assert "does not exist" in reason


def test_full_probe_never_raises():
    from workflo_worker_host.admission import probe_capabilities

    caps = probe_capabilities()
    assert caps.kvm_available in (True, False)
    assert (caps.kvm_unavailable_reason is None) is caps.kvm_available


def test_wsl_kvm_cannot_satisfy_production_admission(
    make_assignment, make_pinned, make_capabilities
):
    for kernel in (
        "6.18.58.1-microsoft-standard-WSL2",
        "5.15.90.1-MICROSOFT-standard",
        "6.1-wsl-custom",
    ):
        blockers = check_eligibility(
            make_capabilities(kernel_release=kernel), make_assignment(), make_pinned()
        )
        assert any("nested WSL is diagnostic-only" in blocker for blocker in blockers)


def test_unsupported_production_architecture_blocks(
    make_assignment, make_pinned, make_capabilities
):
    blockers = check_eligibility(
        make_capabilities(machine="aarch64"), make_assignment(), make_pinned()
    )
    assert any("requires x86_64" in blocker for blocker in blockers)


def test_real_kvm_probe_closes_api_and_vm_descriptors(monkeypatch):
    import os
    import sys
    from pathlib import Path
    from types import SimpleNamespace

    from workflo_worker_host.admission import _kvm_available

    closed = []
    calls = []

    def ioctl(descriptor, operation, argument):
        calls.append((descriptor, operation, argument))
        return {0xAE00: 12, 0xAE01: 102}[operation]

    with monkeypatch.context() as patch:
        patch.setattr(Path, "exists", lambda _: True)
        patch.setattr(Path, "is_char_device", lambda _: True)
        patch.setattr(os, "access", lambda *_: True)
        patch.setattr(os, "open", lambda *_: 101)
        patch.setattr(os, "O_CLOEXEC", getattr(os, "O_CLOEXEC", 0x80000), raising=False)
        patch.setattr(os, "close", closed.append)
        patch.setitem(sys.modules, "fcntl", SimpleNamespace(ioctl=ioctl))
        result = _kvm_available()
    assert result == (True, None)
    assert calls == [(101, 0xAE00, 0), (101, 0xAE01, 0)]
    assert closed == [102, 101]


def test_kvm_api_mismatch_and_vm_creation_failure_fail_closed(monkeypatch):
    import errno
    import os
    import sys
    from pathlib import Path
    from types import SimpleNamespace

    from workflo_worker_host.admission import _kvm_available

    for failure in ("api", "vm"):
        closed = []

        def ioctl(_descriptor, operation, _argument, failure=failure):
            if failure == "api":
                return 11
            if operation == 0xAE00:
                return 12
            raise OSError(errno.EPERM, "VM creation denied")

        with monkeypatch.context() as patch:
            patch.setattr(Path, "exists", lambda _: True)
            patch.setattr(Path, "is_char_device", lambda _: True)
            patch.setattr(os, "access", lambda *_: True)
            patch.setattr(os, "open", lambda *_: 101)
            patch.setattr(os, "O_CLOEXEC", getattr(os, "O_CLOEXEC", 0x80000), raising=False)
            patch.setattr(os, "close", closed.append)
            patch.setitem(sys.modules, "fcntl", SimpleNamespace(ioctl=ioctl))
            ok, reason = _kvm_available()
        assert not ok and reason
        assert closed == [101]


def test_versions_require_complete_release_tokens(
    make_assignment, make_pinned, make_capabilities
):
    for pin in ("", "v1", "1.7.0", "v1.7", "v1.7.0 "):
        blockers = check_eligibility(
            make_capabilities(), make_assignment(), make_pinned(firecracker_version=pin)
        )
        assert any("Firecracker version mismatch" in b for b in blockers), pin
    for reported in (
        "Firecracker v1.7.0-evil",
        "Firecracker v1.7.01",
        "malicious v1.7.0",
        "v1.7.0 extra",
    ):
        blockers = check_eligibility(
            make_capabilities(firecracker_version=reported),
            make_assignment(),
            make_pinned(),
        )
        assert any("Firecracker version mismatch" in b for b in blockers), reported


def test_runtime_executable_paths_must_match_pins(
    make_assignment, make_pinned, make_capabilities
):
    for caps in (
        make_capabilities(firecracker_path=None),
        make_capabilities(jailer_path="/tmp/jailer"),
    ):
        assert any(
            "path does not match" in b
            for b in check_eligibility(caps, make_assignment(), make_pinned())
        )
    assert any(
        "path does not match" in b
        for b in check_eligibility(
            make_capabilities(firecracker_path="firecracker"),
            make_assignment(),
            make_pinned(firecracker_path="firecracker"),
        )
    )


def test_image_digest_and_path_must_match_both_allowlists(
    make_assignment, make_pinned, make_capabilities
):
    assignment = make_assignment()
    image = assignment.guest_image
    for pinned, caps in (
        (make_pinned(guest_images={}), make_capabilities()),
        (
            make_pinned(),
            make_capabilities(
                guest_images={
                    image.kernel_sha256: "/tmp/other",
                    image.rootfs_sha256: image.rootfs_path,
                }
            ),
        ),
        (
            make_pinned(
                guest_images={
                    image.kernel_sha256: "/tmp/other",
                    image.rootfs_sha256: image.rootfs_path,
                }
            ),
            make_capabilities(),
        ),
    ):
        assert any(
            "guest kernel" in b for b in check_eligibility(caps, assignment, pinned)
        )
    changed = assignment.model_copy(
        update={"guest_image": image.model_copy(update={"rootfs_path": "/tmp/other"})}
    )
    assert any(
        "guest rootfs" in b
        for b in check_eligibility(make_capabilities(), changed, make_pinned())
    )
