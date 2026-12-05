"""Strict evidence publication with synthetic observer and receipt keys."""

from base64 import b64encode
import json

import httpx
import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from app.core.config import settings
from app.main import create_app
from app.services.m1_runner_claims import CLAIM_PATH
from app.services.m1_trust import M1Trust, hash_bytes
from sandbox_isolation.m1_signer import publish_run
from test_m1_admission_postgres import COMMIT, REPOSITORY, keyed
from test_m1_runner_claims_postgres import configure, mock_github, runner_update, signed_claim
from test_v2_authorization_postgres import POSTGRES_URL, bearer, postgres_api, strict_admission_authority
from workflo_schema.contracts.common import utc_now_ms
from workflo_schema.contracts.m1_evidence import ATTESTATION_DOMAIN, IndependentKVMObservation, SignedKVMObservation, WorkerEvidence
from workflo_schema.contracts.receipt import TeardownCheckId


pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not POSTGRES_URL, reason="requires PostgreSQL runtime database")]


def make_worker(assignment):
    now = utc_now_ms()
    digest = "sha256:" + "a" * 64
    workload = {"format": "m1-pinned-pytest-v1", "exit_code": 1,
                "source": {"format": "git-pack-sha1-v1", "commit": COMMIT, "artifact_digest": digest,
                           "artifact_bytes": 512, "profile": "python-pytest", "version": "1.0.0"},
                "output": {"digest": digest, "size": 1024}, "junit": {"digest": digest, "size": 128}}
    from workflo_schema.contracts.canonical import canonical_bytes

    data = canonical_bytes(workload)
    return WorkerEvidence.model_validate_json(canonical_bytes({
        "organization_id": assignment["policy_bundle"]["organization_id"], "project_id": assignment["project_id"],
        "run_id": assignment["run_id"], "attempt_id": assignment["attempt_id"], "sandbox_id": assignment["sandbox_id"],
        "runner_id": assignment["runner_id"], "policy_digest": assignment["policy_digest"], "image_digest": assignment["image_digest"],
        "repository": REPOSITORY, "commit": COMMIT, "kernel_digest": digest, "rootfs_digest": digest,
        "started_at": now, "completed_at": now, "capability_digest": digest,
        "guest": {"schema_version": "1", "attempt_id": assignment["attempt_id"], "sandbox_id": assignment["sandbox_id"],
                  "capability_digest": digest, "policy_digest": assignment["policy_digest"], "built_at": now,
                  "artifacts": [{"artifact_type": "workload_result", "sha256": hash_bytes(data), "size_bytes": len(data)}],
                  "workload_result": workload},
        "worker_teardown": {"verification_id": "fixture-worker-teardown", "outcome": "verified_clean", "observed_at": now,
                           "verifier": {"component": "host_worker", "instance_id": "fixture-worker", "version": "1"},
                           "checks": [{"check_id": check.value, "passed": True} for check in TeardownCheckId]},
    }))


