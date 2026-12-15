"""Tests for one-time, owner-authorized development runner enrollment."""

import json
import os
import shlex
from argparse import Namespace
from uuid import uuid4

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from workflo_schema.contracts.canonical import digest_of
from workflo_schema.contracts.dispatch import Policy

from workflo_worker_host import dev_enroll


class Response:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code
        self.is_success = 200 <= status_code < 300

    def json(self):
        return self._payload


def build_args(tmp_path, assignment_key):
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    return Namespace(
        origin="https://control.example.test/",
        org=str(uuid4()),
        project=str(uuid4()),
        state_dir=tmp_path / "private-runner",
        checkout_root=checkout,
        scratch=tmp_path / "scratch",
        image_ref="workflo-worker:dev",
        assignment_key_id="assignment-key-v1",
        assignment_public_key_hex=assignment_key.public_key().public_bytes_raw().hex(),
        ca=None,
        capacity=1,
    )


def test_enrolls_once_and_writes_private_runner_configuration(tmp_path, monkeypatch):
    assignment_key = Ed25519PrivateKey.generate()
    args = build_args(tmp_path, assignment_key)
    pool = uuid4()
    policy = Policy(
        schema_version="2",
        repository="example/sample",
        profile="python-pytest@1.0.0",
        image="sha256:" + "b" * 64,
        pool=pool,
        queue_limit=20,
        timeout_seconds=300,
    )
    policy_body = policy.model_dump(mode="json")
    policy_digest = digest_of(policy_body)
    runner_id = str(uuid4())
    enrollment_token = "c" * 64

    class FakeClient:
        def __init__(self, **kwargs):
            assert str(kwargs["base_url"]) == "https://control.example.test"
            assert kwargs["trust_env"] is False
            assert kwargs["follow_redirects"] is False
            self.posts = []

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def get(self, path, *, params):
            assert path == f"/v2/projects/{args.project}/policy"
            assert params == {"org": args.org}
            return Response({"policy": policy_body, "digest": policy_digest})

        def post(self, path, *, params, headers=None, json=None):
            self.posts.append((path, params, headers, json))
            if path == "/v2/runners/registrations":
                assert params == {"org": args.org, "project": args.project}
                assert headers["Idempotency-Key"]
                assert json["pool"] == str(pool)
                assert json["capacity"] == 1
                assert json["schema_version"] == "2"
                return Response({"runner_id": runner_id, "token": enrollment_token})
            assert path == "/v2/runners/enroll"
            assert params == {"project": args.project}
            assert json["token"] == enrollment_token
            assert json["image"] == policy.image
            assert json["profile"] == policy.profile
            assert json["schema_version"] == "2"
            return Response({"runner_id": runner_id, "strict_eligible": False})

    monkeypatch.setattr(httpx, "Client", FakeClient)
    actual_id, env_file = dev_enroll.enroll(args, "owner-access-token")

    assert actual_id == runner_id
    assert env_file == args.state_dir / "runner.env"
    assert (args.state_dir / "runner.key").is_file()
    assert (args.state_dir / "host.key").is_file()
    assert (args.state_dir / "runner.key").read_text() != (
        args.state_dir / "host.key"
    ).read_text()
    env = {}
    for line in env_file.read_text(encoding="utf-8").splitlines():
        name, value = line.split("=", 1)
        env[name] = shlex.split(value)[0]
    assert env["WORKFLO_RUNNER_ID"] == runner_id
    assert env["WORKFLO_POLICY_DIGEST"] == policy_digest
    assert env["WORKFLO_DEV_REPOSITORY"] == policy.repository
    assert env["WORKFLO_DEV_DOCKER_IMAGE_DIGEST"] == policy.image
    assert env["WORKFLO_ALLOW_DEVELOPMENT_DOCKER"] == "1"
    assert json.loads(env["WORKFLO_ASSIGNMENT_PUBLIC_KEYS_JSON"]) == {
        "assignment-key-v1": args.assignment_public_key_hex
    }
    assert "owner-access-token" not in env_file.read_text(encoding="utf-8")
    if os.name == "posix":
        assert args.state_dir.stat().st_mode & 0o777 == 0o700
        for private_file in (args.state_dir / "runner.key", args.state_dir / "host.key", env_file):
            assert private_file.stat().st_mode & 0o777 == 0o600


def test_refuses_to_overwrite_an_existing_runner_state_directory(tmp_path):
    assignment_key = Ed25519PrivateKey.generate()
    args = build_args(tmp_path, assignment_key)
    args.state_dir.mkdir(mode=0o700)

    with pytest.raises(FileExistsError):
        dev_enroll._directory(args.state_dir, "state directory", create=True)


def test_rejects_non_https_control_origin():
    with pytest.raises(ValueError, match="HTTPS origin"):
        dev_enroll._origin("http://control.example.test")
