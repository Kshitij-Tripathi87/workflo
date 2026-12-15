"""Exercise the built UI against the isolated local server. No network mocks."""

import os

from playwright.sync_api import expect, sync_playwright


def smoke(origin, account, pin):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=os.getenv("CHROMIUM"),
            args=["--ignore-certificate-errors-spki-list=" + pin, "--no-proxy-server"],
        )
        page = browser.new_page()
        page.set_default_timeout(30000)
        projects = []
        memberships = []

        def collect(response):
            if response.url != origin + "/api/workspace" or response.status != 200:
                return
            path = response.request.post_data_json.get("path")
            if path == "/v1/workspaces":
                memberships.append(response)
            if path == f"/v1/workspaces/{account['org_id']}/projects":
                projects.append(response)

        page.on("response", collect)
        page.goto(origin)
        page.get_by_label("Work email").fill(account["email"])
        page.get_by_label("Password").fill(account["password"])
        page.get_by_role("button", name="Sign in").click()
        logout = page.get_by_role("button", name="Sign out")
        expect(logout).to_be_visible()
        assert any(
            c["httpOnly"] and c["secure"] and c["sameSite"] == "Strict"
            for c in page.context.cookies()
            if c["name"] == "__Host-workflo"
        )
        original = page.context.cookies()
        print("PASS browser sign-in and protected session cookie")
        page.get_by_role("link", name="Projects", exact=True).first.click()
        expect(page.get_by_role("heading", name="Projects", exact=True)).to_be_visible()
        # The heading renders before the asynchronous project response.
        href = f"/projects?org={account['org_id']}&project={account['project_id']}"
        row = page.locator(f'a[href="{href}"] b')
        expect(row).to_be_visible(timeout=30000)
        assert any(
            m["user_id"] == account["user_id"] and m["org_id"] == account["org_id"]
            for m in memberships[-1].json()
        )
        print("PASS authenticated workspace identity")
        project = next(
            p for p in projects[-1].json() if p["id"] == account["project_id"]
        )
        assert project["org_id"] == account["org_id"]
        expect(row).to_have_text(project["name"])
        print("PASS project API identity and rendered name")
        with page.expect_response(
            lambda r: (
                r.url == origin + "/api/workspace"
                and r.request.post_data_json.get("path") == "logout"
            )
        ) as revoked:
            logout.click()
        assert revoked.value.status == 200
        expect(page.get_by_role("button", name="Sign in")).to_be_visible()
        page.reload()
        expect(page.get_by_role("button", name="Sign in")).to_be_visible()
        print("PASS confirmed logout and reload")
        page.context.add_cookies(original)
        # Use the same certificate-pinned browser transport for the revoked session.
        status = page.evaluate("""async () => {
            const result = await fetch("/api/workspace", {
                method: "POST",
                headers: {"Content-Type": "application/json", "X-Workflo": "workspace"},
                body: JSON.stringify({method: "GET", path: "/v1/workspaces"})
            })
            return result.status
        }""")
        assert status == 401
        print("PASS revoked cookie denied workspace access")
        browser.close()
