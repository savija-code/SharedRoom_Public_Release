import json
from types import SimpleNamespace

import pytest
from conftest import login_host
from fastapi.testclient import TestClient

from sharedroom import auth as auth_module
from sharedroom.auth import COOKIE_NAME, RECENT_ACTIVITY_SECONDS, AuthManager, classify_user_agent

ROSTER = "/api/admin/status?include_sessions=true"
MOBILE_UA = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/130.0 Mobile Safari/537.36"
DESKTOP_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130.0 Safari/537.36 Edg/130.0"


@pytest.fixture
def monotonic_clock(monkeypatch):
    clock = SimpleNamespace(now=10000.0)
    monkeypatch.setattr(auth_module, "time", SimpleNamespace(monotonic=lambda: clock.now))
    return clock


def test_host_roster_has_only_safe_fields_and_matches_count(client, app):
    guest = app.state.auth.create("guest", "Phone", user_agent=MOBILE_UA)
    client.headers["User-Agent"] = DESKTOP_UA
    login_host(client, app)
    response = client.get(ROSTER)
    assert response.status_code == 200
    body = response.json()
    rows = body["sessions"]
    assert len(rows) == body["recent_sessions"] == 2
    assert body["recent_window_seconds"] == RECENT_ACTIVITY_SECONDS == 60
    assert [row["role"] for row in rows] == ["host", "guest"]
    assert rows[0]["device_category"] == "Desktop" and rows[0]["browser_family"] == "Edge"
    assert rows[1]["display_name"] == "Phone"
    assert rows[1]["device_category"] == "Mobile" and rows[1]["browser_family"] == "Chrome"
    for row in rows:
        assert set(row) == {
            "display_name",
            "role",
            "device_category",
            "browser_family",
            "last_seen_seconds_ago",
            "activity",
        }
        assert row["activity"] == "recent" and 0 <= row["last_seen_seconds_ago"] < 60
    serialized = json.dumps(rows)
    for secret in [
        guest.id,
        guest.csrf,
        client.cookies[COOKIE_NAME],
        app.state.auth.admin_token,
        MOBILE_UA,
        DESKTOP_UA,
        "127.0.0.1",
    ]:
        assert secret not in serialized
    assert "user_agent" not in vars(guest)
    ordinary = client.get("/api/admin/status").json()
    assert "sessions" not in ordinary and ordinary["recent_sessions"] == len(rows)


def test_unauthenticated_and_guest_cannot_read_roster(client, app):
    assert client.get(ROSTER).status_code == 401
    response = client.post(
        "/api/auth/join",
        json={"code": app.state.auth.room_code, "display_name": "Host"},
        headers={"User-Agent": MOBILE_UA},
    )
    assert response.status_code == 200
    response = client.get(ROSTER)
    assert response.status_code == 403
    assert "sessions" not in response.json() and "Host" not in response.text
    guest = app.state.auth.sessions[client.cookies[COOKIE_NAME]]
    assert guest.role == "guest" and guest.display_name == "Host"


def test_remote_host_cookie_cannot_read_roster(app):
    host = app.state.auth.create("host", "Host")
    with TestClient(app, base_url="http://127.0.0.1:8765", client=("192.0.2.10", 40000)) as remote:
        remote.cookies.set(COOKIE_NAME, host.id)
        result = remote.get(ROSTER, headers={"X-Forwarded-For": "127.0.0.1"})
        assert result.status_code == 403
        assert set(result.json()) == {"error"}


def test_recent_boundary_and_expiry_use_same_clock(client, app, monotonic_clock):
    recent = app.state.auth.create("guest", "Recent")
    inactive = app.state.auth.create("guest", "Inactive")
    expired = app.state.auth.create("guest", "Expired")
    recent.last_seen = monotonic_clock.now - 59.999
    inactive.last_seen = monotonic_clock.now - 60
    expired.last_seen = monotonic_clock.now - app.state.settings.session_seconds
    login_host(client, app)
    result = client.get(ROSTER).json()
    assert result["recent_sessions"] == len(result["sessions"]) == 2
    assert {row["display_name"] for row in result["sessions"]} == {"Host", "Recent"}
    assert result["active_sessions"] == 3  # Existing semantics: all unexpired sessions.
    assert expired.id not in app.state.auth.sessions
    assert inactive.id in app.state.auth.sessions
    monotonic_clock.now += 0.001
    result = client.get(ROSTER).json()
    assert result["recent_sessions"] == len(result["sessions"]) == 1
    assert client.get("/api/admin/status").json()["recent_sessions"] == 1


