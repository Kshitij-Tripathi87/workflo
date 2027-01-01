"""Run against an empty disposable PostgreSQL database with P19_DSN."""

import asyncio
import os
import tempfile
from pathlib import Path
from uuid import uuid4

import asyncpg
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from workflo_schema.contracts.common import utc_now_ms
from workflo_worker_host.assignment import SandboxAssignmentV1
from workflo_worker_host.scheduler import (
    DDL,
    OnlineAdmission,
    enroll,
    issue,
    reconcile,
    revoke,
)
from workflo_worker_host.shadow_admission import Admission


def pending():
    ident = uuid4().hex
    return SandboxAssignmentV1(
        assignment_id="asg-" + ident,
        attempt_id="try-" + ident,
        run_id="run-" + ident,
        sandbox_id="vm-" + ident,
        policy_digest="sha256:" + "1" * 64,
        runtime_image_digest="sha256:" + "2" * 64,
        guest_image={
            "kernel_path": "/kernel",
            "kernel_sha256": "sha256:" + "3" * 64,
            "rootfs_path": "/rootfs",
            "rootfs_sha256": "sha256:" + "4" * 64,
        },
        resource_limits={
            "vcpus": 1,
            "memory_mib": 512,
            "disk_mib": 512,
            "wall_clock_seconds": 60,
        },
        network_policy={},
        capabilities=("tests.execute", "evidence.submit"),
        issued_by="shadow-scheduler",
        issued_at=utc_now_ms(),
    )


async def test():
    dsn = os.environ["P19_DSN"]
    db = await asyncpg.connect(dsn)
    await db.execute(DDL)
    tenant = str(uuid4())
    key = Ed25519PrivateKey.generate()
    pub = key.public_key().public_bytes_raw()
    await enroll(db, tenant, "qa", pub)

    async def new():
        return await issue(
            db,
            pending(),
            tenant=tenant,
            mission="test",
            host="runner",
            kid="qa",
            key=key,
            uid=61001,
            gid=61001,
        )

    g, job = await new()

    def spend(g, job):
        with tempfile.TemporaryDirectory() as path:
            auth = OnlineAdmission(g, pub, Path(path), dsn, "runner")
            try:
                auth.consume(job, 61001, 61001)
                return 1
            except PermissionError:
                return 0

    with tempfile.TemporaryDirectory() as path:
        try:
            Admission(g, pub, Path(path)).consume(job, 61001, 61001)
        except PermissionError:
            pass
        else:
            raise AssertionError("offline downgrade")
    won = await asyncio.gather(*(asyncio.to_thread(spend, g, job) for _ in range(12)))
    assert sum(won) == 1
    await db.close()
    db = await asyncpg.connect(dsn)
    assert await reconcile(db, tenant, "test", job.digest()) == "spent"
    assert await reconcile(db, "other", "test", job.digest()) is None
    assert await asyncio.to_thread(spend, g, job) == 0
    g, job = await new()
    await revoke(db, tenant, "qa")
    assert await asyncio.to_thread(spend, g, job) == 0
    assert await reconcile(db, tenant, "test", job.digest()) == "revoked"
    try:
        await new()
    except PermissionError:
        pass
    else:
        raise AssertionError("revoked key issued a grant")
    await db.close()
    print(
        "12 concurrent clients, one spend. Reconnect, replay, tenant, downgrade and key revocation checks passed."
    )


if __name__ == "__main__":
    asyncio.run(test())
