"""Shared setup and layout checks for the opt-in disposable browser suites."""

import json
import os
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
from playwright.sync_api import expect

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def running_server(script, data_dir, url):
    process = subprocess.Popen(
        [sys.executable, "-c", script, data_dir],
        cwd=ROOT,
        env=dict(os.environ, PYTHONPATH=str(ROOT / "src")),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        credentials = json.loads(process.stdout.readline())
        for _ in range(100):
            try:
                if httpx.get(url + "/api/health", timeout=0.5).status_code == 200:
                    break
            except httpx.TransportError:
                time.sleep(0.1)
        else:
            raise AssertionError("Disposable browser server did not start")
        yield credentials
    finally:
        process.terminate()
        process.communicate(timeout=10)


def assert_layout(page):
    if not page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"):
        overflow = page.evaluate("""Array.from(document.querySelectorAll('body *'))
            .filter(e => e.getBoundingClientRect().right > innerWidth + 1)
            .slice(0, 12).map(e => [e.tagName, e.id, e.className.baseVal || e.className])""")
        raise AssertionError(("Horizontal overflow", page.viewport_size, overflow))


def set_theme(page, theme):
    if page.locator("html").get_attribute("data-theme") != theme:
        page.locator("#theme-toggle").click()
    expect(page.locator("html")).to_have_attribute("data-theme", theme)
