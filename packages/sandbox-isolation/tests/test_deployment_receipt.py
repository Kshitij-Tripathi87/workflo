from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe

import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sandbox_isolation.deployment_receipt import (
    DeploymentTrust,
    sign_packet,
    verify_packet,
)
from workflo_schema.contracts.assurance import (
    INTENT_DOMAIN,
    OBSERVATION_DOMAIN,
    QA_DOMAIN,
    DeploymentContract,
    DeploymentEvidence,
    DeploymentIntent,
    DeploymentObservation,
    DeploymentTarget,
    Enrollment,
    ImageQAEvidence,
    SignedDeploymentIntent,
    SignedDeploymentObservation,
    SignedImageQA,
    reconcile,
)
from workflo_schema.contracts.common import format_utc_ms


@pytest.fixture(params=[False, True], ids=["optional-qa", "verified-image-qa"])
def packet(request):
    agent, observer, signer = (Ed25519PrivateKey.generate() for _ in range(3))
    admitted = datetime(2026, 12, 8, 12, 0, 0, tzinfo=UTC)
    start = format_utc_ms(admitted - timedelta(seconds=1))
    end = format_utc_ms(admitted + timedelta(minutes=2))
    stamp = format_utc_ms(admitted)
    observed = format_utc_ms(admitted + timedelta(seconds=10))
    target = DeploymentTarget(cluster="demo", namespace="demo", deployment="demo", container="app", uid="uid")
    image = "sha256:" + "a" * 64
    require_qa = request.param
    producer = Ed25519PrivateKey.generate()
    contract = DeploymentContract(contract_id="demo", version=1, target=target, image_repository="registry.test/demo",
                                  allowed_digests=(image,), observer_id="observer", require_qa_evidence=require_qa,
                                  qa_producer_id="qa_producer" if require_qa else None,
                                  qa_suite_digest="sha256:" + "b" * 64 if require_qa else None)
    intent = DeploymentIntent(project_id="project", agent_id="agent", key_version=1, contract_id="demo",
                              contract_version=1, contract_digest=contract.digest(), target=target, image_digest=image,
                              issued_at=start, expires_at=end, nonce=token_urlsafe(32), idempotency_key=token_urlsafe(32))
    action_id = "act_" + "a" * 32
    observation = DeploymentObservation(project_id="project", action_id=action_id, observer_id="observer",
                                        key_version=1, target=target, resource_version="1", observed_at=observed,
                                        nonce=token_urlsafe(32), image=f"registry.test/demo@{image}", rollout_ready=True)

    def enrollment(role, key):
        return Enrollment(identity_id=role, role=role, runtime="fixture", key_version=1,
                          public_key_hex=key.public_key().public_bytes_raw().hex(), created_at=start,
                          expires_at=end, contract_ids=("demo",))

    qa = None
    if require_qa:
        proof = ImageQAEvidence(
            project_id="project", action_id=action_id, producer_id="qa_producer", key_version=1,
            contract_digest=contract.digest(), image_repository=contract.image_repository,
            image_digest=image, suite_digest=contract.qa_suite_digest, report_digest="sha256:" + "c" * 64,
            started_at=stamp, finished_at=observed,
        )
        qa = SignedImageQA(evidence=proof, signature=producer.sign(proof.signing_bytes(QA_DOMAIN)).hex())
    evidence = DeploymentEvidence(
        action_id=action_id, contract=contract,
        request=SignedDeploymentIntent(intent=intent, signature=agent.sign(intent.signing_bytes(INTENT_DOMAIN)).hex()),
        observation=SignedDeploymentObservation(
            observation=observation, signature=observer.sign(observation.signing_bytes(OBSERVATION_DOMAIN)).hex(),
        ),
        admitted_at=stamp, completed_at=stamp, received_at=observed,
        decision=reconcile(contract, intent, observation, cutoff_reached=False, qa_verified=require_qa),
        qa_evidence=qa, qa_received_at=observed if qa else None,
    )
    trust = DeploymentTrust(project_id="project", contract_digest=contract.digest(), agent=enrollment("agent", agent),
                            observer=enrollment("observer", observer),
                            qa_producer=enrollment("qa_producer", producer) if qa else None)
    return evidence, trust, signer, observed


def test_receipt_receives_real_signatures_and_rejects_tampering(packet):
    evidence, trust, signer, issued = packet
    public = signer.public_key()
    receipt = sign_packet(evidence, trust, public, signer.sign, issued_at=issued)
    assert verify_packet(receipt, evidence, trust, public).action_id == evidence.action_id
    with pytest.raises(ValueError):
        verify_packet(receipt, evidence.model_copy(update={"action_id": "foreign"}), trust, public)
    with pytest.raises(InvalidSignature):
        verify_packet(receipt, evidence, trust, Ed25519PrivateKey.generate().public_key())
    altered = receipt.model_copy(update={"signatures": (
        receipt.signatures[0].model_copy(update={"sig": "AAAAAAAA"}),)})
    with pytest.raises(InvalidSignature):
        verify_packet(altered, evidence, trust, public)
    revoked = trust.model_copy(update={"observer_revoked_at": issued})
    with pytest.raises(ValueError, match="trust policy"):
        verify_packet(receipt, evidence, revoked, public)
    if evidence.qa_evidence is not None:
        missing = evidence.model_copy(update={"qa_evidence": None, "qa_received_at": None})
        with pytest.raises(ValueError, match="corroborated"):
            sign_packet(missing, trust, public, signer.sign, issued_at=issued)
        original = evidence.qa_evidence.evidence
        wrong = original.model_copy(update={"image_digest": "sha256:" + "d" * 64})
        altered_qa = evidence.qa_evidence.model_copy(update={"evidence": wrong})
        with pytest.raises(ValueError, match="QA evidence"):
            verify_packet(receipt, evidence.model_copy(update={"qa_evidence": altered_qa}), trust, public)


def test_signing_denied_before_external_key_use_for_invalid_observer(packet):
    evidence, trust, signer, issued = packet
    signed = evidence.observation.model_copy(update={"signature": "00" * 64})

    def unavailable_key(_message):
        pytest.fail("signing command should not have been called")

    with pytest.raises(InvalidSignature):
        sign_packet(evidence.model_copy(update={"observation": signed}), trust, signer.public_key(),
                    unavailable_key, issued_at=issued)
