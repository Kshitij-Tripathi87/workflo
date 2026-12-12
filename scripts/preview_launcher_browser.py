"""Run the Windows installer or Linux launcher in a temporary workspace and check its browser workflow."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from playwright.sync_api import sync_playwright
from preview import healthy
from preview_enterprise_trial import ROOT, fixture


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--chromium", required=True)
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--desktop")
    args = parser.parse_args()
    if not __debug__ or sys.platform not in ("win32", "linux", "darwin") or healthy():
        raise SystemExit(
            "Use Linux or Windows with assertions enabled and stop any active preview first."
        )
    windows = sys.platform == "win32"
    py = args.python

    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        folder = Path(tmp)
        _users, repo, bad, good = fixture(folder, 20261212)
        helper = folder / "launch.py"
        helper.write_text(
            "import sys,pathlib\npathlib.Path(__file__).with_suffix('.session').write_text(sys.argv[1])"
        )
        env = dict(
            os.environ, LOCALAPPDATA=tmp, BROWSER=f"{sys.executable} {helper} %s"
        )
        if windows:
            py = str(folder / "WorkfloPreview/venv/Scripts/python.exe")
            env["BROWSER"] = (
                f'"{Path(sys.executable).as_posix()}" "{helper.as_posix()}" %s'
            )
        marker = helper.with_suffix(".session")

        def launch(action):
            marker.unlink(missing_ok=True)
            command = [
                py,
                str(ROOT / "scripts/preview.py"),
                action,
                "--repo",
                str(repo),
            ]
            if windows:
                command = [
                    "powershell.exe",
                    "-NoProfile",
                    "-File",
                    str(ROOT / "preview.ps1"),
                    "setup" if action == "start" else action,
                    "-Repository",
                    str(repo),
                ]
            if args.desktop:
                command = [args.desktop, action, "--repo", str(repo)]
            subprocess.run(
                command,
                env=env,
                check=True,
            )
            if action == "stop":
                assert not healthy()
                return
            for _ in range(100):
                if marker.exists():
                    return marker.read_text()
                time.sleep(0.05)
            raise RuntimeError("No launch URL")

        browser = pw.chromium.launch(executable_path=args.chromium)
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.set_default_timeout(15000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("dialog", lambda d: d.accept())

        def click(label):
            page.get_by_role("button", name=label, exact=True).first.click()

        def wait(s):
            page.get_by_text(s, exact=True).first.wait_for()

        try:
            assert not (folder / "WorkfloPreview").exists()
            handoff = launch("start")
            page.goto(handoff)
            assert healthy()
            print("Clean launch and loopback health passed")
            click("Create project")
            replay = browser.new_page()
            replay.goto(handoff)
            replay.locator("main [role=alert]").wait_for(timeout=10000)
            replay.close()
            print("Single-use launch ticket replay rejected")
            page.get_by_placeholder("Project name").fill("Warehouse")
            click("Create project")
            page.get_by_label("Display name").fill("Warehouse QA")
            click("Save name")
            page.locator("select").last.locator("option").filter(
                has_text="Warehouse QA"
            ).wait_for(state="attached")
            click("Archive")
            wait("Restore")
            click("Restore")
            click("Configure manifest checks")
            page.locator("textarea").fill("wrong.yaml")
            click("Save policy revision")
            page.locator("main [role=alert]").wait_for()
            page.locator("textarea").fill("operator-05/items.json")
            click("Save policy revision")
            page.locator("input[name=commit]").fill(bad)
            click("Verify manifests")
            wait("Local signature valid")
            wait("Failed")
            click("Manifest verification")
            page.locator("input[name=commit]").fill(good)
            click("Verify manifests")
            wait("Local signature valid")
            wait("Passed")
            print("Rename, archive, restore, invalid input, fail to pass succeeded")
            with page.expect_download() as dl:
                page.get_by_text("Export evidence and receipt").click()
            receipt = folder / "export.json"
            dl.value.save_as(receipt)
            signer = (
                Ed25519PrivateKey.from_private_bytes(
                    (folder / "WorkfloPreview/preview.key").read_bytes()
                )
                .public_key()
                .public_bytes_raw()
                .hex()
            )

            def verify(key):
                return subprocess.run(
                    [
                        *([args.desktop] if args.desktop else [py, str(ROOT / "scripts/preview.py")]),
                        "verify",
                        "--file",
                        str(receipt),
                        "--public-key",
                        key,
                    ],
                    check=False,
                    capture_output=True,
                ).returncode

            assert verify(signer) == 0
            assert verify("0" * 64) != 0
            original = receipt.read_text()
            receipt.write_text('{"valid":false,' + original[1:])
            assert verify(signer) != 0
            receipt.write_text(original)
            data = json.loads(receipt.read_text())
            data["payload"]["qa"] = "Failed"
            receipt.write_text(json.dumps(data))
            assert verify(signer) != 0
            print(
                "Receipt CLI accepted valid export, rejected wrong key and altered QA"
            )
            new = launch("restart")
            page.reload()
            page.locator("main [role=alert]").wait_for()
            page.goto("about:blank")
            page.goto(new)
            wait("Latest 2 runs")
            print("Restart revoked old session and retained both results")
            for width in [1920, 1440, 1024, 768, 390, 320]:
                page.set_viewport_size({"width": width, "height": 850})
                for i in range(8):
                    if width <= 940:
                        click("Toggle navigation")
                    page.locator("aside button").nth(i).click()
                    assert not page.locator("main [role=alert]").count()
                    if not page.evaluate(
                        "document.documentElement.scrollWidth<=innerWidth"
                    ):
                        raise AssertionError(f"Page {i} overflows at {width}px")
                print("Visited all screens at", width)
            print("uncaught browser errors", len(errors))
            assert not errors
        finally:
            browser.close()
            if healthy():
                launch("stop")
        print("Browser acceptance: 1 passed, 0 failed, 0 skipped")


if __name__ == "__main__":
    main()
