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
