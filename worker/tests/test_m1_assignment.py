import asyncio
from base64 import urlsafe_b64encode
from copy import deepcopy
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from threading import Event
from types import SimpleNamespace

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from workflo_schema.contracts import ExecutionPolicyBundleV1, PolicyComponentId, PolicyComponentV1
from workflo_schema.contracts.canonical import canonical_bytes
from workflo_schema.contracts.m1_lease import ASSIGNMENT_CONTEXT, WorkerCompletion
from workflo_worker_host.m1_assignment import ClaimVerificationError, LocalGuestImage, verify_claim
from workflo_worker_host.m1_runner import FirecrackerM1Executor, LeaseLost, M1RunnerClient, M1Worker, RunnerRequestError
from workflo_worker_host.manager import ProvisionError, SandboxManager, SandboxState


def stamp(value):
    return value.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def fixture_claim(commit="1234567890abcdef1234567890abcdef12345678", image_digest="sha256:" + "a" * 64):
    now = datetime.now(timezone.utc)
    resources = {"vcpu": 2, "memory_mib": 2048, "disk_mib": 4096, "timeout_seconds": 100}
    policy_parts = {PolicyComponentId.RESOURCE: resources,
                    PolicyComponentId.NETWORK: {"default": "deny", "allowed_destinations": []},
                    PolicyComponentId.MODEL: {"mode": "disabled"}}
    bundle = ExecutionPolicyBundleV1(bundle_id="m1-fixture", organization_id="fixture-org", version="1",
        created_by={"user_id": "fixture-owner", "organization_id": "fixture-org"}, created_at=stamp(now),
        components=tuple(PolicyComponentV1.build(component=item, version="1", authority="fixture",
                                                payload=policy_parts.get(item, {})) for item in PolicyComponentId))
    lease = {"fencing_token": 1, "lease_expires_at": stamp(now + timedelta(seconds=90))}
    body = {"assignment_version": "m1-claim-v1", "run_id": "run_" + "1" * 32,
            "attempt_id": "att_" + "2" * 32, "sandbox_id": "sbx_" + "3" * 32,
            "project_id": "fixture-project", "runner_id": "fixture-runner",
            "source": {"provider": "github", "repository": "example-org/fixture",
                       "clone_url": "https://github.com/example-org/fixture", "object_format": "sha1",
                       "commit": commit},
            "profile": {"id": "python-pytest", "version": "1.0.0"},
            "image_digest": image_digest, "policy_digest": bundle.digest(),
            "policy_bundle": bundle.model_dump(mode="json"), "resources": resources,
            "lease": lease, "issued_at": stamp(now)}
    signer = Ed25519PrivateKey.generate()
    signature = signer.sign(ASSIGNMENT_CONTEXT + canonical_bytes(body))
    key_id = "sha256:" + sha256(signer.public_key().public_bytes_raw()).hexdigest()
    return {"assignment": body, "lease": dict(lease), "signature": {"algorithm": "Ed25519", "key_id": key_id,
            "value": urlsafe_b64encode(signature).rstrip(b"=").decode()}}, {key_id: signer.public_key()}


def verify(envelope, keys, **overrides):
    return verify_claim(envelope, trusted_keys=keys, **{"project_id": "fixture-project",
                        "runner_id": "fixture-runner", **overrides})


def test_signed_claim_binding_and_point_of_use_verification(make_assignment, make_pinned, make_capabilities, monkeypatch):
    envelope, keys = fixture_claim()
    claim = verify(envelope, keys)
    image = LocalGuestImage(claim.assignment.image_digest, make_assignment().guest_image)
    binding = claim.bind_local_artifacts(image)
    assert binding.permits(binding.assignment)
    monkeypatch.setattr("workflo_worker_host.manager.check_eligibility", lambda *args: [])
    manager = SandboxManager(client=object(), pinned=make_pinned(), capabilities=make_capabilities(),
                             assignment_verifier=binding.permits)
    altered = binding.assignment.model_copy(update={"sandbox_id": "different-sandbox"})
    with pytest.raises(ProvisionError, match="local artifact binding"):
        manager.provision_sandbox(altered)
    # Signature checks pass, but the real manager still requires its host transports.
    with pytest.raises(ProvisionError, match="no guest transport"):
        manager.provision_sandbox(binding.assignment)
    with pytest.raises(ClaimVerificationError, match="image"):
        claim.bind_local_artifacts(LocalGuestImage("sha256:" + "b" * 64, image.guest_image))


