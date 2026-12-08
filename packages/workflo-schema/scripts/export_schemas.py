"""Export the frozen v1 contracts as language-neutral JSON Schema.

ADR-0015: `packages/workflo-schema` is the single authored contract home.
This script derives JSON Schema artifacts from the Pydantic models so the
web layer (and any other language) can validate against the same shapes
without a second authority. Generated files are committed; regenerating
must produce zero diffs in CI.

Usage:
    python packages/workflo-schema/scripts/export_schemas.py [--check]

``--check`` fails when regeneration would change committed files.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pydantic import BaseModel, TypeAdapter

from workflo_schema.contracts import (
    AgentActionEventV1,
    AgentArtifactRefV1,
    AgentCapabilityGrantV1,
    AgentExecutionRecordV1,
    AgentPlanV1,
    AgentProfileRefV1,
    AgentProfileRegistryV1,
    AgentProfileV1,
    AgenticMissionV1,
    AgentTaskV1,
    AgentToolDefinitionV1,
    DsseEnvelopeV1,
    ExecutionPolicyBundleV1,
    EvidenceArtifactV1,
    EvidenceManifestV1,
    FindingV1,
    LifecycleState,
    PatchApprovalV1,
    PatchProposalV1,
    ReceiptV5Payload,
    RunEventV1,
    RunOutcomeV1,
    RunSpecV1,
    TeardownVerificationV1,
)

from workflo_schema.contracts.assurance import (
    DeploymentContract,
    DeploymentDecision,
    DeploymentEvidence,
    DeploymentReceipt,
    Enrollment,
    QAEvidenceReference,
    SignedDeploymentIntent,
    SignedDeploymentObservation,
    SignedImageQA,
    SignedObserverHeartbeat,
)

REPO_SCHEMA_DIR = Path(__file__).resolve().parents[1] / "schemas" / "v1"

#: name -> contract; names are stable file names, do not rename casually.
EXPORTED: dict[str, type[BaseModel] | type[LifecycleState]] = {
    "deployment-contract": DeploymentContract,
    "deployment-decision": DeploymentDecision,
    "deployment-enrollment": Enrollment,
    "deployment-evidence": DeploymentEvidence,
    "deployment-intent": SignedDeploymentIntent,
    "deployment-observation": SignedDeploymentObservation,
    "deployment-observer-heartbeat": SignedObserverHeartbeat,
    "deployment-qa-evidence": QAEvidenceReference,
    "deployment-image-qa": SignedImageQA,
    "deployment-receipt": DeploymentReceipt,
    "agent-profile": AgentProfileV1,
    "agent-profile-ref": AgentProfileRefV1,
    "agent-tool-definition": AgentToolDefinitionV1,
    "agent-profile-registry": AgentProfileRegistryV1,
    "agentic-mission": AgenticMissionV1,
    "agent-task": AgentTaskV1,
    "agent-plan": AgentPlanV1,
    "agent-capability-grant": AgentCapabilityGrantV1,
    "agent-action-event": AgentActionEventV1,
    "agent-execution-record": AgentExecutionRecordV1,
    "agent-artifact-ref": AgentArtifactRefV1,
    "lifecycle-state": LifecycleState,
    "run-spec": RunSpecV1,
    "run-outcome": RunOutcomeV1,
    "run-event": RunEventV1,
    "finding": FindingV1,
    "evidence-artifact": EvidenceArtifactV1,
    "evidence-manifest": EvidenceManifestV1,
    "execution-policy-bundle": ExecutionPolicyBundleV1,
    "teardown-verification": TeardownVerificationV1,
    "receipt-v5-payload": ReceiptV5Payload,
    "dsse-envelope": DsseEnvelopeV1,
    "patch-proposal": PatchProposalV1,
    "patch-approval": PatchApprovalV1,
}


def schema_document(model: type[BaseModel] | type[LifecycleState]) -> dict:
    document = TypeAdapter(model).json_schema()
    document["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    document["$id"] = f"https://workflo.dev/schemas/v1/{model.__name__}.json"
    return document


def render(model: type[BaseModel] | type[LifecycleState]) -> str:
    return json.dumps(schema_document(model), indent=2, sort_keys=True) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="fail if regeneration would change the committed schemas",
    )
    args = parser.parse_args()

    if not args.check:
        REPO_SCHEMA_DIR.mkdir(parents=True, exist_ok=True)
    changed: list[str] = []

    for name, model in EXPORTED.items():
        path = REPO_SCHEMA_DIR / f"{name}.schema.json"
        rendered = render(model)
        if path.exists() and path.read_text(encoding="utf-8") == rendered:
            continue
        changed.append(path.name)
        if not args.check:
            path.write_text(rendered, encoding="utf-8")
            print(f"wrote {path.name}")
        else:
            print(f"DRIFT: {path.name} does not match regeneration")

    if args.check:
        if changed:
            print(f"{len(changed)} schema file(s) are stale; re-run export_schemas.py")
            return 1
        print(f"ok: {len(EXPORTED)} schemas up to date")
        return 0

    if not changed:
        print(f"ok: {len(EXPORTED)} schemas already up to date")
    return 0


if __name__ == "__main__":
    sys.exit(main())
