"""The Day 3 supported mission: admission consistency inspection.

This task is a deterministic profile with no model. It reads a bounded,
server-produced admission projection through the grant-aware gateway and
reconciles it with the authoritative run/attempt/policy binding. It can
only ever conclude that the *admission record* is internally consistent:
it never verifies source, executes application code, evaluates QA, proves
isolation, sets trust, or produces a receipt.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from workflo_schema.contracts.canonical import digest_of
from workflo_schema.contracts.dispatch import Admission, Policy

from workflo_worker.mission.gateway import GrantAwareGateway
from workflo_worker.mission.registry import REPORT_FORMAT, MISSION_TYPE

PROJECTION_FORMAT = "workflo.admission.v1"
PROJECTION_KEYS = {
    "format",
    "run_id",
    "project_id",
    "commit",
    "policy",
    "policy_digest",
    "attempt_id",
    "attempt_number",
    "state",
    "events",
    "receipt",
    "trust",
}
EVENT_KEYS = {"kind", "attempt_id", "digest", "occurred_at"}
KNOWN_STATES = {"ready", "leased", "stopping", "lost", "done", "failed", "cancelled"}
MAX_REPORT_BYTES = 8 * 1024

LIMITATIONS = (
    "Unsigned admission export: a party that rewrites the whole record can recompute its digests.",
    "No source checkout, application execution, QA, isolation or receipt verification.",
    "Synthetic development profile: no runner was enrolled and no guest executed.",
)

CHECK_ORDER = (
    "projection_format",
    "projection_fields",
    "scope_bound",
    "policy_valid",
    "policy_digest",
    "admission_event",
    "admission_digest",
    "attempt_binding",
    "no_unsupported_claims",
)


class MissionCheckFailed(Exception):
    def __init__(self, code: str, checks: dict, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.checks = checks
        self.detail = detail


@dataclass(frozen=True)
class AdmissionAuthority:
    """Authoritative server-side facts for one admitted run/attempt."""

    organization_id: str
    project_id: str
    run_id: str
    attempt_id: str
    attempt_number: int
    source_commit: str
    policy: dict
    policy_digest: str
    recorded_event_digest: str
    recorded_event_attempt_id: str
    recorded_event_occurred_at: str
    state: str


def build_projection(authority: AdmissionAuthority) -> dict:
    """Server-produced projection: fixed keys, no free-form content."""
    return {
        "format": PROJECTION_FORMAT,
        "run_id": authority.run_id,
        "project_id": authority.project_id,
        "commit": authority.source_commit,
        "policy": authority.policy,
        "policy_digest": authority.policy_digest,
        "attempt_id": authority.attempt_id,
        "attempt_number": authority.attempt_number,
        "state": authority.state,
        "events": [
            {
                "kind": "admitted",
                "attempt_id": authority.recorded_event_attempt_id,
                "digest": authority.recorded_event_digest,
                "occurred_at": authority.recorded_event_occurred_at,
            }
        ],
        "receipt": None,
        "trust": "unverified",
    }


def expected_admission_digest(authority: AdmissionAuthority, policy: Policy) -> str:
    request = Admission(
        schema_version="2",
        project_id=authority.project_id,
        commit=authority.source_commit,
        policy_digest=authority.policy_digest,
        profile=policy.profile,
        pool=policy.pool,
        repository=policy.repository,
    )
    if request.commit == "0" * 40:
        raise MissionCheckFailed("scope_bound", {}, "null revision")
    return digest_of(request.model_dump(mode="json"))


def evaluate(projection: object, authority: AdmissionAuthority) -> dict:
    """Reconcile the projection with authority; bounded typed report."""
    checks = {name: False for name in CHECK_ORDER}
    report: dict = {
        "format": REPORT_FORMAT,
        "mission_type": MISSION_TYPE,
        "result": "inconsistent",
        "failure_code": None,
        "run_id": authority.run_id,
        "attempt_id": authority.attempt_id,
        "attempt_number": authority.attempt_number,
        "commit": authority.source_commit,
        "policy_digest": authority.policy_digest,
        "admission_digest": None,
        "checks": checks,
        "claims": {
            "application_execution": "not assessed",
            "qa": "not evaluated",
            "trust": "unverified",
            "receipt": None,
        },
        "limitations": list(LIMITATIONS),
    }

    def fail(code: str, check: str | None = None) -> dict:
        if check:
            checks[check] = False
        report["failure_code"] = code
        return report

    if not isinstance(projection, dict):
        return fail("PROJECTION_MALFORMED", "projection_format")
    if projection.get("format") != PROJECTION_FORMAT:
        return fail("PROJECTION_FORMAT", "projection_format")
    checks["projection_format"] = True

    if set(projection) != PROJECTION_KEYS:
        return fail("PROJECTION_FIELDS", "projection_fields")
    events = projection.get("events")
    if (
        not isinstance(events, list)
        or len(events) != 1
        or not isinstance(events[0], dict)
        or set(events[0]) != EVENT_KEYS
    ):
        return fail("PROJECTION_FIELDS", "projection_fields")
    checks["projection_fields"] = True

    if (
        projection.get("run_id") != authority.run_id
        or projection.get("project_id") != authority.project_id
        or projection.get("commit") != authority.source_commit
        or projection.get("attempt_id") != authority.attempt_id
        or projection.get("attempt_number") != authority.attempt_number
        or projection.get("state") not in KNOWN_STATES
    ):
        return fail("SCOPE_MISMATCH", "scope_bound")
    checks["scope_bound"] = True

    try:
        policy = Policy.model_validate(projection.get("policy"))
    except Exception:
        return fail("POLICY_INVALID", "policy_valid")
    if policy.model_dump(mode="json") != authority.policy:
        return fail("POLICY_INVALID", "policy_valid")
    checks["policy_valid"] = True

    if digest_of(policy.model_dump(mode="json")) != projection.get("policy_digest"):
        return fail("POLICY_DIGEST_MISMATCH", "policy_digest")
    if projection.get("policy_digest") != authority.policy_digest:
        return fail("POLICY_DIGEST_MISMATCH", "policy_digest")
    checks["policy_digest"] = True

    event = events[0]
    if event.get("kind") != "admitted":
        return fail("ADMISSION_EVENT_MISSING", "admission_event")
    if event.get("attempt_id") != authority.attempt_id:
        return fail("ATTEMPT_BINDING_MISMATCH", "attempt_binding")
    checks["admission_event"] = True

    try:
        expected = expected_admission_digest(authority, policy)
    except MissionCheckFailed as exc:
        return fail("SCOPE_MISMATCH", exc.code)
    report["admission_digest"] = expected
    if event.get("digest") != expected or event.get("digest") != authority.recorded_event_digest:
        return fail("ADMISSION_DIGEST_MISMATCH", "admission_digest")
    checks["admission_digest"] = True

    if event.get("attempt_id") != authority.recorded_event_attempt_id:
        return fail("ATTEMPT_BINDING_MISMATCH", "attempt_binding")
    checks["attempt_binding"] = True

    # An admission-only record may not smuggle execution, QA, trust or
    # receipt success. The projection contract fixes these values.
    if projection.get("receipt") is not None or projection.get("trust") != "unverified":
        return fail("UNSUPPORTED_CLAIM", "no_unsupported_claims")
    checks["no_unsupported_claims"] = True

    report["result"] = "internally_consistent"
    encoded = json.dumps(report, sort_keys=True).encode()
    if len(encoded) > MAX_REPORT_BYTES:
        raise MissionCheckFailed("REPORT_TOO_LARGE", checks)
    return report


def run_admission_task(
    gateway: GrantAwareGateway,
    authority: AdmissionAuthority,
    workdir: Path,
) -> dict:
    """Read the projection through the granted tool, then reconcile it."""
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    projection_path = workdir / "admission-projection.jsonl"
    projection = build_projection(authority)
    projection_path.write_text(
        json.dumps(projection, separators=(",", ":"), sort_keys=True) + "\n"
    )
    call = gateway.call("admission.read", {"lines": 1})
    if not call.allowed:
        raise MissionCheckFailed(call.denial_code or "TOOL_DENIED", {})
    lines = call.record.get("result_summary", {}).get("lines", [])
    if len(lines) != 1:
        raise MissionCheckFailed("PROJECTION_MALFORMED", {})
    try:
        observed = json.loads(lines[0])
    except (TypeError, json.JSONDecodeError):
        raise MissionCheckFailed("PROJECTION_MALFORMED", {}) from None
    report = evaluate(observed, authority)
    if report["result"] != "internally_consistent":
        raise MissionCheckFailed(report["failure_code"] or "INCONSISTENT", report["checks"])
    return report
