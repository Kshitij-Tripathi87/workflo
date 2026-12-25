"""Bounded advisory DAG. No caller-supplied code, paths, model calls or credentials."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .canonical import canonical_bytes, digest_of
from .dispatch import Admission, Digest, Policy, Wire

Name = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{0,39}$")]
Kind = Literal["source-binding", "policy-binding", "review"]


class Node(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    name: Name
    kind: Kind
    runner_id: UUID
    needs: list[Name] = Field(default_factory=list, max_length=8)


class Graph(Wire):
    nodes: list[Node] = Field(min_length=1, max_length=16)

    @model_validator(mode="after")
    def acyclic(self):
        remaining = {n.name: set(n.needs) for n in self.nodes}
        if len(remaining) != len(self.nodes):
            raise ValueError("duplicate task")
        for node in self.nodes:
            if len(node.needs) != len(set(node.needs)) or (
                node.kind == "review" and not node.needs
            ):
                raise ValueError("invalid dependency list")
        done = set()
        while remaining:
            ready = {k for k, v in remaining.items() if v <= done}
            if not ready:
                raise ValueError("missing dependency or cycle")
            for key in ready:
                del remaining[key]
            done.update(ready)
        return self


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    task: Name
    kind: Kind
    runner_id: UUID
    consistent: bool = Field(strict=True)
    artifact_digest: Digest


class Ticket(Wire):
    graph_id: UUID
    graph_digest: Digest
    org_id: UUID
    project_id: UUID
    run_id: UUID
    attempt_id: UUID
    task: Node
    lease_id: UUID
    generation: int = Field(strict=True, ge=1, le=3)
    expires: int = Field(strict=True, ge=1)
    admission: Admission
    policy: Policy
    inputs: list[Observation] = Field(max_length=8)

    @model_validator(mode="after")
    def binding(self):
        if self.project_id != self.admission.project_id or self.task.needs != [
            x.task for x in self.inputs
        ]:
            raise ValueError("handoff binding mismatch")
        return self


class Completion(Wire):
    ticket_digest: Digest
    result: Observation


def ticket_message(key_id: str, ticket: Ticket) -> bytes:
    return canonical_bytes(
        ["workflo.agent.ticket.v1", key_id, ticket.model_dump(mode="json")]
    )


def evaluate(ticket: Ticket) -> Observation:
    """Pure advisory checks, re-evaluated on receipt by the coordinator."""
    spec, policy, node = ticket.admission, ticket.policy, ticket.task
    consistent = all(x.consistent for x in ticket.inputs)
    if node.kind == "source-binding":
        consistent &= spec.commit != "0" * 40 and spec.repository == policy.repository
    elif node.kind == "policy-binding":
        consistent &= (
            spec.policy_digest == digest_of(policy.model_dump(mode="json"))
            and spec.pool == policy.pool
            and spec.profile == policy.profile
        )
    return Observation(
        task=node.name,
        kind=node.kind,
        runner_id=node.runner_id,
        consistent=consistent,
        artifact_digest=digest_of([ticket.model_dump(mode="json"), consistent]),
    )
