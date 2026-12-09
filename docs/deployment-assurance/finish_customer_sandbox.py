"""Collect live QA-bound evidence and invoke isolated customer publisher and verifier."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import httpx

BASE = Path("/var/lib/workflo-m1-rehearsal")
EVIDENCE = BASE / "repair905-evidence"
PRIVATE = BASE / "repair905-private"
PYTHON = "/srv/workflo-m1-sandbox/venv/bin/python"
PUBLIC = BASE / "private/public.pem"


def invoke(args):
    return subprocess.run(args, capture_output=True, check=False, timeout=60)


def service(arguments, name, network_disabled=False, output_directory=None):
    args = [
        "systemd-run",
        "--quiet",
        "--wait",
        "--pipe",
        "--collect",
        "--unit=" + name,
        "-p",
        "User=m1-publisher",
        "-p",
        "NoNewPrivileges=yes",
        "-p",
        "ProtectSystem=strict",
        "-p",
        "ProtectHome=yes",
        "-p",
        "PrivateTmp=yes",
        "-p",
        "CapabilityBoundingSet=",
        "-p",
        "AmbientCapabilities=",
        "-p",
        "MemoryMax=256M",
        "-p",
        "CPUQuota=50%",
        "-p",
        "RuntimeMaxSec=45",
        "-p",
        "ProtectProc=invisible",
        "-p",
        "ReadWritePaths=" + str(output_directory or EVIDENCE / "published"),
        "-p",
        "InaccessiblePaths="
        + " ".join(
            [
                str(BASE / "customer-signer/private/bootstrap.json"),
                str(BASE / "customer-signer/private/tls-key.pem"),
                str(BASE / "customer-signer/storage"),
                str(BASE / "enterprise-private"),
                str(PRIVATE),
                "-/run/docker.sock",
                "-/var/run/docker.sock",
                "-/run/containerd/containerd.sock",
                "-/run/systemd/private",
                "-/run/dbus/system_bus_socket",
            ]
        ),
    ]
    if network_disabled:
        args.extend(["-p", "PrivateNetwork=yes"])
    else:
        args.extend(["-p", "IPAddressDeny=any", "-p", "IPAddressAllow=localhost"])
        # Docker's loopback publication is DNATed to the retained Vault bridge IP.
        # Permit that exact service address, while keeping all other egress denied.
        import ipaddress

        vault = subprocess.run(
            ["docker", "inspect", "workflo-customer-vault"],
            check=True,
            capture_output=True,
            timeout=10,
        )
        info = json.loads(vault.stdout)[0]
        for network in info["NetworkSettings"]["Networks"].values():
            address = str(ipaddress.ip_address(network["IPAddress"]))
            args.extend(["-p", "IPAddressAllow=" + address])
    return invoke(
        [*args, PYTHON, "-m", "sandbox_isolation.deployment_receipt", *arguments]
    )


def main():
    os.umask(0o077)
    session = json.loads((PRIVATE / "m1-control/session.json").read_text())
    with httpx.Client(
        base_url=session["api"],
        verify=str(PRIVATE / "m1-control/api.pem"),
        timeout=20,
        trust_env=False,
    ) as client:
        action_path = "/v2/assurance/actions/" + session["action_id"]
        action = client.get(action_path, headers=session["headers"])
        action.raise_for_status()
        body = action.json()
        if (
            body["decision"]["result"] != "consistent"
            or body["decision"]["qa"] != "verified"
        ):
            raise ValueError(
                "live action lacks independently verified QA and observation"
            )
        evidence_response = client.get(
            action_path + "/signing-evidence", headers=session["headers"]
        )
        evidence_response.raise_for_status()
    source = "/srv/workflo-m1-sandbox/repair-source"
    sys.path.insert(0, source + "/apps/control-plane")
    from sandbox_isolation.deployment_receipt import DeploymentTrust
    from workflo_schema.contracts.assurance import DeploymentEvidence, Enrollment
    from workflo_schema.contracts.canonical import canonical_bytes

    evidence = DeploymentEvidence.model_validate_json(evidence_response.content)
    enrollments = json.loads((EVIDENCE / "public-enrollments.json").read_text())
    trust = DeploymentTrust(
        project_id=evidence.request.intent.project_id,
        contract_digest=evidence.contract.digest(),
        agent=Enrollment.model_validate_json(json.dumps(enrollments["agent"])),
        observer=Enrollment.model_validate_json(json.dumps(enrollments["observer"])),
        qa_producer=Enrollment.model_validate_json(
            json.dumps(enrollments["qa_producer"])
        ),
    )
    (EVIDENCE / "live-action.json").write_text(json.dumps(body, indent=2))
    evidence_path = EVIDENCE / "signing-evidence.json"
    trust_path = EVIDENCE / "trust.json"
    report_path = EVIDENCE / "qa-report.json"
    evidence_path.write_bytes(canonical_bytes(evidence.model_dump(mode="json")))
    trust_path.write_bytes(canonical_bytes(trust.model_dump(mode="json")))
    report_path.write_bytes((PRIVATE / "m1-qa/report.json").read_bytes())
    published = EVIDENCE / "published"
    published.mkdir(mode=0o700, exist_ok=True)
    from qualify_customer_publisher import prepare_boundary

    prepare_boundary(published)
    receipt = published / (evidence.action_id + ".json")
    common = [
        "--evidence",
        str(evidence_path),
        "--trust",
        str(trust_path),
        "--public-key",
        str(PUBLIC),
        "--receipt",
        str(receipt),
        "--qa-report",
        str(report_path),
    ]
    result = service(
        ["sign", *common, "--sign-command", str(BASE / "private/sign-message")],
        "workflo-m1-customer-publish",
    )
    (EVIDENCE / "publisher.txt").write_bytes(result.stdout + result.stderr)
    if result.returncode:
        raise ValueError("isolated customer publisher rejected signing")
    verified = service(["verify", *common], "workflo-m1-offline-verify", True)
    (EVIDENCE / "offline-verify.txt").write_bytes(verified.stdout + verified.stderr)
    if verified.returncode:
        raise ValueError("network-disabled offline verification failed")
    altered = json.loads(evidence_path.read_text())
    altered["action_id"] = "act_" + "f" * 32
    wrong_evidence = EVIDENCE / "wrong-action.json"
    wrong_evidence.write_text(json.dumps(altered))
    negative = service(
        [
            "verify",
            *[
                str(wrong_evidence) if value == str(evidence_path) else value
                for value in common
            ],
        ],
        "workflo-m1-offline-tamper",
        True,
    )
    if negative.returncode == 0:
        raise ValueError("offline verifier accepted tampered action")
    results = {
        "candidate": "905b9b4a208ba747fbdab4560ef9f5f832ace8c1",
        "action_id": evidence.action_id,
        "publisher_exit": result.returncode,
        "offline_exit": verified.returncode,
        "wrong_action_exit": negative.returncode,
        "receipt_sha256": hashlib.sha256(receipt.read_bytes()).hexdigest(),
        "image_digest": evidence.request.intent.image_digest,
        "qa_report_sha256": hashlib.sha256(report_path.read_bytes()).hexdigest(),
        "customer_signer": "local Vault Transit",
    }
    (EVIDENCE / "receipt-results.json").write_text(json.dumps(results, indent=2))
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