def test_duplicate_labels_are_distinct_but_same_cookie_tabs_count_once(client, app):
    first = app.state.auth.create("guest", "Same name")
    second = app.state.auth.create("guest", "Same name")
    assert first.id != second.id
    login_host(client, app)
    for _ in range(3):
        assert client.get("/api/auth/session").status_code == 200
    result = client.get(ROSTER).json()
    assert result["recent_sessions"] == 3
    assert [row["display_name"] for row in result["sessions"]].count("Same name") == 2


def test_join_captures_only_categories_and_safe_unverified_name(client, app):
    name = '<img src=x onerror="alert(1)">'
    result = client.post(
        "/api/auth/join",
        json={"code": app.state.auth.room_code, "display_name": name},
        headers={"User-Agent": MOBILE_UA},
    )
    assert result.status_code == 200
    guest = app.state.auth.sessions[client.cookies[COOKIE_NAME]]
    assert guest.display_name == name and guest.device_category == "Mobile"
    # Host login in another cookie jar must not replace the guest identity.
    client.cookies.clear()
    login_host(client, app)
    row = next(row for row in client.get(ROSTER).json()["sessions"] if row["role"] == "guest")
    assert row["display_name"] == name and row["browser_family"] == "Chrome"
    for path in ["/", "/api/health", "/api/room"]:
        assert name not in client.get(path).text
    assert not list((app.state.settings.data_dir / "meta").iterdir())
    assert not list((app.state.settings.data_dir / "uploads").iterdir())


def test_admission_does_not_accept_client_role_or_activity_claims(client, app):
    for claim in [{"role": "host"}, {"device_category": "Desktop"}, {"last_seen": 123}]:
        response = client.post("/api/auth/join", json={"code": app.state.auth.room_code, **claim})
        assert response.status_code == 422
    assert not app.state.auth.sessions


def test_empty_fallback_logout_and_rotation(settings, monotonic_clock):
    auth = AuthManager(settings)
    assert auth.activity_snapshot(include_sessions=True)["sessions"] == []
    guest = auth.create("guest", "")
    assert auth.activity_snapshot(include_sessions=True)["sessions"][0]["display_name"] == "Guest"
    auth.revoke(guest.id)
    assert auth.counts()["recent_sessions"] == 0
    auth.create("guest", "Second")
    host = auth.create("host", "Host")
    auth.rotate()
    result = auth.activity_snapshot(include_sessions=True)
    assert result["recent_sessions"] == 1 and result["sessions"][0]["role"] == "host"
    monotonic_clock.now += settings.session_seconds
    assert auth.activity_snapshot(include_sessions=True)["sessions"] == []
    assert host.id not in auth.sessions


@pytest.mark.parametrize(
    "agent,category,browser",
    [
        ("", "Unknown", "Unknown"),
        ("custom client", "Unknown", "Unknown"),
        (MOBILE_UA, "Mobile", "Chrome"),
        (DESKTOP_UA, "Desktop", "Edge"),
        ("Mozilla/5.0 (iPhone) Version/18.0 Mobile Safari/604.1", "Mobile", "Safari"),
        ("Mozilla/5.0 (iPad) Version/18.0 Mobile Safari/604.1", "Tablet", "Safari"),
        ("Mozilla/5.0 (Android 14) Chrome/130.0 Safari/537.36", "Tablet", "Chrome"),
        ("Mozilla/5.0 (X11; Linux x86_64) Firefox/130.0", "Desktop", "Firefox"),
        ("Mozilla/5.0 (iPhone) FxiOS/130.0 Mobile Safari/605.1", "Mobile", "Firefox"),
        ("Mozilla/5.0 (iPhone) EdgiOS/130.0 Mobile Safari/605.1", "Mobile", "Edge"),
        ("Mozilla/5.0 (iPhone) CriOS/130.0 Mobile Safari/605.1", "Mobile", "Chrome"),
        ("Mozilla/5.0 (Macintosh) Version/18.0 Mobile Safari/604.1", "Unknown", "Safari"),
        ("Mozilla/5.0 (Android) Mobile Chrome/130.0 SamsungBrowser/27.0", "Mobile", "Unknown"),
    ],
)
def test_coarse_browser_classification(agent, category, browser):
    assert classify_user_agent(agent) == (category, browser)
