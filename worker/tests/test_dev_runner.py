"""Configuration and fail-closed tests for the development Docker runner."""

import json
import os
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from workflo_worker_host.dev_runner import load_config


def private_hex(key: Ed25519PrivateKey) -> str:
    return key.private_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PrivateFormat.Raw,
        encryption_algorithm=serialization.NoEncryption(),
    ).hex()


def public_hex(key: Ed25519PrivateKey) -> str:
    return key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    ).hex()


@pytest.fixture
def runner_env(tmp_path):
    checkout = tmp_path / "customer-checkout"
    checkout.mkdir()
    scratch = tmp_path / "private-scratch"
    runner_key = Ed25519PrivateKey.generate()
    host_key = Ed25519PrivateKey.generate()
    assignment_key = Ed25519PrivateKey.generate()
    runner_key_file = tmp_path / "runner.key"
    host_key_file = tmp_path / "host.key"
    runner_key_file.write_text(private_hex(runner_key) + "\n", encoding="ascii")
    host_key_file.write_text(private_hex(host_key) + "\n", encoding="ascii")
    if os.name == "posix":
        runner_key_file.chmod(0o600)
        host_key_file.chmod(0o600)

    env = {
        "ENVIRONMENT": "development",
        "WORKFLO_ALLOW_DEVELOPMENT_DOCKER": "1",
        "WORKFLO_CONTROL_ORIGIN": "https://control.example.test/",
        "WORKFLO_RUNNER_ID": str(uuid4()),
        "WORKFLO_PROJECT_ID": str(uuid4()),
        "WORKFLO_ORG_ID": str(uuid4()),
        "WORKFLO_POLICY_DIGEST": "sha256:" + "a" * 64,
        "WORKFLO_DEV_REPOSITORY": "example/sample",
        "WORKFLO_DEV_CHECKOUT_ROOT": str(checkout),
        "WORKFLO_DEV_SCRATCH": str(scratch),
        "WORKFLO_DEV_DOCKER_IMAGE_REF": "workflo-worker:qa",
        "WORKFLO_DEV_DOCKER_IMAGE_DIGEST": "sha256:" + "b" * 64,
        "WORKFLO_RUNNER_KEY_FILE": str(runner_key_file),
        "WORKFLO_HOST_KEY_FILE": str(host_key_file),
        "WORKFLO_ASSIGNMENT_PUBLIC_KEYS_JSON": json.dumps(
            {"assignment-v1": public_hex(assignment_key)}
        ),
    }
    return env, runner_key, host_key, assignment_key, checkout, scratch


def test_loads_pinned_development_runner_config(runner_env):
    env, runner_key, host_key, assignment_key, checkout, scratch = runner_env

    config = load_config(env)

    assert config.runner_id == env["WORKFLO_RUNNER_ID"]
    assert config.project_id == env["WORKFLO_PROJECT_ID"]
    assert config.org_id == env["WORKFLO_ORG_ID"]
    assert config.control_origin == "https://control.example.test"
    assert config.policy_digest == env["WORKFLO_POLICY_DIGEST"]
    assert config.repository == "example/sample"
    assert config.checkout_root == checkout
    assert config.scratch == scratch
    assert config.worker_image_ref == "workflo-worker:qa"
    assert config.runner_key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    ) == runner_key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    assert config.host_key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    ) == host_key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    assert config.assignment_public_keys["assignment-v1"].public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    ) == assignment_key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    if os.name == "posix":
        assert scratch.stat().st_mode & 0o777 == 0o700


@pytest.mark.parametrize(
    ("name", "value", "message"),
    [
        ("PRODUCTION", "true", "cannot start in production"),
        ("ENVIRONMENT", "production", "cannot start in production"),
        ("WORKFLO_ALLOW_DEVELOPMENT_DOCKER", "0", "explicitly enable development Docker"),
        ("WORKFLO_CONTROL_ORIGIN", "http://control.example.test", "HTTPS origin"),
        ("WORKFLO_DEV_DOCKER_IMAGE_DIGEST", "latest", "SHA-256 image ID"),
        ("WORKFLO_DEV_REPOSITORY", "../sample", "owner/repository slug"),
    ],
)
def test_rejects_unsafe_or_unpinned_configuration(runner_env, name, value, message):
    env, *_ = runner_env
    env[name] = value

    with pytest.raises(ValueError, match=message):
        load_config(env)


def test_requires_separate_runner_and_host_keypairs(runner_env):
    env, runner_key, *_ = runner_env
    host_key_file = env["WORKFLO_HOST_KEY_FILE"]
    from pathlib import Path

    Path(host_key_file).write_text(private_hex(runner_key) + "\n", encoding="ascii")
    if os.name == "posix":
        Path(host_key_file).chmod(0o600)

    with pytest.raises(ValueError, match="must be different keypairs"):
        load_config(env)


@pytest.mark.skipif(os.name != "posix", reason="POSIX owner-only key permissions")
def test_rejects_group_or_world_readable_private_key(runner_env):
    env, *_ = runner_env
    from pathlib import Path

    Path(env["WORKFLO_RUNNER_KEY_FILE"]).chmod(0o644)

    with pytest.raises(ValueError, match="owner-only"):
        load_config(env)


def test_rejects_scratch_directory_inside_checkout(runner_env):
    env, *_rest, checkout, _scratch = runner_env
    env["WORKFLO_DEV_SCRATCH"] = str(checkout / ".workflo-scratch")

    with pytest.raises(ValueError, match="separate from the customer checkout"):
        load_config(env)


def test_rejects_duplicate_assignment_key_ids(runner_env):
    env, *_ = runner_env
    env["WORKFLO_ASSIGNMENT_PUBLIC_KEYS_JSON"] = (
        '{"assignment-v1":"' + "a" * 64 + '","assignment-v1":"' + "b" * 64 + '"}'
    )

    with pytest.raises(ValueError, match="duplicate assignment key ID"):
        load_config(env)
