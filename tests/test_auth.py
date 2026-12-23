import time

import pytest
from conftest import join_guest, login_host
from fastapi.testclient import TestClient

from sharedroom.auth import COOKIE_NAME


def test_join_cookie_session_logout(client, app):
    response = client.post("/api/auth/join", json={"code": app.state.auth.room_code})
    assert response.status_code == 200
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie and "Max-Age=7200" in cookie
    session = client.get("/api/auth/session").json()
    assert session["role"] == "guest" and session["csrf_token"]
    client.headers["X-CSRF-Token"] = session["csrf_token"]
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/session").status_code == 401


def test_wrong_code_throttled(client, app):
    wrong = "AAAAAAAA" if app.state.auth.room_code != "AAAAAAAA" else "BBBBBBBB"
    for _ in range(5):
        assert client.post("/api/auth/join", json={"code": wrong}).status_code == 401
    assert client.post("/api/auth/join", json={"code": wrong}).status_code == 429


@pytest.mark.parametrize(
    "route,method",
    [
        ("/api/files", "get"),
        ("/api/files", "post"),
        ("/api/files/" + "a" * 32 + "/download", "get"),
        ("/api/admin/status", "get"),
        ("/api/admin/qr", "get"),
    ],
)
def test_unauthorized(client, route, method):
    assert getattr(client, method)(route).status_code == 401


def test_expired_session(client, app):
    join_guest(client, app)
    app.state.auth.sessions[client.cookies[COOKIE_NAME]].last_seen = time.monotonic() - 7201
    assert client.get("/api/files").status_code == 401


def test_remote_host_login_rejected(app):
    with TestClient(app, base_url="http://127.0.0.1:8765", client=("192.0.2.4", 40000)) as remote:
        result = remote.post(
            "/api/admin/login",
            json={"token": app.state.auth.admin_token},
            headers={"X-SharedRoom-Request": "1", "X-Forwarded-For": "127.0.0.1"},
        )
        assert result.status_code == 403


def test_guest_cannot_admin(client, app):
    join_guest(client, app)
    assert client.get("/api/admin/status").status_code == 403
    assert client.post("/api/admin/rotate-code").status_code == 403
    assert client.delete("/api/files/" + "a" * 32).status_code == 403


def test_no_public_secrets(client, app):
    for route in ["/", "/api/health", "/api/room"]:
        response = client.get(route)
        assert app.state.auth.room_code not in response.text
        assert app.state.auth.admin_token not in response.text


def test_rotation_revokes_only_guests(client, app):
    join_guest(client, app)
    guest_id = client.cookies[COOKIE_NAME]
    old_code = app.state.auth.room_code
    login_host(client, app)
    assert client.post("/api/admin/rotate-code").status_code == 200
    assert app.state.auth.room_code != old_code
    assert guest_id not in app.state.auth.sessions
    assert client.get("/api/auth/session").json()["role"] == "host"
