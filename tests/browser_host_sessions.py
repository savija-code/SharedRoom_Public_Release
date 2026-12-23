"""Phase 1 UI checks on a disposable server; no private room or user data is touched."""

import tempfile
from pathlib import Path

import httpx
from browser_support import assert_layout, running_server, set_theme
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / ".qa" / "host-sessions"
URL = "http://127.0.0.1:18769"
ROSTER_PATTERN = "**/api/admin/status?include_sessions=true"
MOBILE_UA = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/130.0 Mobile Safari/537.36"
NAME = "<img src=x onerror=alert(1)>"
CREDIT = "Designed & Developed by Savija Rumeth"
SERVER = """
import json, sys, uvicorn
from sharedroom.app import create_app
from sharedroom.config import Settings
app = create_app(Settings(data_dir=sys.argv[1], host='127.0.0.1', port=18769,
                          max_file_bytes=1048576, max_total_bytes=8388608))
print(json.dumps({'code': app.state.auth.room_code, 'token': app.state.auth.admin_token}),
      flush=True)
uvicorn.run(app, host='127.0.0.1', port=18769, proxy_headers=False,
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
    with tempfile.TemporaryDirectory(prefix="sharedroom-host-sessions-") as temporary:
        with running_server(SERVER, temporary, URL) as credentials:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                host = browser.new_context(viewport={"width": 1440, "height": 1000})
                guest = browser.new_context(user_agent=MOBILE_UA)
                host_page = host.new_page()
                guest_page = guest.new_page()
                errors, external = [], []
                for page in [host_page, guest_page]:
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.on(
                        "request",
                        lambda request: (
                            external.append(request.url)
                            if not request.url.startswith(URL)
                            else None
                        ),
                    )
                guest_page.goto(URL)
                expect(guest_page.locator("#join-view")).to_be_visible()
                expect(guest_page.locator(".developer-credit")).to_have_text(CREDIT)
                guest_page.locator("#room-code").fill(credentials["code"])
                guest_page.locator("#display-name").fill(NAME)
                guest_page.locator("#join-submit").click()
                expect(guest_page.locator("#room-view")).to_be_visible()
                expect(guest_page.locator("#recent-sessions-open")).to_be_hidden()
                # A forced client-side click still cannot enable the host-only UI.
                guest_page.locator("#recent-sessions-open").evaluate("node => node.click()")
                expect(guest_page.locator("#sessions-dialog")).to_be_hidden()
                response = guest.request.get(URL + "/api/admin/status?include_sessions=true")
                assert response.status == 403 and "sessions" not in response.json()
                expect(guest_page.locator("#sessions-list")).to_be_empty()
                assert httpx.get(URL + "/api/admin/status?include_sessions=true").status_code == 401

                host_page.goto(URL)
                host_page.locator("#host-login-open").click()
                host_page.locator("#host-token").fill(credentials["token"])
                host_page.locator("#host-login-form button").click()
                trigger = host_page.get_by_role("button", name="View recently active sessions")
                expect(trigger).to_be_visible()
                expect(host_page.locator("#host-recent-count")).to_have_text("2")
                modal = host_page.get_by_role("dialog", name="Connected Sessions", exact=True)
                loading_seen = []

                def check_initial_loading(route):
                    assert host_page.locator("#sessions-feedback").is_visible()
                    loading_seen.append(True)
                    route.continue_()

                host.route(ROSTER_PATTERN, check_initial_loading, times=1)
                trigger.focus()
                host_page.keyboard.press("Enter")
                expect(modal).to_be_visible()
                expect(host_page.locator("#sessions-heading")).to_be_focused()
                expect(host_page.locator(".session-row")).to_have_count(2)
                assert loading_seen
                expect(host_page.locator(".session-row.is-host .session-role")).to_have_text("Host")
                guest_row = host_page.locator(".session-row:not(.is-host)")
                expect(guest_row.locator(".session-name")).to_have_text(NAME)
                expect(guest_row.locator(".session-role")).to_have_text("Guest")
                expect(guest_row.locator(".session-device-label")).to_have_text("Mobile · Chrome")
                assert host_page.locator("#sessions-list img").count() == 0
                assert host_page.locator("#sessions-list [data-session-id]").count() == 0
                for _ in range(8):
                    host_page.keyboard.press("Tab")
                    assert host_page.evaluate(
                        "document.querySelector('#sessions-dialog').contains(document.activeElement)"
                    )

                # Existing 8-second status poll updates rows without a loading flash.
                def check_live_refresh(route):
                    assert not host_page.locator("#sessions-feedback").is_visible()
                    assert host_page.locator(".session-row").count() == 2
                    route.continue_()

                host.route(ROSTER_PATTERN, check_live_refresh, times=1)
                with host_page.expect_response(
                    lambda response: "include_sessions=true" in response.url, timeout=12000
                ):
                    host_page.wait_for_function(
                        "document.querySelector('#sessions-updated').textContent.length > 0"
                    )
                expect(host_page.locator("#host-recent-count")).to_have_text("2")
                host_page.keyboard.press("Escape")
                expect(modal).to_be_hidden()
                expect(trigger).to_be_focused()
                expect(host_page.locator("#sessions-list")).to_be_empty()

                for width in [320, 375, 768, 1440]:
                    host_page.set_viewport_size({"width": width, "height": 900})
                    guest_page.set_viewport_size({"width": width, "height": 900})
                    for theme in ["dark", "light"]:
                        set_theme(host_page, theme)
                        set_theme(guest_page, theme)
                        assert_layout(guest_page)
                        expect(guest_page.locator(".developer-credit")).to_have_text(CREDIT)
                        host_page.bring_to_front()
                        trigger.click()
                        expect(host_page.locator(".session-row")).to_have_count(2)
                        expect(host_page.locator(".skip-link")).to_be_hidden()
                        assert_layout(host_page)
                        assert modal.evaluate("node => node.scrollWidth <= node.clientWidth")
                        capture(host_page, f"sessions-{theme}-{width}")
                        host_page.get_by_role("button", name="Close Connected Sessions").click()
                        expect(trigger).to_be_focused()

                # Controlled UI-only snapshots exercise empty and aging states. The
                # real backend's Host request normally keeps the Host itself recent.
                def empty_snapshot(route):
                    original = route.fetch()
                    body = original.json()
                    body["sessions"] = []
                    body["recent_sessions"] = 0
                    route.fulfill(response=original, json=body)

                host.route(ROSTER_PATTERN, empty_snapshot)
                trigger.click()
                expect(host_page.locator("#sessions-empty")).to_be_visible()
                expect(host_page.locator("#host-recent-count")).to_have_text("0")
                capture(host_page, "sessions-empty")
                host.unroute(ROSTER_PATTERN, empty_snapshot)

                def aging_snapshot(route):
                    original = route.fetch()
                    body = original.json()
                    for row in body["sessions"]:
                        if row["role"] == "guest":
                            row["last_seen_seconds_ago"] = 59.5
                    route.fulfill(response=original, json=body)

                host.route(ROSTER_PATTERN, aging_snapshot)
                host_page.locator("#sessions-refresh").click()
                expect(host_page.locator(".session-row")).to_have_count(2)
                expect(host_page.locator(".session-row")).to_have_count(1, timeout=4000)
                expect(host_page.locator("#host-recent-count")).to_have_text("1")
                host.unroute(ROSTER_PATTERN, aging_snapshot)

                def unavailable(route):
                    route.fulfill(
                        status=503, json={"error": {"code": "UNAVAILABLE", "message": "Try again."}}
                    )

                host.route(ROSTER_PATTERN, unavailable)
                host_page.locator("#sessions-refresh").click()
                expect(host_page.locator("#sessions-error")).to_be_visible()
                expect(host_page.locator(".session-row")).to_have_count(0)
                expect(host_page.locator("#host-recent-count")).to_have_text("—")
                capture(host_page, "sessions-error")
                host.unroute(ROSTER_PATTERN, unavailable)
                host_page.locator("#sessions-refresh").click()
                expect(host_page.locator(".session-row")).to_have_count(2)
                expect(host_page.locator("#sessions-error")).to_be_hidden()
                host_page.mouse.click(4, 4)
                expect(modal).to_be_hidden()
                expect(trigger).to_be_focused()
                trigger.click()
                expect(host_page.locator(".session-row")).to_have_count(2)
                host.clear_cookies()
                host_page.locator("#sessions-refresh").click()
                expect(host_page.locator("#join-view")).to_be_visible()
                expect(modal).to_be_hidden()
                expect(host_page.locator("#sessions-list")).to_be_empty()
                assert not errors, errors
                assert not external, external
                browser.close()
            print("PASS Phase 1 browser: card/modal, host-only data, safe names, live refresh,")
            print("keyboard/focus/close, loading/empty/error, aging counts, expiry, exact footer.")
            print("PASS dark/light layouts at 320/375/768/1440px with disposable sessions.")


if __name__ == "__main__":
    main()
