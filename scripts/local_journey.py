"""Exercise a synthetic Owner and Developer on a running local_workflo.py instance."""

import base64
import hashlib
import json
import os
import secrets
import ssl
import subprocess
from uuid import uuid4

import httpx
from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from local_admission_agent import inspect
from local_workflo import ROOT, STATE
from playwright.sync_api import expect, sync_playwright

ORIGIN = "https://127.0.0.1:3247"
CERT = STATE / "local.crt"


def signup():
    account = {
        "email": secrets.token_hex(12) + "@example.invalid",
        "password": secrets.token_hex(24),
    }
    res = httpx.post(
        "https://127.0.0.1:8247/v1/auth/signup",
        data=account,
        trust_env=False,
        verify=ssl.create_default_context(cafile=str(CERT)),
        timeout=20,
    )
    res.raise_for_status()
    return account | {k: res.json()[k] for k in ("user_id", "org_id")}


def login(browser, account, route):
    page = browser.new_page()
    page.set_default_timeout(30000)
    page.goto(ORIGIN + route)
    page.get_by_label("Work email").fill(account["email"])
    page.get_by_label("Password").fill(account["password"])
    page.get_by_role("button", name="Sign in").click()
    # Avoid dumping an accessibility snapshot containing the password.
    page.get_by_role("button", name="Sign out").wait_for(timeout=30000)
    return page


def request(page, payload):
    return page.evaluate(
        """async payload => {
      const send = (body, context = "") => fetch("/api/workspace", {
        method:"POST", headers:{"Content-Type":"application/json","X-Workflo":"workspace",
        "X-Workflo-Context": context}, body:JSON.stringify(body)
      })
      const me = await send({method:"GET", path:"/v1/workspaces"})
      const res = await send(payload, me.headers.get("X-Workflo-Context"))
      return [res.status, await res.json()]
    }""",
        payload,
    )


