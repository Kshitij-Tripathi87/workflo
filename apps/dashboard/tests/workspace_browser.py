"""Local acceptance. Use a disposable database with RLS, never a live tenant."""

import os
from uuid import uuid4

import httpx
from playwright.sync_api import expect, sync_playwright

origin = "http://127.0.0.1:3225"
api = "http://127.0.0.1:8225"
password = uuid4().hex


def signup():
    email = f"{uuid4()}@example.invalid"
    result = httpx.post(
        api + "/v1/auth/signup",
        trust_env=False,
        data={"email": email, "password": password},
    )
    result.raise_for_status()
    return email, result.json()


owner, first = signup()
developer, second = signup()
org = first["org_id"]
project = first["project_id"]
uid = second["user_id"]

with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM"))

    def login(email, path="/"):
        page = browser.new_context().new_page()
        page.set_default_timeout(8000)
        page.goto(origin + path)
        page.get_by_label("Work email").fill(email)
        page.get_by_label("Password").fill(password)
        page.get_by_role("button", name="Sign in").click()
        expect(page.get_by_role("button", name="Sign out")).to_be_visible()
        assert any(
            c["httpOnly"] and c["sameSite"] == "Strict" for c in page.context.cookies()
        )
        assert page.evaluate("localStorage.length+sessionStorage.length") == 0
        return page

    def nav(page, name):
        page.get_by_role("link", name=name, exact=True).first.click()
        expect(page.get_by_role("heading", name=name, exact=True)).to_be_visible()

    a = login(owner, "/members")
    for headers in [
        {"Origin": "https://other.invalid", "X-Workflo": "workspace"},
        {"Origin": origin},
    ]:
        assert (
            a.request.post(
                origin + "/api/workspace", headers=headers, data={"path": "logout"}
            ).status
            == 403
        )
    assert (
        a.request.post(
            origin + "/api/workspace",
            headers={"Origin": origin, "X-Workflo": "workspace"},
            data={"method": "GET", "path": "/v1/auth/login"},
        ).status
        == 403
    )
    print("PASS protected entry, opaque cookie, storage, origin and path checks")
    assert (
        a.request.post(
            origin + "/api/workspace",
            headers={
                "Origin": origin,
                "X-Workflo": "workspace",
                "X-Workflo-Context": "obsolete",
            },
            data={
                "method": "POST",
                "path": "/v1/workspaces/" + org + "/projects",
                "body": {"name": "wrong account"},
            },
        ).status
        == 401
    )
    a.get_by_label("Account UUID").fill(uid)
    a.locator("select[name=role]").select_option("developer")
    a.get_by_text("Send invitation").click()
    expect(a.get_by_text("Cancel invitation")).to_be_visible()
    b = login(developer, "/settings")
    b.get_by_text("Accept", exact=True).click()
    expect(b.locator("aside select option")).to_have_count(2)
    b.locator("aside select").select_option(org)
    expect(b.get_by_text("No visible projects.", exact=False)).to_be_visible()
    nav(a, "Projects")
    a.get_by_text("Grant", exact=True).click()
    expect(a.get_by_text("Revoke", exact=True)).to_be_visible()
    print("PASS inbox, membership switch, project grant")
    for field, value in [
        ("Repository", "example/portal"),
        ("Image digest", "sha256:" + "a" * 64),
        ("Pool UUID", str(uuid4())),
        ("Queue limit", "12"),
        ("Timeout in seconds", "120"),
    ]:
        a.get_by_label(field, exact=True).fill(value)
    a.on("dialog", lambda dialog: dialog.accept())
    a.get_by_text("Pin policy", exact=True).click()
    expect(a.get_by_text("example/portal", exact=True)).to_be_visible()
    b.goto(origin + "/runs?org=" + org + "&project=" + project)
    b.get_by_label("Full commit SHA").fill("c" * 40)
    b.get_by_text("Submit run").click()
    expect(b.get_by_text("admitted", exact=True)).to_be_visible()
    b.get_by_text("← Run history").click()
    expect(b.get_by_text("cccccccc", exact=True)).to_be_visible()
    b.set_viewport_size({"width": 390, "height": 850})
    assert b.evaluate("document.documentElement.scrollWidth <= innerWidth")
    b.set_viewport_size({"width": 1360, "height": 900})
    print("PASS real policy, admission, timeline, history, mobile width")
    # Hold a real history response until the organization changes.
    delayed = []

    def defer(route):
        if "/v2/runs?" in route.request.post_data and not delayed:
            delayed.append((route, route.fetch()))
        else:
            route.continue_()

    b.route("**/api/workspace", defer)
    b.get_by_text("Refresh", exact=True).click()
    for _ in range(80):
        if delayed:
            break
        b.wait_for_timeout(100)
    assert delayed and delayed[0][1].status == 200
    b.locator("aside select").select_option(second["org_id"])
    expect(b.get_by_role("heading", name="Overview")).to_be_visible()
    handle, response = delayed[0]
    handle.fulfill(response=response)
    b.unroute("**/api/workspace", defer)
    expect(b.get_by_text("cccccccc", exact=True)).to_have_count(0)
    print("PASS delayed history discarded after workspace switch")
    b.goto(origin + "/audit?org=" + org)
    expect(b.get_by_text("Access denied")).to_be_visible()
    a.get_by_text("Revoke", exact=True).click()
    expect(a.get_by_text("Grant", exact=True)).to_be_visible()
    b.goto(origin + "/runs?org=" + org + "&project=" + project)
    expect(
        b.get_by_text("This project is no longer available.", exact=False)
    ).to_be_visible()
    assert not b.get_by_text("cccccccc", exact=True).count()
    nav(a, "Audit")
    expect(a.get_by_text("project.granted", exact=True)).to_be_visible()
    b.context.clear_cookies()
    b.get_by_text("Refresh", exact=True).click()
    expect(b.get_by_label("Work email")).to_be_visible()
    print("PASS stale account write rejection and session loss")
    peer = a.context.new_page()
    peer.goto(origin + "/projects")
    expect(peer.get_by_text("Create project")).to_be_visible()
    with a.expect_response(
        lambda r: (
            r.url.endswith("/api/workspace")
            and r.request.post_data_json.get("path") == "logout"
        )
    ) as result:
        a.get_by_text("Sign out").click()
    assert result.value.status == 200
    expect(a.get_by_label("Work email")).to_be_visible()
    expect(a.get_by_text("Signing out…")).to_have_count(0)
    expect(peer.get_by_label("Work email")).to_be_visible()
    assert not a.context.cookies()
    assert not a.locator(".wf [role=alert]").count()
    a.goto(origin + "/projects")
    expect(a.get_by_label("Work email")).to_be_visible()
    print("PASS direct route denial, grant removal, audit, logout")
    for path in (
        "/",
        "/projects",
        "/runs",
        "/settings",
        "/audit",
        "/members",
        "/voice",
    ):
        assert a.request.get(origin + path).status == 200
    print("PASS seven direct routes")
    offline = login(owner, "/settings")
    other = offline.context.new_page()
    other.goto(origin + "/settings")
    for tab in (offline, other):
        expect(tab.get_by_text(first["user_id"], exact=True)).to_be_visible()
    offline.context.set_offline(True)
    offline.get_by_text("Sign out").click()
    for tab in (offline, other):
        expect(
            tab.get_by_text("Server sign-out could not be confirmed", exact=False)
        ).to_be_visible()
        expect(tab.get_by_text(first["user_id"], exact=True)).to_have_count(0)
    print("PASS offline logout hides both views without claiming revocation")
    browser.close()
