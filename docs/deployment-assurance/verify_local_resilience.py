"""Independently verify public resilience evidence, hashes and customer receipts."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [
    str(path / "src") for path in (ROOT / "packages").iterdir() if path.is_dir()
]
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    PublicFormat,
    load_pem_public_key,
)
from sandbox_isolation.deployment_receipt import DeploymentTrust, verify_packet
from workflo_schema.contracts.assurance import DeploymentEvidence, DeploymentReceipt

FINGERPRINT = "c8b866fb30a032ae1a6164d26d2becd629fd35217a6102c695d304e383e2fcc1"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify_hashes(folder):
    actual = {
        file.relative_to(folder).as_posix(): hashlib.sha256(
            file.read_bytes()
        ).hexdigest()
        for file in sorted(folder.rglob("*"))
        if file.is_file() and file.name != "SHA256SUMS.json"
    }
    expected = json.loads((folder / "SHA256SUMS.json").read_text())
    expected = {name.replace("\\", "/"): value for name, value in expected.items()}
    require(actual == expected, "Artifact inventory or hash mismatch: " + folder.name)
    require(
        not any(file.is_symlink() for file in folder.rglob("*")),
        "Symlink in public bundle",
    )
    return len(actual)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", default="resilience03")
    parser.add_argument("--supplement", default="resilience04")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    require(
        args.run.isalnum() and args.run.startswith("resilience"),
        "Invalid run identifier",
    )
    baseline = ROOT / "docs/deployment-assurance/evidence/customer-repair905"
    baseline_count = verify_hashes(baseline)
    folder = baseline.parent / ("customer-" + args.run)
    folders = [folder]
    if args.supplement:
        require(
            args.supplement.isalnum() and args.supplement.startswith("resilience"),
            "Invalid supplement identifier",
        )
        folders.append(baseline.parent / ("customer-" + args.supplement))
    count = sum(verify_hashes(item) for item in folders)
    summary = json.loads((folder / "summary.json").read_text())
    summaries = [json.loads((item / "summary.json").read_text()) for item in folders]
    records = [item for report in summaries for item in report["scenarios"]]
    locations = {
        item["scenario"]: directory / item["scenario"]
        for directory, report in zip(folders, summaries, strict=True)
        for item in report["scenarios"]
    }
    require(len(locations) == len(records), "Duplicate successful scenario records")
    require(
        all(
            report["cloud_resources_created"] == 0
            and report["customer_key_fingerprint"] == FINGERPRINT
            for report in summaries
        ),
        "Cloud resource creation or customer identity mismatch",
    )
    if len(summaries) == 2:
        require(
            not summaries[0]["completed"]
            and len(summaries[0]["scenarios"]) == 7
            and summaries[1]["completed"]
            and {item["scenario"] for item in summaries[1]["scenarios"]}
            == {"failed-rollout"},
            "Unexpected preserved partial-campaign or targeted-rerun status",
        )
    else:
        require(summary["completed"], "Campaign incomplete")
    require(
        summary["customer_key_fingerprint"] == FINGERPRINT,
        "Customer trust anchor mismatch",
    )
    key = load_pem_public_key((baseline / "receipt-public.pem").read_bytes())
    require(
        hashlib.sha256(key.public_bytes(Encoding.Raw, PublicFormat.Raw)).hexdigest()
        == FINGERPRINT,
        "Public key fingerprint mismatch",
    )
    expected = {
        "repeat-1",
        "repeat-2",
        "repeat-3",
        "crash-after-patch",
        "crash-before-patch",
        "observer-recovery",
        "observer-cutoff",
        "failed-rollout",
    }
    require(
        {item["scenario"] for item in records} == expected,
        "Scenario set differs",
    )
    receipts = 0
    for item in records:
        require(item["status"] == "PASS", "Scenario failed")
        case = locations[item["scenario"]]
        action = json.loads((case / "final-action.json").read_text())
        require(
            action["action_id"] == item["action_id"]
            and action["phase"] == "reconciled",
            "Action binding mismatch",
        )
        if item["receipt"]["issued"]:
            evidence = DeploymentEvidence.model_validate_json(
                (case / "signing-evidence.json").read_bytes()
            )
            trust = DeploymentTrust.model_validate_json(
                (case / "trust.json").read_bytes()
            )
            packet = DeploymentReceipt.model_validate_json(
                (case / "published" / (item["action_id"] + ".json")).read_bytes()
            )
            payload = verify_packet(packet, evidence, trust, key)
            require(payload.action_id == item["action_id"], "Receipt action mismatch")
            require(
                "sha256:"
                + hashlib.sha256((case / "qa-report.json").read_bytes()).hexdigest()
                == evidence.qa_evidence.evidence.report_digest,
                "QA report digest mismatch",
            )
            receipts += 1
        else:
            require(
                item["receipt"]["evidence_http"] == 409,
                "Negative case did not fail at the explicit evidence-readiness gate",
            )
            require(
                action["decision"]["result"] == "indeterminate",
                "Unexpected negative-case result",
            )
            require(
                not list((case / "published").glob("*.json")),
                "Receipt exists for negative scenario",
            )
    require(receipts == 5, "Expected five independently verifiable success receipts")
    crash = json.loads((folder / "crash-after-patch/result.json").read_text())
    require(
        crash["patch_requests_observed"] == 1
        and crash["execution_status"] == "recovered",
        "Post-mutation recovery repeated a patch",
    )
    before = json.loads((folder / "crash-before-patch/result.json").read_text())
    require(
        before["patch_requests_observed"] == 0
        and before["execution_status"] == "unknown",
        "Pre-mutation crash was replayed",
    )
    late = json.loads((folder / "observer-cutoff/after-late-observer.json").read_text())
    require(
        late["observation"] is None
        and late["decision"]["reason"] == "observation_missing",
        "Late observer rewrote outcome",
    )
    failed = json.loads((locations["failed-rollout"] / "after.json").read_text())
    require(
        any(
            c.get("reason") == "ProgressDeadlineExceeded"
            for c in failed["status"]["conditions"]
        ),
        "No actual failed rollout",
    )
    for directory in folders:
        audit = json.loads((directory / "dispatch-facts.json").read_text())
        require(
            audit["forced_rls_project_context_verified"]
            and not audit["runtime_role"]["rolbypassrls"]
            and not audit["runtime_role"]["rolsuper"],
            "Dispatch audit bypassed tenant security",
        )
        for item in audit["dispatches"]:
            require(
                item["state"] == "done"
                and item["generation"]
                == (2 if item["scenario"].startswith("crash-") else 1),
                "Incorrect actual lease generation",
            )
        require(
            all(
                item["matches_frozen_source"]
                for item in json.loads((directory / "runtime-code.json").read_text())
            ),
            "Runtime code mismatch",
        )
        cleanup = json.loads((directory / "cleanup.json").read_text())
        require(
            cleanup["namespace_absent"]
            and cleanup["signer_token_revoked"]
            and cleanup["vault_sealed"],
            "Cleanup incomplete",
        )
        require(
            all(
                not c["running"] and c["restart_policy"] == "no"
                for c in cleanup["containers"].values()
            ),
            "Retained services not stopped",
        )
        readback = json.loads((directory / "receipt-api-readback.json").read_text())
        require(not readback["intercepted"], "Intercepted API transport")
        expected_cases = {
            item["scenario"]: item
            for item in json.loads((directory / "summary.json").read_text())[
                "scenarios"
            ]
        }
        require(
            {item["scenario"] for item in readback["checks"]} == set(expected_cases),
            "Incomplete receipt readback",
        )
        for item in readback["checks"]:
            require(
                item["persisted_decision_unchanged"]
                and item["receipt_http"]
                == (
                    200
                    if expected_cases[item["scenario"]]["receipt"]["issued"]
                    else 404
                ),
                "Incorrect API receipt qualification",
            )
    result = {
        "scenarios": 8,
        "verified_customer_receipts": receipts,
        "artifact_hashes": count,
        "preserved_baseline_hashes": baseline_count,
        "cloud_resources_created": 0,
        "original_partial_attempt_preserved": not summary["completed"],
        "production_code_changed": False,
    }
    if args.output:
        args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