def journey(browser, folder, *, restart=None):
    owner, dev = signup(), signup()
    org = owner["org_id"]
    a = login(browser, owner, "/members")
    a.get_by_label("Account UUID").fill(dev["user_id"])
    a.locator("select[name=role]").select_option("developer")
    a.get_by_text("Send invitation").click()
    expect(a.get_by_text("Cancel invitation")).to_be_visible(timeout=20000)
    b = login(browser, dev, "/settings")
    b.get_by_text("Accept", exact=True).click()
    expect(b.locator("aside select option")).to_have_count(2)
    print("PASS separate accounts and accepted Developer invitation")
    a.goto(ORIGIN + "/projects")
    a.get_by_label("Project name").fill("Release checks")
    a.get_by_role("button", name="Create project").click()
    row = a.locator("a.wf-row").filter(has_text="Release checks")
    expect(row).to_be_visible(timeout=20000)
    project = row.locator("small").inner_text()
    query = f"?org={org}&project={project}"
    a.goto(ORIGIN + "/projects" + query)
    expect(a.get_by_text("Grant", exact=True)).to_be_visible()
    status, rows = request(
        b, {"method": "GET", "path": f"/v1/workspaces/{org}/projects"}
    )
    assert status == 200 and rows == []
    a.get_by_text("Grant", exact=True).click()
    expect(a.get_by_text("Revoke", exact=True)).to_be_visible()
    print("PASS project creation, absence before grant and explicit grant")
    a.on("dialog", lambda d: d.accept())
    for field, value in [
        ("Repository", "Kshitij-Tripathi87/workflo"),
        ("Image digest", "sha256:" + "a" * 64),
        ("Pool UUID", str(uuid4())),
        ("Queue limit", "12"),
        ("Timeout in seconds", "120"),
    ]:
        a.get_by_label(field, exact=True).fill(value)
    a.get_by_text("Pin policy", exact=True).click()
    expect(a.get_by_text("Inspect pinned policy")).to_be_visible(timeout=20000)
    a.get_by_text("View project runs").click()
    expect(a.get_by_text("Run history", exact=True)).to_be_visible()
    expect(a.get_by_text("Submit run")).to_have_count(0)
    print("PASS pinned policy and Owner submission control absent")
    b.goto(ORIGIN + "/runs" + query)
    commit = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()
    sha = b.get_by_label("Full commit SHA")
    for invalid in (commit[:8], "0" * 40):
        sha.fill(invalid)
        assert not sha.evaluate("el=>el.checkValidity()")
    sha.fill(commit)
    with b.expect_request(
        lambda r: (
            r.url == ORIGIN + "/api/workspace"
            and r.post_data_json.get("method") == "POST"
            and r.post_data_json.get("path", "").startswith("/v2/runs?")
        )
    ) as sent:
        b.get_by_text("Submit run", exact=True).click()
    expect(b.get_by_text("admitted", exact=True)).to_be_visible(timeout=20000)
    for label in ("Queued", "Not evaluated", "Unverified", "Unavailable"):
        expect(b.locator(".wf-outcomes").get_by_text(label, exact=True)).to_be_visible()
    print(
        "PASS exact SHA admission, timeline and separate execution, QA, trust and receipt states"
    )
    with b.expect_download() as download:
        b.get_by_text("Export admission record").click()
    path = folder / "admission.json"
    download.value.save_as(path)
    record = json.loads(path.read_text())
    assert record["commit"] == commit and record["project_id"] == project
    replay = sent.value.post_data_json
    status, result = request(b, replay)
    assert (
        status == 200
        and result["run_id"] == record["run_id"]
        and result["attempt_id"] == record["attempt_id"]
    )
    replay["body"]["commit"] = "f" * 40
    assert request(b, replay)[0] == 409
    assert request(a, replay)[0] == 403
    assert (
        request(
            b,
            {
                "method": "PUT",
                "path": f"/v2/projects/{project}/policy?org={org}",
                "body": record["policy"],
            },
        )[0]
        == 403
    )
    status, history = request(
        b, {"method": "GET", "path": "/v2/runs" + query + "&limit=20&offset=0"}
    )
    assert status == 200 and len(history["items"]) == 1
    print(
        "PASS replay returns same attempt, conflict rejected, one history row and role negatives"
    )
    b.set_viewport_size({"width": 390, "height": 850})
    assert b.evaluate("document.documentElement.scrollWidth <= innerWidth")
    b.reload()
    expect(b.get_by_text("admitted", exact=True)).to_be_visible(timeout=20000)
    print("PASS narrow layout and timeline reload")
    b.set_viewport_size({"width": 1280, "height": 900})
    b.reload()
    expect(b.get_by_text("Agent missions", exact=True)).to_be_visible(timeout=20000)
    expect(b.get_by_text("No agent mission has run on this attempt.")).to_be_visible()
    if os.getenv("WORKFLO_TEST_SHARED_CLI") == "1":
        from local_graph_journey import exercise

        graph = exercise(b, owner, org, record, CERT, query, request)
    if restart:
        # Discard one successful response at the browser boundary. Every
        # request still goes through the real proxy, API and database.
        b.evaluate("""() => {
          const original = window.fetch.bind(window);
          window.inspectionKeys = [];
          window.fetch = async (url, options) => {
            const res = await original(url, options);
            if (url === "/api/workspace" && res.ok) {
              const payload = JSON.parse(options.body);
              if (payload.method === "POST" && payload.path.includes("/missions?")) {
                window.inspectionKeys.push(payload.key);
                if (window.inspectionKeys.length === 1) {
                  await res.arrayBuffer();
                  throw new TypeError("Lost response");
                }
              }
            }
            return res;
          };
        }""")
    b.get_by_text("Run admission inspection", exact=True).click()
    if restart:
        b.get_by_text("Retry inspection", exact=True).click()
    expect(b.get_by_text("admission_consistency_v1").first).to_be_visible(timeout=30000)
    expect(b.get_by_text("Completed", exact=True).first).to_be_visible(timeout=30000)
    # A new mission opens expanded (button reads "Hide"); collapse and reopen it.
    b.get_by_text("Hide", exact=True).first.click()
    b.get_by_text("Inspect", exact=True).first.click()
    panel = b.locator("section", has=b.get_by_text("Agent missions", exact=True))
    expect(panel.get_by_text("admission-check", exact=True).first).to_be_visible(
        timeout=20000
    )
    for label, value in (
        ("Tool attempts", "1"),
        ("Inference requests", "0"),
        ("Elapsed (ms)", None),
    ):
        row = panel.locator(".wf-outcomes > div", has_text=label).first
        expect(row).to_be_visible(timeout=20000)
        if value is not None:
            expect(row.get_by_text(value, exact=True)).to_be_visible()
    expect(panel.get_by_text("Not measured", exact=True).first).to_be_visible()
    expect(b.get_by_text("DEVELOPMENT_ONLY", exact=True)).to_be_visible()
    expect(b.locator(".wf-source").filter(has_text="DEVELOPMENT_ONLY").get_by_text("sha256:", exact=False)).to_be_visible()
    for event in (
        "mission.created",
        "task.started",
        "tool.executed",
        "handoff.issued",
        "review.completed",
        "mission.finished",
    ):
        expect(b.get_by_text(event, exact=True)).to_be_visible(timeout=20000)
    # The agent report never changes the run's own outcome dimensions.
    for label in ("Queued", "Not evaluated", "Unverified", "Unavailable"):
        expect(b.locator(".wf-outcomes").get_by_text(label, exact=True)).to_be_visible()
    status, missions = request(
        b, {"method": "GET", "path": f"/v2/runs/{record['run_id']}/missions{query}"}
    )
    assert status == 200 and len(missions["items"]) == 1
    if restart:
        keys = b.evaluate("window.inspectionKeys")
        assert len(keys) == 2 and keys[0] and keys[0] == keys[1]
        print("PASS lost response and manual retry returned one mission")
    mission = missions["items"][0]
    assert mission["status"] == "completed"
    assert mission["usage"]["inference_requests"] == 0
    assert mission["evidence"]["classification"] == "DEVELOPMENT_ONLY"
    if restart:

        def snapshot(page, name):
            paths = [
                "/v2/runs/" + record["run_id"] + query,
                "/v2/missions/" + mission["id"] + query,
                "/v2/missions/"
                + mission["id"]
                + "/activity"
                + query
                + "&after_seq=0&limit=100",
            ]
            responses = [
                request(page, {"method": "GET", "path": route}) for route in paths
            ]
            assert all(status == 200 for status, _ in responses)
            assert responses[-1][1]["items"][-1]["action"] == "mission.finished"
            data = json.dumps(responses, sort_keys=True).encode()
            (folder / name).write_text(hashlib.sha256(data).hexdigest() + "\n")
            return responses

        before = snapshot(b, "before.sha256")
        a, b = restart(a, b)
        a.on("dialog", lambda d: d.accept())
        assert snapshot(b, "after.sha256") == before
        if os.getenv("WORKFLO_TEST_SHARED_CLI") == "1":
            status, graphs = request(b, {"method":"GET","path":"/v2/runs/"+record["run_id"]+"/agent-graphs"+query})
            assert status == 200 and graphs["items"] == [graph]
            print("PASS graph and all lease results survived restart")
        print("PASS full restart preserved session, run, mission, tasks and activity")
    # Reload is a fresh server read: the mission is persisted, not page state.
    b.reload()
    expect(b.get_by_text("admission_consistency_v1").first).to_be_visible(timeout=20000)
    print(
        "PASS bounded mission in Run detail: budgets, unmeasured fields, evidence digest"
    )
    report = inspect(path)
    assert report["trust"] == "unverified" and report["qa"] == "not evaluated"
    (folder / "inspection.json").write_text(json.dumps(report, indent=2))
    print(
        "PASS agent read through ToolGateway and policy + admission digest reconciliation"
    )
    changed = folder / "negative.json"
    for change in [
        {"commit": "b" * 40},
        {"policy_digest": "sha256:" + "0" * 64},
        {"events": []},
        {"trust": "verified"},
    ]:
        changed.write_text(json.dumps(record | change))
        try:
            inspect(changed)
        except ValueError:
            continue
        raise AssertionError("Invalid record accepted")
    changed.unlink()
    print(
        "PASS changed commit, changed policy digest, missing event and false trust rejected"
    )
    a.goto(ORIGIN + "/projects" + query)
    check_denial = None
    if os.getenv("WORKFLO_TEST_SHARED_CLI") == "1":
        from shared_qa_journey import compare_clients

        check_denial = compare_clients(b, dev, record, query, mission, ORIGIN, CERT, request)
    a.get_by_text("Revoke", exact=True).click()
    expect(a.get_by_text("Grant", exact=True)).to_be_visible()
    assert request(
        b, {"method": "GET", "path": "/v2/runs/" + record["run_id"] + query}
    )[0] in (403, 404)
    assert request(
        b, {"method": "GET", "path": "/v2/missions/" + mission["id"] + query}
    )[0] in (403, 404)
    if check_denial:
        check_denial()
        print("PASS CLI access denied after project grant removal")
    print("PASS revoked project access blocks run detail and mission detail")


def launch_browser(pw):
    pub = x509.load_pem_x509_certificate(CERT.read_bytes()).public_key()
    der = pub.public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
    pin = base64.b64encode(hashlib.sha256(der).digest()).decode()
    return pw.chromium.launch(
        executable_path=os.getenv("CHROMIUM"),
        args=["--ignore-certificate-errors-spki-list=" + pin, "--no-proxy-server"],
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    folder = STATE / str(uuid4())
    folder.mkdir(mode=0o700)
    with sync_playwright() as pw:
        browser = launch_browser(pw)
        journey(browser, folder)
        browser.close()
    print("Local records", folder)
