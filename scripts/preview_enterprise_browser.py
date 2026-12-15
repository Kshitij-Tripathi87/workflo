"""Run the browser trial with Playwright and a separately installed Chromium."""

import argparse
import tempfile
from pathlib import Path
from uuid import uuid4

from playwright.sync_api import sync_playwright
from preview_enterprise_trial import fixture, owners


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--chromium", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    if not __debug__:
        raise SystemExit("Assertions must be enabled")

    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as w:
        folder = Path(tmp)
        users, repo, bad, _good = fixture(folder, 20261212)
        browser = w.chromium.launch(executable_path=args.chromium)
        with owners(folder, repo, users) as clients:
            for i, (u, c) in enumerate(zip(users, clients)):
                context = browser.new_context(viewport={"width": 1440, "height": 960})
                page = context.new_page()
                page.set_default_timeout(7000)
                page.goto(f"http://127.0.0.1:{c.port}/#ticket=" + c.issue_ticket())

                def click(label, page=page):
                    page.get_by_role("button", name=label, exact=True).first.click()

                click("Create project")
                page.get_by_placeholder("Project name").fill(u["project"])
                click("Create project")
                click("Configure manifest checks")
                page.locator("textarea").fill("\n".join(u["paths"]))
                page.locator("select").last.select_option("64")
                click("Save policy revision")
                page.locator("input[name=commit]").fill(bad)
                click("Verify manifests")
                page.get_by_text("Local signature valid", exact=True).wait_for()
                expected = "Passed" if u["case"] == "clean" else "Failed"
                page.get_by_text(expected, exact=True).first.wait_for()
                if i == 4:
                    page.screenshot(path=args.output / "failure.png", full_page=True)
                click("Evidence & Receipts")
                page.get_by_text(u["project"], exact=True).first.wait_for()
                assert not page.locator("main [role=alert]").count()
                print(u["user"], expected, flush=True)
                context.close()
        with owners(folder, repo, [{"user": "lead"}]) as (lead,):
            state = lead.call("state")
            assert not state["projects"] and not state["runs"]
            for u in users:
                pid = lead.call(
                    "projects",
                    {
                        "name": u["project"],
                        "repository": state["repositories"][0]["id"],
                    },
                )["id"]
                policy = lead.call(
                    "policies", {"project": pid, "paths": u["paths"], "limit_kib": 64}
                )

                key = str(uuid4())
                lead.call(
                    "runs",
                    {"project": pid, "policy": policy["id"], "commit": bad, "key": key},
                    202,
                )
                lead.completed(key)
            p = browser.new_page(viewport={"width": 1440, "height": 960})
            p.goto(f"http://127.0.0.1:{lead.port}/#ticket=" + lead.issue_ticket())
            p.get_by_text("Latest 12 runs", exact=True).wait_for(timeout=6000)
            p.screenshot(path=args.output / "lead.png", full_page=True)
            print(p.locator("main").inner_text()[:800])
            p.get_by_role("button", name="Runs & Executions", exact=True).click()
            p.get_by_label("Filter manifest results").select_option("Failed")
            assert p.locator("button.wf-row").count() == 5
            print("lead filtered exactly 5 failures")
        browser.close()


if __name__ == "__main__":
    main()
