"""Compare authenticated CLI and browser records on the local development stack."""

import json
import os
import ssl
import subprocess
import sys
from urllib.parse import parse_qs
from uuid import uuid4

import httpx
from playwright.sync_api import expect


def compare_clients(page, developer, record, query, mission, origin, cert, request):
    api = "https://127.0.0.1:8247"
    # The dashboard owns 127.0.0.1 as its configured proxy peer. The CLI
    # fixture is an ordinary direct login from a distinct loopback address.
    transport = httpx.HTTPTransport(
        local_address="127.0.0.2", verify=ssl.create_default_context(cafile=str(cert))
    )
    with httpx.Client(transport=transport, trust_env=False) as http:
        login = http.post(
            api + "/v1/auth/login",
            data={k: developer[k] for k in ("email", "password")},
        )
        login.raise_for_status()
        token = login.json()["access_token"]

    def cli(*args, denied=False):
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                "from workflo_cli.main import cli; cli()",
                "shared",
                "--origin",
                api,
                "--ca",
                str(cert),
                "--org",
                parse_qs(query.lstrip("?"))["org"][0],
                "--project",
                record["project_id"],
                *args,
            ],
            env={**os.environ, "WORKFLO_SHARED_TOKEN": token},
            capture_output=True,
            check=False,
            text=True,
            timeout=45,
        )
        if denied:
            assert result.returncode and "HTTP 404" in result.stderr
            return
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    def compare(run_id):
        status, web = request(
            page, {"method": "GET", "path": "/v2/runs/" + run_id + query}
        )
        assert status == 200 and cli("status", run_id) == web
        assert web["commit"] == record["commit"]
        assert web["policy_digest"] == record["policy_digest"]
        return web

    first = record["run_id"]
    status, graphs = request(page, {"method": "GET", "path": "/v2/runs/" + first + "/agent-graphs" + query})
    assert status == 200 and cli("graph", graphs["items"][0]["id"]) == graphs["items"][0]
    print("PASS shared CLI graph equals dashboard graph")
    detail = compare(first)
    exported = cli("evidence", first)
    assert exported["run"] == detail
    assert exported["missions"][0]["evidence"] == mission["evidence"]
    print("PASS browser admission and mission evidence match CLI reads")
    args = ("submit", "--key", str(uuid4()), "--commit", record["commit"])
    second = cli(*args)
    assert cli(*args) == second and second["run_id"] != first
    run_id = second["run_id"]
    assert compare(run_id)["attempt_id"] == second["attempt_id"]
    review_args = ("inspect", run_id, "--key", str(uuid4()))
    paired = cli(*review_args)
    assert cli(*review_args) == paired
    status, web = request(page, {"method": "GET", "path": "/v2/missions/" + paired["id"] + query})
    assert status == 200 and web == paired
    print("PASS CLI paired review and retry match the dashboard mission")
    page.goto(origin + "/runs" + query + "&run=" + run_id)
    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="Cancel run").click()
    expect(page.get_by_text("Withdrawn", exact=True)).to_be_visible(timeout=15000)
    assert compare(run_id)["state"] == "withdrawn"
    print("PASS CLI submission replay and browser withdrawal match")
    page.goto(origin + "/runs" + query + "&run=" + first)
    expect(page.get_by_role("button", name="Cancel run")).to_be_visible()
    assert cli("cancel", first)["state"] == "WITHDRAWN"
    expect(page.get_by_text("Withdrawn", exact=True)).to_be_visible(timeout=20000)
    print("PASS browser polling observed CLI withdrawal")
    return lambda: cli("status", first, denied=True)
