from contextlib import closing
import os
from pathlib import Path
from queue import Queue
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace

import pytest

from test_m1_assignment import fixture_claim, verify
from workflo_worker_host.guest_runtime import run_guest_slice
from workflo_worker_host.m1_assignment import LocalGuestImage
from workflo_worker_host.m1_runner import FirecrackerM1Executor, PinnedRepositoryAdapter
from workflo_worker_host.m1_source import SourceRejected, materialize_source, stage_source
from workflo_worker_host.manager import SandboxManager
from workflo_worker_host.protocol import GuestMessageType, parse_frame


pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="pinned source verification requires Git")


def git(path, *args):
    return subprocess.check_output(["git", "-C", str(path), *args], stderr=subprocess.DEVNULL).decode().strip()


def make_mirror(path, files):
    repo = path / "repo"
    repo.mkdir()
    git(repo, "init", "--object-format=sha1")
    git(repo, "config", "user.name", "Workflo fixture")
    git(repo, "config", "user.email", "fixture@example.test")
    git(repo, "config", "commit.gpgsign", "false")
    git(repo, "config", "core.autocrlf", "false")
    (repo / "retired.txt").write_text("history-only fixture data\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "History that must stay on the host")
    (repo / "retired.txt").unlink()
    for name, contents in files.items():
        target = repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(contents)
    git(repo, "add", "-A")
    git(repo, "commit", "-m", "Approved fixture revision")
    commit = git(repo, "rev-parse", "HEAD")
    parent = git(repo, "rev-parse", "HEAD^")
    mirror = path / "mirror.git"
    git(path, "clone", "--bare", str(repo), str(mirror))
    return mirror, commit, parent


def test_source_pack_contains_exact_tree_and_excludes_parent(tmp_path):
    mirror, commit, parent = make_mirror(tmp_path, {
        "src/main.py": b"value = 1\n",
        ".gitattributes": b"src/main.py export-ignore\n",
    })
    prepared = stage_source(mirror, commit, tmp_path / "source.img")
    assert prepared.path.stat().st_size % 512 == 0
    assert stage_source(mirror, commit, tmp_path / "copy.img").spec == prepared.spec
    workspace = tmp_path / "guest"
    workspace.mkdir()
    checkout = materialize_source(prepared.path, prepared.spec, workspace)
    assert (checkout / "src" / "main.py").read_bytes() == b"value = 1\n"
    assert not (checkout / "retired.txt").exists()
    with pytest.raises(subprocess.CalledProcessError):
        git(workspace / "objects.git", "cat-file", "-t", parent)

    image = bytearray(prepared.path.read_bytes())
    image[12] ^= 1
    tampered = tmp_path / "different.img"
    tampered.write_bytes(image)
    with pytest.raises(SourceRejected, match="digest"):
        materialize_source(tampered, prepared.spec, workspace)

    different_workspace = tmp_path / "different-guest"
    different_workspace.mkdir()
    with pytest.raises(SourceRejected):
        materialize_source(prepared.path, prepared.spec.model_copy(update={"commit": parent}), different_workspace)


@pytest.mark.parametrize("files, reason", [
    ({"config/.env": b"TEST_ONLY=yes\n"}, "credential file"),
    ({"payload": b"version https://git-lfs.github.com/spec/v1\n"}, "Git LFS"),
])
def test_source_policy_refuses_unapproved_content(tmp_path, files, reason):
    mirror, commit, _ = make_mirror(tmp_path, files)
    with pytest.raises(SourceRejected, match=reason):
        stage_source(mirror, commit, tmp_path / "source.img")
    assert not (tmp_path / "source.img").exists()


@pytest.mark.parametrize("mode", ["120000", "160000"])
def test_source_refuses_link_entries(tmp_path, mode):
    make_mirror(tmp_path, {"relative.txt": b"safe/path\n"})
    repo = tmp_path / "repo"
    oid = git(repo, "rev-parse", "HEAD:relative.txt" if mode == "120000" else "HEAD")
    git(repo, "update-index", "--add", "--cacheinfo", f"{mode},{oid},blocked-entry")
    git(repo, "commit", "-m", "Fixture link entry")
    commit = git(repo, "rev-parse", "HEAD")
    mirror = tmp_path / "links.git"
    git(tmp_path, "clone", "--bare", str(repo), str(mirror))
    with pytest.raises(SourceRejected, match="symlink or a submodule"):
        stage_source(mirror, commit, tmp_path / "source.img")


def test_adapter_requires_project_scoped_mirror(tmp_path):
    envelope, keys = fixture_claim()
    adapter = PinnedRepositoryAdapter({("foreign-project", "example-org/fixture"): tmp_path}, tmp_path)
    with pytest.raises(SourceRejected, match="No source mirror"):
        with adapter.stage(verify(envelope, keys)):
            pytest.fail("foreign mirror was exposed to the guest")


@pytest.mark.skipif(sys.platform != "linux" or os.geteuid() != 0, reason="needs the Linux guest UID boundary")
@pytest.mark.parametrize("test_body, verdict", [("assert True", "pass"), ("assert False", "fail")])
def test_firecracker_adapter_runs_the_pinned_pytest_protocol(
    tmp_path, make_assignment, make_pinned, make_capabilities, monkeypatch, test_body, verdict,
):
    mirror, commit, _ = make_mirror(tmp_path, {"test_fixture.py": (
        "import os\n"
        "def test_fixture():\n"
        "    assert os.getuid() == 65534\n"
        "    assert 'WORKFLO_FIXTURE_PARENT_ONLY' not in os.environ\n"
        "    assert 'NoNewPrivs:\\t1' in open('/proc/self/status').read()\n"
        f"    {test_body}\n"
    ).encode()})
    monkeypatch.setenv("WORKFLO_FIXTURE_PARENT_ONLY", "parent-only test value")
    monkeypatch.setattr("workflo_worker_host.manager.check_eligibility", lambda *args: [])
    monkeypatch.setattr("workflo_worker_host.guest_runtime.run_fixed_workload", lambda path: pytest.fail("used host probe"))
    envelope, keys = fixture_claim(commit)
    claim = verify(envelope, keys)
    image = LocalGuestImage(claim.assignment.image_digest, make_assignment().guest_image)
    host_frames, guest_frames = Queue(), Queue()
    completed = []
    sessions = []

    def start(sandbox_id, config, _argv):
        source_drive = config["drives"][2]
        assert source_drive["drive_id"] == "source" and source_drive["is_read_only"] is True
        thread = Thread(target=lambda: completed.append(run_guest_slice(
            transport=SimpleNamespace(send=guest_frames.put, receive=host_frames.get),
            cmdline=config["boot-source"]["boot_args"], workspace=guest_workspace,
            source_device=Path(source_drive["path_on_host"]),
        )), daemon=True)
        sessions.append(thread)
        thread.start()

    alive = []

    def stop(sandbox_id):
        alive.clear()

    def send(frame):
        if parse_frame(frame).message_type is GuestMessageType.RUN_CAPABILITY_DELIVERED:
            alive.append(True)
        host_frames.put(frame)

    def factory(verifier, abort):
        return SandboxManager(
            client=SimpleNamespace(start=start, stop=stop, is_running=lambda _: bool(alive)),
            pinned=make_pinned(), capabilities=make_capabilities(),
            assignment_verifier=verifier, abort_requested=abort, send_guest_message=send,
            receive_guest_message=guest_frames.get, apply_network=lambda *args: None,
            remove_network=lambda *args: None, scratch_dir=str(tmp_path / "scratch"),
            vsock_dir=str(tmp_path / "vsock"), create_scratch_disk=lambda *args: None,
        )

    with TemporaryDirectory(prefix="workflo-guest-test-") as guest_workspace:
        Path(guest_workspace).chmod(0o755)
        adapter = PinnedRepositoryAdapter({("fixture-project", "example-org/fixture"): mirror}, tmp_path)
        result = FirecrackerM1Executor({image.image_digest: image}, factory, adapter)(claim, lambda: False)
        assert result.status == "reported" and result.qa_verdict == verdict
        assert result.evidence_digest and result.teardown
        assert result.evidence.guest.digest() == result.evidence_digest
        assert result.evidence.commit == commit
        assert all(check.detail is None for check in result.evidence.worker_teardown.checks)
        for thread in sessions:
            thread.join(timeout=3)
            assert not thread.is_alive()
    assert not list(tmp_path.glob("m1-source-*"))


@pytest.mark.skipif(sys.platform != "linux", reason="real Firecracker requires Linux")
def test_pinned_repository_runs_on_real_kvm():
    from integration.test_kvm_boot import _require_slice_env

    from workflo_worker_host.admission import PinnedRuntime, probe_capabilities
    from workflo_worker_host.assignment import GuestImageV1
    from workflo_worker_host.firecracker_client import JailerFirecrackerClient
    from workflo_worker_host.manager import vsock_uds_path
    from workflo_worker_host.network import apply_nftables, remove_nftables
    from workflo_worker_host.vsock_channel import HostVsockChannel, guest_initiated_listen_path

    kernel, rootfs = _require_slice_env()
    if os.environ.get("WORKFLO_M1_PINNED_ROOTFS_READY") != "1":
        pytest.skip("pinned-source guest image with Git and pytest is unavailable")
    kernel_digest = os.environ["WORKFLO_M1_KERNEL_SHA256"]
    rootfs_digest = os.environ["WORKFLO_M1_ROOTFS_SHA256"]
    images = {kernel_digest: kernel, rootfs_digest: rootfs}
    caps = probe_capabilities()
    caps.guest_images = images
    assert caps.kvm_available and caps.firecracker_path and caps.jailer_path
    pinned = PinnedRuntime(caps.firecracker_version, caps.jailer_version, caps.firecracker_path, caps.jailer_path, images)
    guest = GuestImageV1(kernel_path=kernel, kernel_sha256=kernel_digest,
                         rootfs_path=rootfs, rootfs_sha256=rootfs_digest)
    image = LocalGuestImage(rootfs_digest, guest)
    work_dir = os.environ.get("WORKFLO_M1_KVM_WORK_DIR", "/tmp")
    with TemporaryDirectory(prefix="wk-", dir=work_dir) as directory:
        tmp_path = Path(directory)
        mirror, commit, _ = make_mirror(tmp_path, {"test_source.py": b"def test_fixture():\n    assert 3 * 7 == 21\n"})
        envelope, keys = fixture_claim(commit, rootfs_digest)
        claim = verify(envelope, keys)
        sandbox_id = claim.assignment.sandbox_id
        client = JailerFirecrackerClient(pinned=pinned, chroot_base=str(tmp_path / "jail"),
                                        work_dir=str(tmp_path / "vmm"), uid=0, gid=0)
        vsock_dir = "/v"
        listen_path = client.host_view_path(sandbox_id, guest_initiated_listen_path(vsock_uds_path(vsock_dir, sandbox_id)))
        channel = HostVsockChannel(listen_path)

        def factory(verifier, abort):
            return SandboxManager(
                client=client, pinned=pinned, capabilities=caps, assignment_verifier=verifier,
                abort_requested=abort, send_guest_message=channel.send, receive_guest_message=channel.receive,
                close_guest_transport=channel.close, apply_network=apply_nftables, remove_network=remove_nftables,
                scratch_dir=str(tmp_path / "scratch"), vsock_dir=vsock_dir,
            )

        adapter = PinnedRepositoryAdapter({("fixture-project", "example-org/fixture"): mirror}, tmp_path)
        with closing(channel):
            channel.listen()
            result = FirecrackerM1Executor({rootfs_digest: image}, factory, adapter)(claim, lambda: False)
        assert result.status == "reported" and result.qa_verdict == "pass"
        assert result.evidence_digest and result.teardown
        assert not client.is_running(sandbox_id)
