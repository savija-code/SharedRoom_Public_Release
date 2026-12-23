"""Opt-in real-browser verification against a disposable local server.

Run: python tests/browser_smoke.py
Requires the optional [browser] dependency and `python -m playwright install chromium`.
Screenshots are masked, disposable, and ignored by Git.
"""

import tempfile
from pathlib import Path

from browser_support import assert_layout, running_server, set_theme
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / ".qa" / "screenshots"
URL = "http://127.0.0.1:18766"
SERVER = """
import json, sys
import uvicorn
from sharedroom.app import create_app
from sharedroom.config import Settings
app = create_app(Settings(data_dir=sys.argv[1], host='127.0.0.1', port=18766,
                          max_file_bytes=1048576, max_total_bytes=8388608))
print(json.dumps({'code': app.state.auth.room_code, 'token': app.state.auth.admin_token}),
      flush=True)
uvicorn.run(app, host='127.0.0.1', port=18766, proxy_headers=False,
            access_log=False, log_level='critical')
"""


def screenshot(page, label):
    page.screenshot(
        path=str(OUTPUT / f"{label}.png"),
        full_page=True,
        animations="disabled",
        mask=[
            page.locator(
                "#host-room-code, #join-url, #storage-path, #current-url, "
                "#join-qr, #interface-select"
            )
        ],
    )


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sharedroom-browser-") as temporary:
        with running_server(SERVER, temporary, URL) as credentials:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                context = browser.new_context(
                    viewport={"width": 1440, "height": 1000}, accept_downloads=True
                )
                page = context.new_page()
                errors, external, console_errors = [], [], []
                page.on(
                    "console",
                    lambda message: (
                        console_errors.append(message.text) if message.type == "error" else None
                    ),
                )
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on(
                    "request",
                    lambda req: external.append(req.url) if not req.url.startswith(URL) else None,
                )
                page.goto(URL)
                try:
                    expect(page.locator("#join-view")).to_be_visible()
                except AssertionError:
                    print("Browser initialization errors:", errors)
                    print("Browser console errors:", console_errors)
                    print("Browser document:", page.locator("#boot-status").inner_text())
                    raise
                for width in [320, 360, 390, 768, 1024, 1440]:
                    page.set_viewport_size({"width": width, "height": 1000})
                    for theme in ["dark", "light"]:
                        set_theme(page, theme)
                        assert_layout(page)
                        if width in [390, 768, 1440]:
                            screenshot(page, f"join-{theme}-{width}")
                page.locator("#room-code").fill(credentials["code"])
                page.locator("#display-name").fill("Browser test")
                page.locator("#join-submit").click()
                expect(page.locator("#room-view")).to_be_visible()
                expect(page.locator("#empty-state")).to_be_visible()
                expect(page.locator("#host-panel")).to_be_hidden()
                for width in [390, 768, 1440]:
                    page.set_viewport_size({"width": width, "height": 1000})
                    for theme in ["dark", "light"]:
                        set_theme(page, theme)
                        screenshot(page, f"empty-{theme}-{width}")
                        assert_layout(page)
                payload = b"SharedRoom browser round-trip\n"
                page.locator("#file-input").set_input_files(
                    [
                        {"name": "Transfer notes.txt", "mimeType": "text/plain", "buffer": payload},
                        {
                            "name": "A second document.txt",
                            "mimeType": "text/plain",
                            "buffer": b"second",
                        },
                    ]
                )
                expect(page.locator('.transfer-row[data-state="complete"]')).to_have_count(2)
                expect(page.locator(".file-row")).to_have_count(2)
                with page.expect_download() as download:
                    page.get_by_role("link", name="Download Transfer notes.txt", exact=True).click()
                assert Path(download.value.path()).read_bytes() == payload
                page.locator("#file-search").fill("Transfer notes")
                expect(page.locator(".file-row")).to_have_count(1)
                page.locator("#file-search").fill("")
                expect(page.locator(".file-row")).to_have_count(2)
                page.locator("#file-input").set_input_files(
                    {
                        "name": "Over the limit.bin",
                        "mimeType": "application/octet-stream",
                        "buffer": b"x" * 1048577,
                    }
                )
                expect(page.locator('.transfer-row[data-state="error"]')).to_have_count(1)
                for width in [320, 360, 390, 768, 1024, 1440]:
                    page.set_viewport_size({"width": width, "height": 1000})
                    for theme in ["dark", "light"]:
                        set_theme(page, theme)
                        assert_layout(page)
                        if width in [390, 768, 1440]:
                            screenshot(page, f"guest-{theme}-{width}")
                # Repeated refresh preserves the focused native download link.
                link = page.get_by_role("link", name="Download Transfer notes.txt", exact=True)
                link.focus()
                page.evaluate("document.querySelector('#refresh-files').click()")
                expect(link).to_be_focused()
                page.locator("#logout").click()
                expect(page.locator("#join-view")).to_be_visible()
                page.locator("#host-login-open").click()
                page.locator("#host-token").fill(credentials["token"])
                page.locator("#host-login-form button").click()
                expect(page.locator("#host-panel")).to_be_visible()
                expect(page.locator("#host-room-code")).not_to_be_empty()
                expect(page.locator(".delete-button")).to_have_count(2)
                for width in [320, 360, 390, 768, 1024, 1440]:
                    page.set_viewport_size({"width": width, "height": 1000})
                    for theme in ["dark", "light"]:
                        set_theme(page, theme)
                        assert_layout(page)
                        if width in [390, 768, 1440]:
                            screenshot(page, f"host-{theme}-{width}")
                page.get_by_role("button", name="Delete Transfer notes.txt", exact=True).click()
                expect(page.locator("#confirm-dialog")).to_be_visible()
                page.locator("#confirm-cancel").click()
                expect(page.locator(".file-row")).to_have_count(2)
                page.get_by_role("button", name="Delete Transfer notes.txt", exact=True).click()
                page.locator("#confirm-accept").click()
                expect(page.locator(".file-row")).to_have_count(1)
                old_code = page.locator("#host-room-code").inner_text()
                page.locator("#host-management").evaluate("node => node.open = true")
                page.locator("#rotate-code").click()
                page.locator("#confirm-accept").click()
                expect(page.locator("#host-room-code")).not_to_have_text(old_code)

                # A transport failure stays visible and retries only on an explicit click.
                def reject_upload(route):
                    if route.request.method == "POST":
                        route.abort("failed")
                    else:
                        route.continue_()

                context.route("**/api/files", reject_upload)
                page.locator("#file-input").set_input_files(
                    {
                        "name": "Retry after interruption.txt",
                        "mimeType": "text/plain",
                        "buffer": b"explicit retry",
                    }
                )
                retry_row = page.locator(".transfer-row").filter(
                    has=page.locator(".transfer-name", has_text="Retry after interruption.txt")
                )
                expect(retry_row).to_have_attribute("data-state", "error")
                context.unroute("**/api/files", reject_upload)
                retry_row.get_by_role("button", name="Retry Retry after interruption.txt").click()
                expect(retry_row).to_have_attribute("data-state", "complete")
                # Throttle a real request so Cancel runs before all bytes are sent.
                network = context.new_cdp_session(page)
                network.send("Network.enable")
                network.send(
                    "Network.emulateNetworkConditions",
                    {
                        "offline": False,
                        "latency": 100,
                        "downloadThroughput": -1,
                        "uploadThroughput": 8192,
                    },
                )
                page.locator("#file-input").set_input_files(
                    {
                        "name": "Cancel this transfer.txt",
                        "mimeType": "text/plain",
                        "buffer": b"x" * (512 * 1024),
                    }
                )
                cancel_row = page.locator(".transfer-row").filter(
                    has=page.locator(".transfer-name", has_text="Cancel this transfer.txt")
                )
                cancel_row.get_by_role("button", name="Cancel Cancel this transfer.txt").click()
                expect(cancel_row).to_have_attribute("data-state", "canceled")
                network.send(
                    "Network.emulateNetworkConditions",
                    {
                        "offline": False,
                        "latency": 0,
                        "downloadThroughput": -1,
                        "uploadThroughput": -1,
                    },
                )
                network.detach()
                cancel_row.get_by_role("button", name="Retry Cancel this transfer.txt").click()
                expect(cancel_row).to_have_attribute("data-state", "complete")
                assert page.evaluate("Object.keys(localStorage)") == ["sharedroom-theme"]
                context.set_offline(True)
                page.locator("#refresh-files").click()
                expect(page.locator("#connection-banner")).to_be_visible()
                context.set_offline(False)
                expect(page.locator("#connection-banner")).to_be_hidden()
                assert not errors, errors
                assert not external, external
                browser.close()
            print("PASS browser UI: join, empty, multi-upload, native download, search, errors,")
            print(
                "host login, deletion confirmation, rotation, cancel/retry, focus, "
                "offline/reconnect, no external requests."
            )
            print("PASS both themes at 320/360/390/768/1024/1440px; masked QA screenshots saved.")


if __name__ == "__main__":
    main()
