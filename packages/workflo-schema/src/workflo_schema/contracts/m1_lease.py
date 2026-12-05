"""Wire payloads for the signed M1 runner handoff."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from workflo_schema.contracts.common import CanonicalTimestamp, DigestString
from workflo_schema.contracts.events import ProducerComponent
from workflo_schema.contracts.m1_evidence import WorkerEvidence
from workflo_schema.contracts.receipt import TeardownVerificationV1


CLAIM_PATH = "/v2/runner/claims"
CLAIM_AUDIENCE = "workflo-m1-claims"
ASSIGNMENT_CONTEXT = b"workflo-m1-runner-assignment-v1\0"


class LeaseWireModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class WorkerHeartbeat(LeaseWireModel):
    fencing_token: Annotated[int, Field(ge=1, le=2**31 - 1)]
    sequence: Annotated[int, Field(ge=1, le=2**31 - 1)]


class WorkerCompletion(LeaseWireModel):
    status: Literal["reported", "blocked", "execution_failed"]
    qa_verdict: Literal["pass", "fail", "inconclusive", "not_run"] = "not_run"
    evidence_digest: DigestString | None = None
    teardown: TeardownVerificationV1 | None = None
    evidence: WorkerEvidence | None = None

    @model_validator(mode="after")
    def require_report_evidence(self):
        if self.status == "reported" and (self.evidence_digest is None or self.teardown is None):
            raise ValueError("a worker result requires evidence and a teardown report")
        if self.status != "reported" and self.qa_verdict != "not_run":
            raise ValueError("an execution failure cannot carry a QA verdict")
        if self.teardown is not None and self.teardown.verifier.component is not ProducerComponent.HOST_WORKER:
            raise ValueError("teardown observations must come from the host worker")
        if self.evidence is not None:
            redacted = self.teardown.model_copy(update={"checks": tuple(
                check.model_copy(update={"detail": None}) for check in self.teardown.checks
            )}) if self.teardown is not None else None
            if (self.status != "reported" or self.evidence.guest.digest() != self.evidence_digest
                or self.evidence.worker_teardown != redacted or self.evidence.guest.workload_result.qa_verdict != self.qa_verdict):
                raise ValueError("evidence conflicts with the worker report")
        return self


class WorkerCompletionRequest(WorkerHeartbeat):
    result: WorkerCompletion


class RunnerLease(LeaseWireModel):
    fencing_token: Annotated[int, Field(ge=1, le=2**31 - 1)]
    lease_expires_at: CanonicalTimestamp
