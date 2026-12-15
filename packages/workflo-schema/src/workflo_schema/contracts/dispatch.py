"""B: control-only messages. No source bytes, guest commands or trusted outcomes."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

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
    # The development executor's SandboxSpec enforces a 10 second minimum.
    # Reject shorter policy values at admission so execution cannot silently
    # outlive the timeout the control plane authorized.
    timeout_seconds: int = Field(strict=True, ge=10, le=900)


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
    source_digest: str = Field(default="", pattern=r"^(?:|sha256:[a-f0-9]{64})$")
    image_digest: str = Field(default="", pattern=r"^(?:|sha256:[a-f0-9]{64})$")
    report_digest: str = Field(default="", pattern=r"^(?:|sha256:[a-f0-9]{64})$")
    receipt_digest: str = Field(default="", pattern=r"^(?:|sha256:[a-f0-9]{64})$")
    pytest_exit_code: int = Field(default=-1, strict=True, ge=-1, le=255)
    pytest_timed_out: bool = False
    total: int = Field(default=-1, strict=True, ge=-1, le=100000000)
    passed: int = Field(default=-1, strict=True, ge=-1, le=100000000)
    failed: int = Field(default=-1, strict=True, ge=-1, le=100000000)
    skipped: int = Field(default=-1, strict=True, ge=-1, le=100000000)
    duration_ms: int = Field(default=-1, strict=True, ge=-1, le=3600000)
    test_results: list[TestCaseResult] = Field(default_factory=list, max_length=250)
    test_results_truncated: bool = False

    @model_validator(mode="after")
    def require_evidence_backed_qa_pass(self):
        """A pass must be supported by a complete, internally consistent pytest result."""
        if self.qa != "pass":
            return self

        if self.pytest_exit_code != 0 or self.pytest_timed_out:
            raise ValueError("QA pass requires pytest exit code 0 and no timeout")
        if (
            self.total <= 0
            or self.passed <= 0
            or self.failed != 0
            or self.skipped < 0
            or self.total != self.passed + self.failed + self.skipped
        ):
            raise ValueError(
                "QA pass requires non-empty, internally consistent test counts"
            )
        if self.duration_ms < 0:
            raise ValueError("QA pass requires a measured pytest duration")
        if not all(
            (
                self.source_digest,
                self.image_digest,
                self.report_digest,
                self.receipt_digest,
            )
        ):
            raise ValueError(
                "QA pass requires source, image, report and receipt digests"
            )

        expected_case_count = min(self.total, 250)
        if len(self.test_results) != expected_case_count:
            raise ValueError("QA pass requires the bounded per-test outcomes")
        if self.test_results_truncated != (self.total > 250):
            raise ValueError(
                "QA pass test-result truncation marker does not match total count"
            )

        observed = {
            "passed": sum(item.status == "passed" for item in self.test_results),
            "failed": sum(
                item.status in {"failed", "error"} for item in self.test_results
            ),
            "skipped": sum(item.status == "skipped" for item in self.test_results),
        }
        expected = {
            "passed": self.passed,
            "failed": self.failed,
            "skipped": self.skipped,
        }
        if self.total <= 250 and observed != expected:
            raise ValueError("QA pass per-test outcomes do not match aggregate counts")
        if self.total > 250 and any(observed[key] > expected[key] for key in observed):
            raise ValueError("QA pass per-test outcomes exceed aggregate counts")
        return self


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
        or any(
            ch
            not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-"
            for ch in key_id
        )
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
