"""CLI transport and scope checks. Browser integration uses a real API."""

from uuid import uuid4

import httpx
import pytest
from click.testing import CliRunner
from workflo_cli.main import cli


def invoke(origin, *args, token="private-test-value"):
    return CliRunner().invoke(
        cli,
        [
            "shared",
            "--origin",
            origin,
            "--org",
            str(uuid4()),
            "--project",
            str(uuid4()),
            *args,
        ],
        env={"WORKFLO_SHARED_TOKEN": token},
    )


@pytest.mark.parametrize(
    "origin",
    [
        "http://example.test",
        "https://user:password@example.test",
        "https://example.test/other",
        "https://example.test/?key=x",
    ],
)
def test_reject_unsafe_origin(origin):
    reply = invoke(origin, "status", str(uuid4()))
    assert reply.exit_code == 2
    assert "private-test-value" not in reply.output


def test_requires_explicit_credentials():
    reply = invoke("https://api.test", "status", str(uuid4()), token=None)
    assert reply.exit_code == 1
    assert "WORKFLO_SHARED_TOKEN" in reply.output


@pytest.mark.parametrize("status", [302, 403, 409, 503])
def test_error_output_never_echoes_headers_or_body(monkeypatch, status):
    seen = []

    def send(client, request, **kwargs):
        seen.append(request)
        assert request.headers["authorization"] == "Bearer private-test-value"
        assert not client.follow_redirects
        return httpx.Response(status, request=request, text="sensitive body")

    monkeypatch.setattr(httpx.Client, "send", send)
    result = invoke("https://api.test", "cancel", str(uuid4()))
    assert len(seen) == 1
    assert result.exit_code == 1 and f"HTTP {status}" in result.output
    assert "private-test-value" not in result.output
    assert "sensitive body" not in result.output


def test_mismatched_policy_blocks_submission(monkeypatch):
    def send(client, request, **kwargs):
        assert request.method == "GET"
        policy = {
            "schema_version": "2",
            "repository": "org/repo",
            "pool": str(uuid4()),
            "image": "sha256:" + "a" * 64,
            "profile": "python-pytest@1.0.0",
            "queue_limit": 5,
            "timeout_seconds": 60,
        }
        return httpx.Response(
            200,
            request=request,
            json={"policy": policy, "digest": "sha256:" + "b" * 64},
        )

    monkeypatch.setattr(httpx.Client, "send", send)
    result = invoke(
        "https://api.test", "submit", "--key", str(uuid4()), "--commit", "c" * 40
    )
    assert result.exit_code == 1
    assert "Policy digest mismatch" in result.output


@pytest.mark.parametrize("scenario", ["ok", "wrong_run", "missing_review", "failed"])
def test_inspect_requires_matching_paired_tasks(monkeypatch, scenario):
    run, key = str(uuid4()), str(uuid4())

    def send(client, request, **kwargs):
        assert request.method == "POST"
        assert request.url.path == f"/v2/runs/{run}/missions"
        assert request.url.params["review"] == "true"
        assert request.headers["Idempotency-Key"] == key
        tasks = [
            {"task_id": "admission-check", "status": "completed"},
            {"task_id": "review-admission", "status": "completed"},
        ]
        if scenario == "failed":
            tasks[1]["status"] = "failed"
        if scenario == "missing_review":
            tasks.pop()
        return httpx.Response(201, request=request, json={
            "run_id": run if scenario != "wrong_run" else str(uuid4()),
            "status": "completed", "tasks": tasks,
        })

    monkeypatch.setattr(httpx.Client, "send", send)
    result = invoke("https://api.test", "inspect", run, "--key", key)
    assert result.exit_code == (0 if scenario == "ok" else 1)
