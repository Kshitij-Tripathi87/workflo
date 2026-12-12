import json
import sqlite3
import subprocess
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from app.preview import create_preview
from app import preview_checks


@pytest.fixture
def fixture(tmp_path):
    root = tmp_path / "source"
    root.mkdir()

    def git(*args):
        return subprocess.check_output(["git", "-C", str(root), *args]).decode().strip()

    git("init", "-q")
    (root / "package.json").write_text("{}")
    (root / "broken.json").write_text("{")
    (root / "pyproject.toml").write_text("[project]")
    git("add", ".")
    git(
        "-c",
        "user.email=preview@example.invalid",
        "-c",
        "user.name=Preview",
        "commit",
        "-qm",
        "fixture",
    )

    def connect(owner="operator"):
        return TestClient(
            create_preview(tmp_path, [root], "secret", owner=owner),
            base_url="http://127.0.0.1:8765/v2/preview/",
            headers={"Authorization": "Bearer secret"},
        )

    c = connect()
    repo = c.get("state").json()["repositories"][0]
    project = c.post(
        "projects", json={"name": "Example", "repository": repo["id"]}
    ).json()
    policy = c.post(
        "policies",
        json={"project": project["id"], "paths": ["package.json", "pyproject.toml"]},
    ).json()
    body = dict(
        project=project["id"],
        policy=policy["id"],
        commit=repo["head"],
        key=str(uuid4()),
    )
    return c, connect, body


