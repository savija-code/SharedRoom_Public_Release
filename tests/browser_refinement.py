"""Focused UI regression checks using disposable files and synthetic adapter metadata."""

import tempfile
from pathlib import Path

from browser_support import assert_layout, running_server, set_theme
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / ".qa" / "refinement"
URL = "http://127.0.0.1:18768"
FIRST_URL = "http://192.0.2.10:18768/"
SECOND_URL = "http://198.51.100.20:18768/"
SERVER = """
import json, sys, uvicorn
from sharedroom.app import create_app
from sharedroom.config import Settings
from sharedroom import network
app = create_app(Settings(data_dir=sys.argv[1], host='127.0.0.1', port=18768,
                          max_file_bytes=1048576, max_total_bytes=8388608))
app.state.join_urls = ['http://192.0.2.10:18768/', 'http://198.51.100.20:18768/']
network.windows_interface_details = lambda: [
    {'ip': '192.0.2.10', 'name': 'Test virtual adapter', 'hardware': False, 'type': 6,
     'connected': True, 'gateway': False, 'metric': 5},
    {'ip': '198.51.100.20', 'name': 'Test Wi-Fi adapter', 'hardware': True, 'type': 71,
     'connected': True, 'gateway': True, 'metric': 50},
]
print(json.dumps({'code': app.state.auth.room_code, 'token': app.state.auth.admin_token}),
      flush=True)
uvicorn.run(app, host='127.0.0.1', port=18768, proxy_headers=False,
            access_log=False, log_level='critical')
"""


