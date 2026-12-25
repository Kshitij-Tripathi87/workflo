"""One-use, supervisor-mediated local handoff to a read-only evidence reviewer.

The coordinator retains the MAC key. Neither task gets a credential or a
filesystem path. This is a single-process trust boundary, not remote identity.
"""
import hashlib
import hmac
import json
import secrets
import threading
import time
from dataclasses import asdict, dataclass

from workflo_schema.contracts.canonical import canonical_bytes, digest_of
from .admission_consistency import CHECK_ORDER, REPORT_FORMAT, MISSION_TYPE

PROFILE = {
    "profile_id": "evidence-reviewer", "version": "1.0.0",
    "task": "review-admission", "tools": [], "inference": False,
    "max_bytes": 16384,
}


@dataclass(frozen=True)
class ReviewScope:
    organization: str
    project: str
    run: str
    attempt: str
    mission: str
    commit: str
    policy: str
    admission: str
    plan: str
    registry: str
    producer: str
    evidence: str


class ReviewChannel:
    def __init__(self, scope: ReviewScope):
        self.scope = scope
        self._key = secrets.token_bytes(32)
        self._expires = time.monotonic() + 30
        self._lock = threading.Lock()
        self._used = False

    def issue(self) -> bytes:
        message = canonical_bytes({
            "purpose": "workflo.admission.review.v1", "scope": asdict(self.scope),
            "sender": "admission-inspector", "recipient": digest_of(PROFILE),
        })
        return hmac.digest(self._key, message, "sha256")

    def deliver(self, ticket: bytes, scope: ReviewScope, artifact: bytes) -> str:
        with self._lock:
            if (self._used or time.monotonic() >= self._expires or scope != self.scope
                    or not hmac.compare_digest(ticket, self.issue())):
                raise ValueError("handoff rejected")
            self._used = True
        return review_admission(scope, artifact)


def review_admission(scope: ReviewScope, artifact: bytes) -> str:
    """Check the published inspector output against the admitted scope."""
    if (len(artifact) > PROFILE["max_bytes"]
            or "sha256:" + hashlib.sha256(artifact).hexdigest() != scope.evidence):
        raise ValueError("artifact mismatch")
    data = json.loads(artifact)
    report = data.get("report") if isinstance(data, dict) else None
    if not isinstance(report, dict) or data != {
        "format": "workflo.mission_evidence.v1", "classification": "DEVELOPMENT_ONLY",
        "mission_id": scope.mission, "plan_digest": scope.plan,
        "registry_digest": scope.registry, "profile_digest": scope.producer, "report": report,
    }:
        raise ValueError("invalid envelope")
    expected = {
        "format": REPORT_FORMAT, "mission_type": MISSION_TYPE,
        "result": "internally_consistent", "failure_code": None,
        "run_id": scope.run, "attempt_id": scope.attempt, "commit": scope.commit,
        "policy_digest": scope.policy, "admission_digest": scope.admission,
        "claims": {"application_execution": "not assessed", "qa": "not evaluated",
                   "trust": "unverified", "receipt": None},
        "checks": dict.fromkeys(CHECK_ORDER, True),
    }
    if any(k not in report or canonical_bytes(report[k]) != canonical_bytes(v)
           for k, v in expected.items()):
        raise ValueError("inconsistent assessment")
    return digest_of({"scope": asdict(scope), "reviewer": PROFILE, "result": "consistent"})
