"""M1 signer trust tests independent of PostgreSQL and real-host qualification.

All observations and keys are synthetic. These checks prove cryptographic and
binding behavior, not that a real observer collected host evidence.
"""
from base64 import b64decode, b64encode

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

from sandbox_isolation.m1_signer import publish_run, verify_observation
from workflo_schema.contracts import canonical_bytes, sha256_digest
from workflo_schema.contracts.m1_evidence import (
    ATTESTATION_DOMAIN, IndependentKVMObservation, SignedKVMObservation, WorkerEvidence,
)
from workflo_schema.contracts.receipt import DsseEnvelopeV1, TeardownCheckId, decode_dsse_payload


@pytest.fixture
def bundle():
    digest = 'sha256:' + 'a' * 64
    stamp = '2026-12-08T00:00:00.000Z'
    attempt, sandbox = 'att_' + '1' * 32, 'sbx_' + '2' * 32
    result = {'format': 'm1-pinned-pytest-v1', 'exit_code': 1,
              'source': {'format': 'git-pack-sha1-v1', 'commit': 'a' * 40,
                         'artifact_digest': digest, 'artifact_bytes': 512,
                         'profile': 'python-pytest', 'version': '1.0.0'},
              'output': {'digest': digest, 'size': 100},
              'junit': {'digest': digest, 'size': 100}}
    teardown = {'verification_id': 'fixture-teardown', 'outcome': 'verified_clean',
                'observed_at': stamp,
                'verifier': {'component': 'host_worker', 'instance_id': 'worker', 'version': '1'},
                'checks': [{'check_id': check.value, 'passed': True} for check in TeardownCheckId]}
    worker = WorkerEvidence.model_validate_json(canonical_bytes({
        'organization_id': 'org-fixture', 'project_id': 'project-fixture',
        'run_id': 'run_' + '3' * 32, 'attempt_id': attempt, 'sandbox_id': sandbox,
        'runner_id': 'runner-fixture', 'repository': 'fixture/repo', 'commit': 'a' * 40,
        'policy_digest': digest, 'image_digest': digest, 'kernel_digest': digest,
        'rootfs_digest': digest, 'capability_digest': digest,
        'started_at': stamp, 'completed_at': stamp, 'worker_teardown': teardown,
        'guest': {'schema_version': '1', 'attempt_id': attempt, 'sandbox_id': sandbox,
                  'policy_digest': digest, 'capability_digest': digest, 'built_at': stamp,
                  'workload_result': result,
                  'artifacts': [{'artifact_type': 'workload_result',
                                 'sha256': sha256_digest(canonical_bytes(result)),
                                 'size_bytes': len(canonical_bytes(result))}]},
    }))
    independent_teardown = {**teardown, 'verifier': {**teardown['verifier'], 'instance_id': 'observer'}}
    observation = IndependentKVMObservation.model_validate_json(canonical_bytes({
        'worker_digest': worker.digest(), 'runner_id': worker.runner_id, 'runtime': 'microvm',
        'firecracker_digest': digest, 'jailer_digest': digest, 'kvm_verified': True,
        'jailer_verified': True, 'source_verified': True, 'guest_identity_verified': True,
        'egress_denied': True, 'resource_limits_verified': True, 'teardown': independent_teardown,
    }))
    observer, signer = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    signed = SignedKVMObservation(
        observation=observation,
        key_id=sha256_digest(observer.public_key().public_bytes_raw()),
        signature=b64encode(observer.sign(ATTESTATION_DOMAIN + observation.canonical())).decode(),
    )
    return worker, signed, observer, signer


def test_observation_signature_and_worker_binding(bundle):
    worker, signed, observer, _ = bundle
    verified = verify_observation(worker, signed, observer.public_key(), worker.runner_id)
    assert verified.worker == worker
    tampered = signed.model_copy(update={'signature': b64encode(b'\0' * 64).decode()})
    with pytest.raises(InvalidSignature):
        verify_observation(worker, tampered, observer.public_key(), worker.runner_id)
    other = worker.model_copy(update={'project_id': 'foreign-project'})
    with pytest.raises(ValueError, match='scoped teardown'):
        verify_observation(other, signed, observer.public_key(), worker.runner_id)


@pytest.mark.parametrize('mutation', ['runner', 'same-verifier', 'future-time', 'wrong-domain'])
def test_resigned_untrusted_observation_rejected(bundle, mutation):
    worker, signed, observer, _ = bundle
    observation = signed.observation
    if mutation == 'runner':
        observation = observation.model_copy(update={'runner_id': 'foreign-runner'})
    elif mutation == 'same-verifier':
        observation = observation.model_copy(update={'teardown': worker.worker_teardown})
    elif mutation == 'future-time':
        observation = observation.model_copy(update={'teardown': observation.teardown.model_copy(
            update={'observed_at': '2099-01-01T00:00:00.000Z'})})
    domain = b'wrong-domain\0' if mutation == 'wrong-domain' else ATTESTATION_DOMAIN
    signed = signed.model_copy(update={'observation': observation,
        'signature': b64encode(observer.sign(domain + observation.canonical())).decode()})
    with pytest.raises((ValueError, InvalidSignature)):
        verify_observation(worker, signed, observer.public_key(), worker.runner_id)


def publish_fixture(tmp_path, bundle, sign=None, signer_override=None):
    worker, signed, observer, signer = bundle
    signer = signer_override or signer
    directories = [tmp_path / name for name in ('worker', 'observer', 'published')]
    for directory in directories:
        directory.mkdir(exist_ok=True)
    worker_file, observation_file, receipt_file = [p / f'{worker.run_id}.json' for p in directories]
    worker_file.write_bytes(worker.canonical())
    observation_file.write_bytes(signed.canonical())
    publish_run(worker_file, observation_file, directories[2], runner_id=worker.runner_id,
                observer_key=observer.public_key(), signer_key=signer.public_key(),
                provider='kms', sign=sign or signer.sign)
    return receipt_file


def test_publication_signature_verifies_and_payload_tamper_fails(tmp_path, bundle):
    receipt_file = publish_fixture(tmp_path, bundle)
    first = receipt_file.read_bytes()
    envelope = DsseEnvelopeV1.model_validate_json(first)
    payload = decode_dsse_payload(envelope)
    assert payload.outcome.qa_verdict.value == 'fail'
    assert payload.outcome.trust_status.value == 'verified_clean'
    raw = b64decode(envelope.payload, validate=True)
    signature = b64decode(envelope.signatures[0].sig, validate=True)
    key = bundle[3].public_key()
    # Independent DSSE framing reference, without using the publisher's helper.
    kind = b'application/vnd.workflo.receipt.v5+json'
    def pae(data):
        return b'DSSEv1 %d %s %d %s' % (len(kind), kind, len(data), data)
    key.verify(signature, pae(raw))
    with pytest.raises(InvalidSignature):
        key.verify(signature, pae(raw.replace(b'project-fixture', b'foreign-project')))
    assert publish_fixture(tmp_path, bundle).read_bytes() == first


def test_wrong_signing_key_cannot_publish_receipt(tmp_path, bundle):
    with pytest.raises(InvalidSignature):
        publish_fixture(tmp_path, bundle, sign=Ed25519PrivateKey.generate().sign)
    assert not list((tmp_path / 'published').iterdir())


def test_observer_cannot_be_receipt_signer(tmp_path, bundle):
    with pytest.raises(ValueError, match='independent'):
        publish_fixture(tmp_path, bundle, signer_override=bundle[2])
