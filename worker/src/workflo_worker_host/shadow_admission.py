"""Local, one-use shadow grants. Trust configuration comes from the host, never a job."""

from __future__ import annotations

import os
import re
import sqlite3
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from workflo_schema.contracts.canonical import canonical_bytes

from workflo_worker_host.assignment import SandboxAssignmentV1


@dataclass(frozen=True)
class Grant:
    tenant: str
    mission: str
    host: str
    key_id: str
    issuer: str
    assignment_digest: str
    issued: int
    expires: int
    uid: int
    gid: int

    def message(self) -> bytes:
        return b"workflo.shadow.assignment.v1\x00" + canonical_bytes(asdict(self))


@dataclass(frozen=True)
class Admission:
    """One trusted scheduler expectation with an operator-pinned Ed25519 key."""

    grant: Grant
    public_key: bytes
    state: Path

    def consume(self, job: SandboxAssignmentV1, uid: int, gid: int) -> None:
        if type(self.grant) is not Grant:
            raise PermissionError("shared admission required")
        self.validate(job, uid, gid)
        self.reserve(job)

    def validate(self, job: SandboxAssignmentV1, uid: int, gid: int) -> None:
        g = self.grant
        if (
            type(job) is not SandboxAssignmentV1
            or job.schema_version
            != SandboxAssignmentV1.model_fields["schema_version"].default
        ):
            raise ValueError("unsupported assignment")
        if any(
            not v.strip() for v in (g.tenant, g.mission, g.host, g.key_id, g.issuer)
        ):
            raise ValueError("incomplete scope")
        if any(
            type(n) is not int or not 1 <= n < 2**31 for n in (uid, gid, g.uid, g.gid)
        ) or (uid, gid) != (g.uid, g.gid):
            raise ValueError("invalid VMM credentials")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}", job.sandbox_id):
            raise ValueError("unsafe sandbox id")
        if job.network_policy.allowed_destinations or set(job.capabilities) - {
            "tests.execute",
            "evidence.submit",
        }:
            raise ValueError("shadow scope exceeded")
        if job.digest() != g.assignment_digest or job.issued_by != g.issuer:
            raise ValueError("unexpected assignment")
        if not re.fullmatch("[0-9a-f]{128}", job.signature or ""):
            raise ValueError("invalid signature encoding")
        Ed25519PublicKey.from_public_bytes(self.public_key).verify(
            bytes.fromhex(job.signature or ""), g.message()
        )

    def reserve(self, job: SandboxAssignmentV1) -> None:
        g = self.grant
        if (
            not self.state.is_absolute()
            or self.state.resolve(strict=True) != self.state
        ):
            raise ValueError("private state directory required")
        st = self.state.stat()
        if not self.state.is_dir() or st.st_uid != os.geteuid() or st.st_mode & 0o077:
            raise ValueError("insecure replay directory")
        path = self.state / "admission.sqlite"
        if path.is_symlink():
            raise ValueError("unsafe replay ledger")
        db = sqlite3.connect(path, timeout=3)
        try:
            with db:
                db.execute("PRAGMA synchronous=FULL")
                db.execute("BEGIN IMMEDIATE")
                db.execute(
                    "CREATE TABLE IF NOT EXISTS spent (assignment TEXT PRIMARY KEY, attempt TEXT UNIQUE, sandbox TEXT UNIQUE, digest TEXT UNIQUE)"
                )
                now = time.time()
                if (
                    type(g.issued) is not int
                    or type(g.expires) is not int
                    or not g.issued
                    <= datetime.fromisoformat(job.issued_at).timestamp()
                    <= now
                    < g.expires
                    <= g.issued + 300
                ):
                    raise ValueError("outside admission window")
                db.execute(
                    "INSERT INTO spent VALUES (?,?,?,?)",
                    (
                        job.assignment_id,
                        job.attempt_id,
                        job.sandbox_id,
                        g.assignment_digest,
                    ),
                )
        finally:
            db.close()
