"""Start the local stack twice and verify continuity with real browser sessions."""

import subprocess
import sys
import time
from contextlib import ExitStack
from uuid import uuid4

from local_journey import journey, launch_browser, sync_playwright
from local_workflo import ROOT, STATE


def stop(process):
    if process.poll() is None:
        process.terminate()
        if process.wait(timeout=60) not in (0, 130):
            raise RuntimeError("Local launcher shutdown failed")


def start(stack, log):
    output = stack.enter_context(log.open("xb"))
    process = subprocess.Popen(
        [sys.executable, "-u", str(ROOT / "scripts/local_workflo.py")],
        stdout=output,
        stderr=subprocess.STDOUT,
    )
    stack.callback(stop, process)
    for _ in range(240):
        if process.poll() is not None:
            raise RuntimeError(f"Launcher exited. Check {log}")
        if b"Local sign-in details" in log.read_bytes():
            print("PASS launcher ready", log.name)
            return process
        time.sleep(1)
    raise TimeoutError(f"Launcher readiness timeout. Check {log}")


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    if STATE.is_symlink() or STATE.stat().st_mode & 0o077:
        raise RuntimeError("Private local state required")
    folder = STATE / str(uuid4())
    folder.mkdir(mode=0o700)
    print("Private local records", folder)
    with ExitStack() as stack:
        process = start(stack, folder / "first.log")
        pw = stack.enter_context(sync_playwright())
        browser = launch_browser(pw)
        stack.callback(browser.close)

        def restart(*pages):
            # Keep session cookies in memory. Each launch issues a new local
            # certificate so a fresh Chromium process must pin its public key.
            saved = [(p.url, p.context.storage_state()) for p in pages]
            browser.close()
            stop(process)
            start(stack, folder / "second.log")
            fresh = launch_browser(pw)
            stack.callback(fresh.close)
            restored = []
            for url, state in saved:
                page = fresh.new_page(storage_state=state)
                page.goto(url)
                page.get_by_role("button", name="Sign out").wait_for()
                restored.append(page)
            return restored

        journey(browser, folder, restart=restart)


if __name__ == "__main__":
    main()
