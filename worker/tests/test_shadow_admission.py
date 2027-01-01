"""Real Ed25519 signatures, SQLite transactions and host capability probing."""

import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from workflo_schema.contracts.common import utc_now_ms
from workflo_worker_host.admission import PinnedRuntime, probe_capabilities
from workflo_worker_host.assignment import SandboxAssignmentV1
from workflo_worker_host.firecracker_client import JailerFirecrackerClient, VmmError
from workflo_worker_host.manager import ProvisionError, SandboxManager
from workflo_worker_host.shadow_admission import Admission, Grant


def issue(state, **overrides):
    key = Ed25519PrivateKey.generate()
    now = int(time.time())
    digest = "sha256:" + "a" * 64
    fields = {
        "assignment_id": "asg-1",
        "run_id": "run-1",
        "attempt_id": "attempt-1",
        "sandbox_id": "guest-1",
        "policy_digest": digest,
        "runtime_image_digest": digest,
        "guest_image": {
            "kernel_path": "/kernel",
            "kernel_sha256": digest,
            "rootfs_path": "/rootfs",
            "rootfs_sha256": digest,
        },
        "resource_limits": {
            "vcpus": 1,
            "memory_mib": 512,
            "disk_mib": 512,
            "wall_clock_seconds": 60,
        },
        "network_policy": {},
        "capabilities": ["tests.execute"],
        "issued_by": "scheduler",
        "issued_at": utc_now_ms(),
    }
    fields.update(overrides)
    job = SandboxAssignmentV1(**fields)
    g = Grant(
        "tenant",
        "mission",
        "host",
        "key",
        "scheduler",
        job.digest(),
        now,
        now + 120,
        61001,
        61001,
    )
    return (
        Admission(g, key.public_key().public_bytes_raw(), state),
        job.model_copy(update={"signature": key.sign(g.message()).hex()}),
        key,
    )


def test_one_winner(tmp_path):
    auth, job, _ = issue(tmp_path)

    def consume(_):
        try:
            auth.consume(job, 61001, 61001)
            return 1
        except sqlite3.IntegrityError:
            return 0

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(consume, range(16))) == 1
    with pytest.raises(sqlite3.IntegrityError):
        replace(auth).consume(job, 61001, 61001)


@pytest.mark.parametrize("field", ["mission", "tenant", "host", "key_id", "issuer"])
def test_scope(tmp_path, field):
    auth, job, _ = issue(tmp_path)
    with pytest.raises((InvalidSignature, ValueError)):
        replace(auth, grant=replace(auth.grant, **{field: "other"})).consume(
            job, 61001, 61001
        )
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "change",
    [
        {"attempt_id": "other"},
        {"signature": "00" * 64},
        {"signature": None},
        {"sandbox_id": "../other"},
        {"run_id": "other"},
    ],
)
def test_substitution(tmp_path, change):
    auth, job, _ = issue(tmp_path)
    with pytest.raises((ValueError, InvalidSignature)):
        auth.consume(job.model_copy(update=change), 61001, 61001)
    auth.consume(job, 61001, 61001)


def test_expiry(tmp_path):
    auth, job, key = issue(tmp_path)
    grant = replace(auth.grant, expires=auth.grant.issued)
    signed = job.model_copy(update={"signature": key.sign(grant.message()).hex()})
    with pytest.raises(ValueError, match="window"):
        replace(auth, grant=grant).consume(signed, 61001, 61001)


def test_shadow(tmp_path):
    auth, job, _ = issue(tmp_path, capabilities=["agent.explore"])
    with pytest.raises(ValueError, match="scope"):
        auth.consume(job, 61001, 61001)


def test_manager_boundary(tmp_path):
    auth, job, _ = issue(tmp_path)
    pin = PinnedRuntime("v1.18.0", "v1.18.0", "/opt/firecracker", "/opt/jailer")
    for uid, gid in [(0, 61001), (61001, 0), (-1, 1)]:
        with pytest.raises(VmmError):
            JailerFirecrackerClient(pinned=pin, uid=uid, gid=gid)
    client = JailerFirecrackerClient(pinned=pin)
    manager = SandboxManager(
        client=client,
        pinned=pin,
        capabilities=probe_capabilities(),
        uid=61001,
        gid=61001,
        admission=auth,
    )
    with pytest.raises(ProvisionError, match="shadow admission rejected"):
        manager.provision_sandbox(job.model_copy(update={"signature": "ab" * 64}))
    with pytest.raises(ProvisionError, match="worker ineligible"):
        manager.provision_sandbox(job)
    with pytest.raises(ProvisionError, match="shadow admission rejected"):
        manager.provision_sandbox(job)


def test_wrong_key_and_forbidden_egress(tmp_path):
    auth, job, _ = issue(tmp_path)
    other = Ed25519PrivateKey.generate().public_key().public_bytes_raw()
    with pytest.raises(InvalidSignature):
        replace(auth, public_key=other).consume(job, 61001, 61001)
    auth, job, _ = issue(
        tmp_path,
        network_policy={
            "allowed_destinations": [{"host": "example.invalid", "port": 443}]
        },
    )
    with pytest.raises(ValueError, match="scope"):
        auth.consume(job, 61001, 61001)


def test_listener_survives_rejected_attempt(tmp_path):
    from workflo_worker_host.vsock_channel import HostVsockChannel

    path = str(tmp_path / "listener")
    owner = HostVsockChannel(path)
    owner.listen()
    try:
        HostVsockChannel(path).close()
        assert (tmp_path / "listener").is_socket()
    finally:
        owner.close()