def test_scope_and_input(fixture):
    c, connect, body = fixture
    assert c.get("state", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert c.get("state", headers={"origin": "https://example.org"}).status_code == 403
    assert c.get("state", headers={"host": "other"}).status_code == 403
    assert c.post("runs", json={**body, "commit": "main"}).status_code == 422
    assert c.post("runs", json={**body, "commit": "0" * 40}).status_code == 400
    assert c.post("runs", json={**body, "owner": "other"}).status_code == 422
    assert (
        c.post(
            "policies", json={"project": body["project"], "paths": ["../outside.json"]}
        ).status_code
        == 422
    )
    other = connect("other")
    assert other.post("runs", json=body).status_code == 404
    assert c.post("runs", json=body).status_code == 202
    assert other.get("runs/" + body["key"]).status_code == 404


def test_restart_replay_and_tamper(fixture, tmp_path):
    c, connect, body = fixture
    assert c.post("runs", json=body).json()["state"] == "Queued"
    c = connect()
    assert c.post("runs", json=body).json()["state"] == "Completed"
    assert c.post("runs", json={**body, "consent": True}).status_code == 409
    assert len(c.get("state").json()["runs"]) == 1
    path = "runs/" + body["key"]
    detail = c.get(path).json()
    assert detail["valid"] and detail["payload"]["qa"] == "Passed"
    assert [e["stage"] for e in detail["payload"]["events"]] == [
        "Queued",
        "Running",
        "Completed",
    ]
    with sqlite3.connect(tmp_path / "preview.sqlite3") as db:
        db.execute(
            "UPDATE records SET body=json_set(body,'$.qa','Failed') WHERE kind='run'"
        )
    assert not c.get(path).json()["valid"]


def test_failure_is_evidence(fixture):
    c, _, body = fixture
    policy = c.post(
        "policies",
        json={"project": body["project"], "paths": ["broken.json", "absent.toml"]},
    ).json()
    assert c.post("runs", json=body).status_code == 409
    assert c.post("runs", json={**body, "policy": policy["id"]}).status_code == 202
    detail = c.get("runs/" + body["key"]).json()
    assert detail["valid"] and detail["payload"]["state"] == "Completed"
    assert detail["payload"]["qa"] == "Failed"
    assert [a["result"] for a in detail["payload"]["artifacts"]] == [
        "Invalid syntax or encoding",
        "Missing",
    ]


def test_planner_cannot_add_tools(monkeypatch):
    class Local:
        status = 200

        def __init__(self, *a, **kw):
            pass

        def request(self, method, url, body, headers):
            assert b"private" not in body

        def getresponse(self):
            return self

        def close(self):
            pass

        def read(self, n):
            return json.dumps(
                {"model": "local", "choices": [{"message": {"content": self.reply}}]}
            ).encode()

    monkeypatch.setattr(preview_checks.http.client, "HTTPConnection", Local)
    paths = ["private.json", "private.toml"]
    Local.reply = '{"first":"toml","tool":"write"}'
    assert preview_checks.plan(paths, "local", True)[1]["status"] == "Denied"
    Local.reply = '{"first":"toml"}'
    assert preview_checks.plan(paths, "local", True)[0] == paths[::-1]
    assert preview_checks.plan(paths, "local", False)[1]["calls"] == 0


def test_archive_restore_preserves_receipts(fixture):
    c, connect, body = fixture
    assert c.post("runs", json=body).status_code == 202
    original = c.get("runs/" + body["key"]).json()
    project = c.get("state").json()["projects"][0]
    path = "projects/" + project["id"]
    update = {"name": "Renamed", "repository": project["repository"], "archived": True}
    assert c.put(path, json=update).status_code == 200
    c = connect()
    next_run = {**body, "key": str(uuid4())}
    assert c.post("runs", json=next_run).status_code == 409
    policy = {"project": project["id"], "paths": ["package.json"]}
    assert c.post("policies", json=policy).status_code == 409
    assert c.put(path, json={**update, "archived": False}).status_code == 200
    assert c.post("runs", json=next_run).status_code == 202
    assert c.get("runs/" + next_run["key"]).json()["payload"]["name"] == "Renamed"
    assert c.get("runs/" + body["key"]).json() == original


def test_interrupted_job_recovers_without_false_success(fixture, monkeypatch):
    from app import preview

    c, connect, body = fixture

    def simulated_interruption(*_):
        raise RuntimeError("simulated interruption after running was recorded")

    with monkeypatch.context() as patch:
        patch.setattr(preview, "check", simulated_interruption)
        with pytest.raises(RuntimeError, match="simulated interruption"):
            c.post("runs", json=body)
    path = "runs/" + body["key"]
    assert c.get(path).json()["payload"]["state"] == "Running"
    c = connect()
    result = c.get(path).json()
    assert result["payload"]["state"] == "Interrupted"
    assert result["payload"]["qa"] == "Inconclusive"
    assert not result["valid"] and result["receipt"] is None
    assert c.post("runs", json=body).json()["state"] == "Interrupted"
    retry = {**body, "key": str(uuid4())}
    assert c.post("runs", json=retry).status_code == 202
    assert c.get("runs/" + retry["key"]).json()["valid"]


def test_pages_preserve_unique_history(fixture):
    c, connect, body = fixture
    keys = [str(uuid4()) for _ in range(27)]
    for key in keys:
        assert c.post("runs", json={**body, "key": key}).status_code == 202
    c = connect()
    a = c.get("state").json()
    b = c.get("state?offset=25").json()
    assert a["more"] and not b["more"]
    assert len(a["runs"]) == 25 and len(b["runs"]) == 2
    assert [r["id"] for r in a["runs"] + b["runs"]] == keys[::-1]
    assert a["counts"] == b["counts"] == {"Completed": 27}
    assert c.get("state?offset=-1").status_code == 400


@pytest.mark.parametrize(
    "paths",
    [
        ["package.json", "package.json"],
        [],
        ["unsupported.yaml"],
        [f"file{i}.json" for i in range(9)],
    ],
)
def test_bad_policy_does_not_replace_saved_policy(fixture, paths):
    c, _, body = fixture
    response = c.post("policies", json={"project": body["project"], "paths": paths})
    assert response.status_code == 422
    assert response.headers["x-request-id"]
    assert c.get("state").json()["projects"][0]["policy"]["id"] == body["policy"]


def test_uncommitted_worktree_edits_are_excluded(fixture, tmp_path):
    c, _, body = fixture
    (tmp_path / "source" / "package.json").write_text("invalid")
    assert c.post("runs", json=body).status_code == 202
    result = c.get("runs/" + body["key"]).json()
    assert result["valid"] and result["payload"]["qa"] == "Passed"
    assert result["payload"]["artifacts"][0]["bytes"] == 2


def test_one_time_browser_ticket(fixture, monkeypatch):
    from app import preview

    c, _, _ = fixture
    ticket = c.app.state.issue_ticket()
    headers = {"Authorization": "Bearer " + ticket}
    assert c.get("state", headers=headers).status_code == 401
    assert (
        c.post(
            "session", json={}, headers={**headers, "Origin": "https://example.org"}
        ).status_code
        == 403
    )
    assert c.post("session", json={}, headers=headers).json() == {"session": "secret"}
    assert c.post("session", json={}, headers=headers).status_code == 401
    assert c.post("session", json={}).status_code == 401
    ticket = c.app.state.issue_ticket()
    later = preview.time.monotonic() + 61
    monkeypatch.setattr(preview.time, "monotonic", lambda: later)
    assert (
        c.post(
            "session", json={}, headers={"Authorization": "Bearer " + ticket}
        ).status_code
        == 401
    )


def test_missing_signer_requires_recovery(fixture, tmp_path):
    _, connect, _ = fixture
    key = tmp_path / "preview.key"
    key.rename(tmp_path / "backup.key")
    with pytest.raises(ValueError, match="Missing preview.key"):
        connect()
    assert not key.exists()


def test_removed_checkout_cannot_use_parent(fixture, tmp_path):
    c, _, body = fixture
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "source" / ".git").rename(tmp_path / "old-metadata")
    assert c.get("state").json()["repositories"][0]["head"] is None
    assert c.post("runs", json=body).status_code == 400


def test_source_failure_records_inconclusive_result(fixture, monkeypatch):
    from app import preview

    c, _, body = fixture

    def fail(*args):
        raise OSError("private checkout detail")

    monkeypatch.setattr(preview, "check", fail)
    assert c.post("runs", json=body).status_code == 202
    detail = c.get("runs/" + body["key"]).json()
    assert detail["payload"]["state"] == "Failed"
    assert detail["payload"]["qa"] == "Inconclusive"
    assert "private checkout detail" not in str(detail)
    assert detail["payload"]["error"] and detail["receipt"] is None