def capture(page, label):
    page.screenshot(
        path=str(OUTPUT / f"{label}.png"),
        full_page=True,
        animations="disabled",
        mask=[
            page.locator(
                "#host-room-code, #join-url, #invite-url-preview, #storage-path, "
                "#current-url, #join-qr, #interface-select"
            )
        ],
    )


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sharedroom-refinement-") as temporary:
        with running_server(SERVER, temporary, URL) as credentials:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                context = browser.new_context(viewport={"width": 1440, "height": 1000})
                page = context.new_page()
                errors, external = [], []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on(
                    "request",
                    lambda request: (
                        external.append(request.url) if not request.url.startswith(URL) else None
                    ),
                )
                page.goto(URL)
                expect(page.locator("#join-view")).to_be_visible()
                # The skip link is available to keyboards without floating over the header.
                skip = page.get_by_role("link", name="Skip to content")
                assert skip.bounding_box()["y"] + skip.bounding_box()["height"] <= 0
                page.keyboard.press("Tab")
                expect(skip).to_be_focused()
                assert skip.bounding_box()["y"] >= 0
                page.keyboard.press("Enter")
                expect(page.locator("#main")).to_be_focused()
                page.locator("#room-code").fill(credentials["code"])
                page.locator("#display-name").fill("QA device")
                page.locator("#join-submit").click()
                expect(page.locator("#room-view")).to_be_visible()
                expect(page.locator("#host-metrics")).to_be_hidden()
                expect(page.locator("#invite-open-header")).to_be_hidden()
                page.locator("#file-input").set_input_files(
                    {
                        "name": "A deliberately long, readable filename for the local room.txt",
                        "mimeType": "text/plain",
                        "buffer": b"UI refinement regression\n",
                    }
                )
                expect(page.locator('.transfer-row[data-state="complete"]')).to_have_count(1)
                expect(page.locator(".file-row")).to_have_count(1)
                page.locator("#file-search").fill("no matching sample")
                expect(page.locator("#empty-title")).to_have_text("No matching files")
                page.locator("#file-search").fill("")
                expect(page.locator(".file-row")).to_have_count(1)
                page.locator("#logout").click()
                page.locator("#host-login-open").click()
                page.locator("#host-token").fill(credentials["token"])
                page.locator("#host-login-form button").click()
                expect(page.locator("#host-metrics")).to_be_visible()
                expect(page.locator("#host-file-count")).to_have_text("1")
                expect(page.locator("#invite-url-preview")).to_have_value(SECOND_URL)
                expect(page.locator("#preferred-interface")).to_contain_text("Recommended Wi-Fi")
                expect(page.locator("#join-qr")).to_have_attribute(
                    "src", "/api/admin/qr?interface=1"
                )
                expect(page.locator("#qr-container")).not_to_have_class("is-loading")
                # Keep the selected URL and QR together; preserve the server's original indices.
                trigger = page.locator("#invite-open-header")
                trigger.focus()
                page.keyboard.press("Enter")
                dialog = page.locator("#invite-dialog")
                expect(dialog).to_be_visible()
                expect(page.locator("#invite-heading")).to_be_focused()
                assert (
                    page.evaluate("getComputedStyle(document.documentElement).overflow") == "hidden"
                )
                for _ in range(16):
                    page.keyboard.press("Tab")
                    assert page.evaluate(
                        "document.querySelector('#invite-dialog').contains(document.activeElement)"
                    )
                page.locator(".interface-options summary").click()
                expect(page.locator("#interface-select option")).to_have_count(2)
                page.locator("#interface-select").select_option("0")
                expect(page.locator("#join-url")).to_have_value(FIRST_URL)
                expect(page.locator("#join-qr")).to_have_attribute(
                    "src", "/api/admin/qr?interface=0"
                )
                expect(page.locator("#invite-interface-label")).to_contain_text("Virtual / VPN")
                expect(page.locator("#invite-url-preview")).to_have_value(FIRST_URL)
                # Refresh leaves an explicit manual choice intact.
                page.keyboard.press("Escape")
                expect(trigger).to_be_focused()
                page.locator("#refresh-files").click()
                expect(page.locator("#invite-url-preview")).to_have_value(FIRST_URL)
                trigger.click()
                expect(page.locator("#interface-select")).to_have_value("0")
                page.locator("#interface-select").select_option("1")
                expect(page.locator("#join-qr")).to_have_attribute(
                    "src", "/api/admin/qr?interface=1"
                )
                page.evaluate("""() => {
                    Object.defineProperty(navigator, 'clipboard', {
                        configurable: true,
                        value: {writeText: async value => { window.copiedTestUrl = value; }}
                    });
                }""")
                page.locator("#copy-url").click()
                expect(page.locator("#invite-feedback")).to_contain_text("Link copied")
                assert page.evaluate("window.copiedTestUrl") == SECOND_URL
                # Exercise HTTP Clipboard fallback, including a clear selectable-text recovery.
                page.evaluate("""() => {
                    Object.defineProperty(navigator, 'clipboard', {
                        configurable: true, value: undefined
                    });
                    document.execCommand = () => false;
                }""")
                page.locator("#copy-url").click()
                expect(page.locator("#invite-feedback")).to_contain_text("Link selected")
                assert page.locator("#join-url").evaluate(
                    "node => node.selectionEnd === node.value.length"
                )
                page.evaluate("document.execCommand = () => true")
                page.locator("#copy-url").click()
                expect(page.locator("#invite-feedback")).to_contain_text("Link copied")
                page.mouse.click(4, 4)
                expect(dialog).to_be_hidden()
                expect(trigger).to_be_focused()
                page.locator("#copy-invite-link").click()
                expect(page.locator("#copy-invite-link")).to_contain_text("Copied")
                for width in [320, 360, 390, 430, 768, 1024, 1440]:
                    page.set_viewport_size({"width": width, "height": 1000})
                    for theme in ["dark", "light"]:
                        set_theme(page, theme)
                        assert_layout(page)
                        capture(page, f"host-{theme}-{width}")
                        trigger.click()
                        expect(dialog).to_be_visible()
                        assert dialog.evaluate("node => node.scrollWidth <= node.clientWidth")
                        capture(page, f"invite-{theme}-{width}")
                        page.keyboard.press("Escape")
                        expect(trigger).to_be_focused()
                page.set_viewport_size({"width": 320, "height": 640})
                trigger.click()
                dialog.evaluate("node => { node.scrollTop = node.scrollHeight; }")
                close_invite = page.get_by_role("button", name="Close invitation")
                expect(close_invite).to_be_in_viewport()
                close_invite.click()
                expect(trigger).to_be_focused()
                page.set_viewport_size({"width": 1440, "height": 1000})
                # The safe default in the destructive dialog is Cancel, including Enter.
                page.locator(".delete-button").click()
                expect(page.locator("#confirm-cancel")).to_be_focused()
                page.keyboard.press("Enter")
                expect(page.locator(".file-row")).to_have_count(1)
                page.locator(".delete-button").click()
                page.locator("#confirm-accept").click()
                expect(page.locator(".file-row")).to_have_count(0)
                expect(page.locator("#host-file-count")).to_have_text("0")
                expect(page.locator("#refresh-files")).to_be_focused()
                page.emulate_media(reduced_motion="reduce")
                assert (
                    page.locator("#theme-toggle").evaluate(
                        "node => getComputedStyle(node).transitionDuration"
                    )
                    == "0s"
                )
                # Reload uses the saved theme before the app restores its host session.
                page.reload()
                expect(page.locator("html")).to_have_attribute("data-theme", "light")
                expect(page.locator("#host-metrics")).to_be_visible()
                assert not errors, errors
                assert not external, external
                browser.close()
            print(
                "PASS refinement: recommended/manual interfaces, QR/link synchronization, "
                "copy fallback,"
            )
            print(
                "modal keyboard/backdrop/focus, safe delete, truthful metrics, "
                "reduced motion, saved theme."
            )
            print("PASS dark/light host and invitation layouts at 320/360/390/430/768/1024/1440px.")


if __name__ == "__main__":
    main()