async def test_worker_bundle_and_independent_receipt_publication(postgres_api, tmp_path, monkeypatch):
    base, _ = postgres_api
    config, assignment_file, _, _, accounts = await configure(base, tmp_path, tenants=2)
    (_, token, request, runner, runner_key), (_, foreign, _, _, _) = accounts
    trust = M1Trust(str(config), str(assignment_file), mock_github({"calls": 0}))
    transport = httpx.ASGITransport(app=create_app(m1_trust=trust))
    async with httpx.AsyncClient(transport=transport, base_url="https://m1.test") as client:
        assert (await client.post(CLAIM_PATH, headers=signed_claim(runner, runner_key))).status_code == 204
        admitted = await client.post("/v2/runs", headers=keyed(token), json=request)
        assert admitted.status_code == 201
        envelope = (await client.post(CLAIM_PATH, headers=signed_claim(runner, runner_key))).json()
        worker = make_worker(envelope["assignment"])
        base_path = f"/v2/runs/{worker.run_id}"
        attempt_path = f"/v2/attempts/{worker.attempt_id}"
        lease = {"fencing_token": envelope["lease"]["fencing_token"], "sequence": 1}
        assert (await runner_update(client, runner, runner_key, f"{attempt_path}/heartbeat", lease)).status_code == 200
        report = {"status": "reported", "qa_verdict": "fail", "evidence_digest": worker.guest.digest(),
                  "teardown": worker.worker_teardown.model_dump(mode="json"), "evidence": worker.model_dump(mode="json")}
        cross = {**report, "evidence": {**report["evidence"], "project_id": "different-project"}}
        complete = {**lease, "sequence": 2}
        result = await runner_update(client, runner, runner_key, f"{attempt_path}/complete", {**complete, "result": cross})
        assert result.status_code == 422 and result.json()["error"]["code"] == "EVIDENCE_INVALID"
        assert (await runner_update(client, runner, runner_key, f"{attempt_path}/complete", {**complete, "result": report})).status_code == 200
        exported = await client.get(f"{base_path}/evidence/worker-bundle", headers=bearer(token))
        assert exported.content == worker.canonical()
        assert (await client.get(f"{base_path}/evidence/worker-bundle", headers=bearer(foreign))).status_code == 404
        assert (await client.get(f"{base_path}/receipt", headers=bearer(token))).status_code == 404

        observer, signer = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
        observer_pem, signer_pem = tmp_path / "observer.pem", tmp_path / "receipt-public.pem"
        for private, pem in ((observer, observer_pem), (signer, signer_pem)):
            pem.write_bytes(private.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo))
        monkeypatch.setattr(settings, "m1_receipt_publication_dir", str(tmp_path))
        monkeypatch.setattr(settings, "m1_receipt_public_key_path", str(signer_pem))
        monkeypatch.setattr(settings, "m1_evidence_observer_key_path", str(observer_pem))
        observer_dir, worker_dir = tmp_path / "observations", tmp_path / "worker"
        observer_dir.mkdir()
        worker_dir.mkdir()
        worker_file, observation_file = (path / f"{worker.run_id}.json" for path in (worker_dir, observer_dir))
        worker_file.write_bytes(exported.content)
        teardown = worker.worker_teardown.model_copy(update={"verifier": worker.worker_teardown.verifier.model_copy(
            update={"instance_id": "fixture-independent-observer"},
        )})
        observation = IndependentKVMObservation(
            worker_digest=worker.digest(), runner_id=runner, runtime="microvm",
            firecracker_digest=worker.kernel_digest, jailer_digest=worker.rootfs_digest,
            kvm_verified=True, jailer_verified=True, source_verified=True, guest_identity_verified=True,
            egress_denied=True, resource_limits_verified=True, teardown=teardown,
        )
        attestation = SignedKVMObservation(
            observation=observation, key_id=hash_bytes(observer.public_key().public_bytes_raw()),
            signature=b64encode(observer.sign(ATTESTATION_DOMAIN + observation.canonical())).decode(),
        )
        signing_calls = []

        def sign(message):
            signing_calls.append(True)
            return signer.sign(message)

        def publish():
            publish_run(worker_file, observation_file, tmp_path, runner_id=runner, observer_key=observer.public_key(),
                        signer_key=signer.public_key(), provider="kms", sign=sign)

        observation_file.write_bytes(attestation.model_copy(update={"signature": b64encode(bytes(64)).decode()}).canonical())
        with pytest.raises(InvalidSignature):
            publish()
        assert not signing_calls
        observation_file.write_bytes(attestation.canonical())
        publish()
        publish()
        assert len(signing_calls) == 1
        receipt = await client.get(f"{base_path}/receipt", headers=bearer(token))
        publication = await client.get(f"{base_path}/evidence/bundle", headers=bearer(token))
        assert receipt.status_code == publication.status_code == 200
        assert (await client.get(f"{base_path}/evidence/bundle", headers=bearer(foreign))).status_code == 404
        assert (await client.get(base_path, headers=bearer(token))).json()["outcome"]["qa_verdict"] == "fail"
        output = tmp_path / f"{worker.run_id}.evidence.json"
        assert publication.content == output.read_bytes()
        tampered = json.loads(publication.content)
        tampered["worker"]["guest"]["workload_result"]["exit_code"] = 0
        output.write_text(json.dumps(tampered), encoding="utf-8")
        assert (await client.get(f"{base_path}/receipt", headers=bearer(token))).status_code == 503
        output.write_bytes(publication.content)
