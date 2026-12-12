"""Audit real home links on a local production build without changing any data."""
import json
import os
import sys

from playwright.sync_api import sync_playwright

with sync_playwright() as playwright:
    browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
    page = browser.new_page()
    page.goto("http://127.0.0.1:3225/")
    links = page.locator('a[href^="/"]').evaluate_all(
        "(nodes) => nodes.filter(n => n.origin === location.origin).map(n => n.pathname)"
    )
    results = {}
    for path in links:
        response = page.goto("http://127.0.0.1:3225" + path)
        results[path] = response.status if response else None
    browser.close()
    print(json.dumps(results, sort_keys=True))
    sys.exit(0 if results and all(status == 200 for status in results.values()) else 1)
