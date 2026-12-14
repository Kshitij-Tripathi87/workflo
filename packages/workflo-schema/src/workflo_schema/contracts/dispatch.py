"""B: control-only messages. No source bytes, guest commands or trusted outcomes."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from workflo_schema.contracts.canonical import digest_of
from workflo_schema.results import TestCaseResult

Digest = Annotated[str, Field(pattern=r"^sha256:[a-f0-9]{64}$")]
PublicKey = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Repository = Annotated[
    str,
    Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9][A-Za-z0-9._-]{0,99}$"),
]


class Wire(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: Literal["2"]


class Policy(Wire):
    repository: Repository
    profile: Literal["python-pytest@1.0.0"]
    image: Digest
    pool: UUID
    queue_limit: int = Field(strict=True, ge=1, le=500)
    timeout_seconds: int = Field(strict=True, ge=1, le=900)


class Admission(Wire):
    project_id: UUID
    repository: Repository
    commit: str = Field(pattern=r"^[0-9a-f]{40}$")
    policy_digest: Digest
    profile: Literal["python-pytest@1.0.0"]
    pool: UUID


class Register(Wire):
    pool: UUID
    host_key: PublicKey
    capacity: int = Field(strict=True, ge=1, le=8)


class Enroll(Wire):
    token: str = Field(pattern=r"^[0-9a-f]{64}$", repr=False)
    public_key: PublicKey
    image: Digest
    profile: Literal["python-pytest@1.0.0"]


class Rotate(Wire):
    public_key: PublicKey


class Proof(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    aud: Literal["workflo-control-v2"]
    sub: str = Field(max_length=36)
    project: str = Field(max_length=36)
    method: Literal["POST", "GET"]
    path: str = Field(max_length=200)
    digest: Digest
    request_key: str = Field(max_length=96)
    jti: str = Field(pattern=r"^[0-9a-f]{32}$")
    iat: int
    exp: int


class Lease(Wire):
    lease_id: UUID
    generation: int = Field(strict=True, ge=1, le=3)
    sequence: int = Field(strict=True, ge=1, le=2147483647)


class Observation(Lease):
    kind: Literal["progress", "artifact"]
    digest: Digest


class Completion(Lease):
    qa: Literal["pass", "fail", "inconclusive"]
    # Additive development QA result fields. A value of -1 means a legacy
    # producer did not provide the field; an empty digest means unavailable.
    source_digest: str = Field(
        default="", pattern=r"^(?:|sha256:[a-f0-9]{64})$"
    )
    image_digest: str = Field(
        default="", pattern=r"^(?:|sha256:[a-f0-9]{64})$"
    )
    report_digest: str = Field(
        default="", pattern=r"^(?:|sha256:[a-f0-9]{64})$"
    )
    receipt_digest: str = Field(
        default="", pattern=r"^(?:|sha256:[a-f0-9]{64})$"
    )
    pytest_exit_code: int = Field(default=-1, strict=True, ge=-1, le=255)
    pytest_timed_out: bool = False
    total: int = Field(default=-1, strict=True, ge=-1, le=100000000)
    passed: int = Field(default=-1, strict=True, ge=-1, le=100000000)
    failed: int = Field(default=-1, strict=True, ge=-1, le=100000000)
    skipped: int = Field(default=-1, strict=True, ge=-1, le=100000000)
    duration_ms: int = Field(default=-1, strict=True, ge=-1, le=3600000)
    test_results: list[TestCaseResult] = Field(default_factory=list, max_length=250)
    test_results_truncated: bool = False


class Failure(Lease):
    reason: Literal[
        "network_interrupted", "worker_unavailable", "policy_denied", "invalid_source"
    ]


class Stop(Wire):
    lease_id: UUID
    generation: int = Field(strict=True, ge=1, le=3)
    terminated: Literal[True]
    torn_down: Literal[True]


class Assignment(Wire):
    runner_id: UUID
    project_id: UUID
    org_id: UUID
    run_id: UUID
    attempt_id: UUID
    lease_id: UUID
    generation: int
    expires_at: str
    heartbeat_seconds: Literal[15]
    nonce: str
    request: Admission
    policy: Policy
    strict_eligible: Literal[False]


ASSIGNMENT_KEY_ID_HEADER = "X-Workflo-Assignment-Key-Id"
ASSIGNMENT_SIGNATURE_HEADER = "X-Workflo-Assignment-Signature"


def assignment_signature_message(key_id: str, assignment: Assignment) -> bytes:
    """Domain-separated signature input binding key id and the exact assignment."""
    if (
        not key_id
        or len(key_id) > 64
        or not key_id.isascii()
        or not key_id[0].isalnum()
        or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-" for ch in key_id)
    ):
        raise ValueError("Invalid assignment signing key id")
    digest = digest_of(assignment.model_dump(mode="json"))
    return (
        b"WORKFLO-CONTROL-V2-ASSIGNMENT"
        + bytes([0])
        + key_id.encode("ascii")
        + bytes([0])
        + digest.encode("ascii")
    )


class Admitted(BaseModel):
    run_id: UUID
    attempt_id: UUID
    state: Literal["ADMITTED"]


class Problem(Wire):
    code: str
