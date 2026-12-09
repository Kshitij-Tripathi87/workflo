"""Produce deployment QA evidence on a dedicated, trusted image-test host."""
import argparse
import json
import os
import shutil
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key
from workflo_schema.contracts.assurance import (
    QA_DOMAIN,
    QA_PATH,
    DeploymentContract,
    DeploymentIntent,
    ImageQAEvidence,
    SignedImageQA,
    admitted,
)
from workflo_schema.contracts.canonical import sha256_digest
from workflo_schema.contracts.common import format_utc_ms
from workflo_schema.m1_files import publish_once, read_regular

MANIFEST_TYPES = {
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
}


def docker(*args: str, timeout: int = 30) -> bytes:
    return subprocess.run(["docker", *args], check=True, timeout=timeout, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL).stdout


def image_config_digest(raw: bytes, expected_digest: str) -> str:
    # Some CLI versions append one display newline to the registry bytes.
    if expected_digest not in {sha256_digest(raw), sha256_digest(raw.removesuffix(b"\n"))}:
        raise ValueError("registry manifest digest differs from the admitted image")
    manifest = json.loads(raw)
    if manifest["mediaType"] not in MANIFEST_TYPES or "manifests" in manifest or manifest.get("schemaVersion") != 2:
        raise ValueError("QA requires a single-platform image manifest")
    return manifest["config"]["digest"]


def engine_image_identity(inspected: dict, image: str, manifest_digest: str, config_digest: str) -> str:
    """Accept Docker's classic config ID or its containerd manifest ID."""
    canonical = image.removeprefix("docker.io/")
    references = {value.removeprefix("docker.io/") for value in inspected.get("RepoDigests", [])}
    engine_id = inspected["Id"]
    if canonical not in references or engine_id not in {manifest_digest, config_digest}:
        raise ValueError("image engine resolved a different manifest or config")
    return engine_id


def run_suite(image: str, digest: str, suite_path: Path, suite_digest: str) -> bytes:
    suite = read_regular(suite_path, 1024 * 1024)
    if sha256_digest(suite) != suite_digest:
        raise ValueError("independent suite differs from the approved digest")
    config_digest = image_config_digest(
        docker("buildx", "imagetools", "inspect", "--raw", image), digest,
    )
    docker("pull", image, timeout=120)
    inspected = json.loads(docker("image", "inspect", "--format", "{{json .}}", image))
    engine_id = engine_image_identity(inspected, image, digest, config_digest)
    if inspected["Config"].get("Volumes"):
        raise ValueError("QA images may not request anonymous writable volumes")
    container = docker(
        "create", "--pull", "never", "--network", "none", "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges", "--memory", "512m", "--cpus", "1",
        "--pids-limit", "128", "--read-only", "--tmpfs", "/tmp:rw,nosuid,nodev,size=64m",
        "--log-driver", "none", engine_id,
    ).decode("ascii").strip()
    try:
        docker("start", container)
        with tempfile.TemporaryDirectory(prefix="workflo-image-qa-") as tmp:
            executable = Path(tmp) / suite_path.name
            executable.write_bytes(suite)
            executable.chmod(0o500)
            result = subprocess.run([str(executable), container], cwd=tmp, check=True, timeout=60,
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        state = json.loads(docker("container", "inspect", "--format", "{{json .}}", container))
        if state["Image"] != engine_id or not state["State"]["Running"] or state["RestartCount"] != 0:
            raise ValueError("independent QA did not finish against the pinned running image")
        if not 0 < len(result.stdout) <= 1024 * 1024:
            raise ValueError("QA suite must return a bounded nonempty report")
        return result.stdout
    finally:
        docker("rm", "-f", container)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("contract", "intent", "suite", "key", "report", "packet"):
        parser.add_argument(f"--{option}", required=True, type=Path)
    parser.add_argument("--action-id", required=True)
    parser.add_argument("--key-version", type=int, required=True)
    parser.add_argument("--control-plane", required=True)
    args = parser.parse_args()
    try:
        if os.name != "posix" or shutil.which("docker") is None:
            raise ValueError("an authorized Linux image-test host is required")
        url = urlsplit(args.control_plane)
        if (url.scheme != "https" or not url.hostname or url.username or url.password
                or url.path not in {"", "/"} or url.query or url.fragment):
            raise ValueError("expected the HTTPS control-plane origin")
        contract = DeploymentContract.model_validate_json(read_regular(args.contract, 65536))
        intent = DeploymentIntent.model_validate_json(read_regular(args.intent, 65536))
        if not admitted(intent, contract) or contract.qa_producer_id is None or contract.qa_suite_digest is None:
            raise ValueError("intent or independent QA producer is outside the approved contract")
        began = format_utc_ms(datetime.now(UTC))
        report = run_suite(f"{contract.image_repository}@{intent.image_digest}", intent.image_digest,
                           args.suite, contract.qa_suite_digest)
        finished = format_utc_ms(datetime.now(UTC))
        # Load the producer key only after the test container has been removed.
        key = load_pem_private_key(read_regular(args.key, 16384), password=None)
        if not isinstance(key, Ed25519PrivateKey):
            raise TypeError("expected the independent Ed25519 QA producer key")
        evidence = ImageQAEvidence(
            project_id=intent.project_id, action_id=args.action_id, producer_id=contract.qa_producer_id,
            key_version=args.key_version, contract_digest=contract.digest(), image_repository=contract.image_repository,
            image_digest=intent.image_digest, suite_digest=contract.qa_suite_digest, report_digest=sha256_digest(report),
            started_at=began, finished_at=finished,
        )
        packet = SignedImageQA(evidence=evidence, signature=key.sign(evidence.signing_bytes(QA_DOMAIN)).hex())
        publish_once(args.report, report)
        publish_once(args.packet, packet.model_dump_json().encode("utf-8"))
        with httpx.Client(base_url=args.control_plane, timeout=10, trust_env=False) as client:
            response = client.post(QA_PATH, json=packet.model_dump(mode="json"))
            response.raise_for_status()
    except (OSError, TypeError, ValueError, KeyError, subprocess.SubprocessError, httpx.HTTPError):
        print("Image QA failed or could not be recorded.")
        return 1
    print(f"Recorded independent QA for {args.action_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