def test_claim_rejects_tampering_and_expiry():
    envelope, keys = fixture_claim()
    changed = deepcopy(envelope)
    changed["assignment"]["resources"]["vcpu"] += 1
    with pytest.raises(ClaimVerificationError):
        verify(changed, keys)
    changed = deepcopy(envelope)
    changed["lease"]["fencing_token"] = 42
    with pytest.raises(ClaimVerificationError):
        verify(changed, keys)
    with pytest.raises(ClaimVerificationError):
        verify(envelope, keys, project_id="other-project")
    with pytest.raises(ClaimVerificationError):
        verify(envelope, {}, runner_id="fixture-runner")
    with pytest.raises(ClaimVerificationError, match="lease window"):
        verify(envelope, keys, now=datetime.now(timezone.utc) + timedelta(minutes=3))


def test_firecracker_consumer_tears_down_before_reporting(make_assignment):
    envelope, keys = fixture_claim()
    claim = verify(envelope, keys)
    image = LocalGuestImage(claim.assignment.image_digest, make_assignment().guest_image)
    events = []

    def factory(verifier, stop):
        def provision(assignment, *, source):
            assert verifier(assignment) and not stop()
            assert source == "fixture-source"
            events.append("provision")
            return SimpleNamespace(state=SandboxState.READY, last_teardown=None)

        def destroy(handle):
            events.append("teardown")

        return SimpleNamespace(provision_sandbox=provision, destroy_sandbox=destroy)

    def guest_error(manager, handle, signed, stop):
        events.append("workload")
        raise RuntimeError("fixture workload error")

    adapter = SimpleNamespace(stage=lambda claim: nullcontext("fixture-source"), collect=guest_error)
    executor = FirecrackerM1Executor({image.image_digest: image}, factory, adapter)
    assert executor(claim, lambda: False).status == "execution_failed"
    assert events == ["provision", "workload", "teardown"]


@pytest.mark.parametrize("renewal", ["accepted", "rejected", "late"])
def test_worker_heartbeat_controls_execution_and_completion(renewal, monkeypatch):
    envelope, keys = fixture_claim()
    runner_key = Ed25519PrivateKey.generate()
    events = []
    renewed = Event()
    stopped = Event()
    expired = Event()
    monkeypatch.setattr("workflo_worker_host.m1_runner.monotonic", lambda: 1000 if expired.is_set() else 0)

    def request_handler(request):
        assert request.headers["Authorization"].startswith("Runner ")
        if request.url.path.endswith("/claims"):
            events.append("claim")
            return httpx.Response(200, json=envelope)
        body = json.loads(request.content)
        if request.url.path.endswith("/heartbeat"):
            events.append(f"heartbeat-{body['sequence']}")
            if body["sequence"] == 2:
                if renewal == "rejected":
                    return httpx.Response(409)
                if renewal == "late":
                    expired.set()
                    return httpx.Response(200, json={**envelope["lease"], "cancel_requested": False})
                renewed.set()
            return httpx.Response(200, json={**envelope["lease"], "cancel_requested": False})
        assert request.url.path.endswith("/complete")
        events.append("complete")
        assert body["sequence"] >= 3
        assert body["result"]["status"] == "blocked"
        return httpx.Response(200, json={"completion_status": "recorded"})

    def execute(claim, should_stop):
        assert events[:2] == ["claim", "heartbeat-1"]
        for _ in range(200):
            if should_stop():
                stopped.set()
                return WorkerCompletion(status="execution_failed")
            if renewed.wait(0.01):
                return WorkerCompletion(status="blocked")
        raise AssertionError("heartbeat did not update the executor")

    async def scenario():
        client = M1RunnerClient("https://control.example", "fixture-runner", runner_key,
                                transport=httpx.MockTransport(request_handler))
        try:
            worker = M1Worker(client, project_id="fixture-project", assignment_keys=keys,
                              execute=execute, heartbeat_seconds=0.02)
            if renewal == "accepted":
                assert await worker.run_once() == {"completion_status": "recorded"}
                assert "heartbeat-2" in events
            else:
                error = LeaseLost if renewal == "late" else RunnerRequestError
                with pytest.raises(error):
                    await worker.run_once()
                assert stopped.is_set() and "complete" not in events
        finally:
            await client.aclose()

    asyncio.run(scenario())
