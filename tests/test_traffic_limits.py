import asyncio
from dataclasses import replace
from types import SimpleNamespace

import pytest
from conftest import join_guest
from fastapi.testclient import TestClient
from test_resource_limits import assert_clean, raw_upload

from sharedroom.app import create_app
from sharedroom.auth import COOKIE_NAME
from sharedroom.errors import RoomError
from sharedroom.traffic import RequestLimits


def test_rate_bursts_refill_and_client_isolation(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr("sharedroom.traffic.time", SimpleNamespace(monotonic=lambda: clock[0]))
    limits = RequestLimits(max_entries=2)
    for _ in range(2):
        limits.check("list", "one", per_minute=60, burst=2)
    with pytest.raises(RoomError) as result:
        limits.check("list", "one", per_minute=60, burst=2)
    assert result.value.status == 429
    limits.check("list", "two", per_minute=60, burst=2)
    clock[0] = 1.0
    limits.check("list", "one", per_minute=60, burst=2)
    limits.check("list", "three", per_minute=60, burst=2)
    assert len(limits.entries) == 2


def test_file_list_rate_is_checked_after_authentication(settings):
    app = create_app(replace(settings, list_requests_per_minute=2))
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        client.headers["X-SharedRoom-Request"] = "1"
        assert client.get("/api/files").status_code == 401
        join_guest(client, app)
        assert client.get("/api/files").status_code == 200
        assert client.get("/api/files").status_code == 200
        response = client.get("/api/files")
        assert response.status_code == 429
        assert response.json()["error"]["code"] == "REQUEST_RATE_LIMIT"


def test_successful_join_rate_limits_session_churn(settings):
    app = create_app(replace(settings, join_requests_per_minute=2))
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        client.headers["X-SharedRoom-Request"] = "1"
        payload = {"code": app.state.auth.room_code}
        assert client.post("/api/auth/join", json=payload).status_code == 200
        assert client.post("/api/auth/join", json=payload).status_code == 200
        assert client.post("/api/auth/join", json=payload).status_code == 429


def test_download_limits_release_slots_and_preserve_bytes(settings):
    app = create_app(replace(settings, max_downloads=2, max_downloads_per_session=1))
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        client.headers["X-SharedRoom-Request"] = "1"
        join_guest(client, app)
        record = client.post("/api/files", files={"file": ("one.bin", b"exact bytes")}).json()
        file_id = record["id"]
        session_id = client.cookies[COOKIE_NAME]
        storage = app.state.storage
        _, first = storage.open_download(file_id, session_id)
        _, second = storage.open_download(file_id, "another-session")
        try:
            assert client.get(f"/api/files/{file_id}/download").status_code == 429
            with pytest.raises(RoomError):
                storage.open_download(file_id, "third-session")
            storage.close_download(file_id, first, session_id)
            downloaded = client.get(f"/api/files/{file_id}/download")
            assert downloaded.status_code == 200 and downloaded.content == b"exact bytes"
            assert session_id not in storage.download_sessions
        finally:
            if not first.closed:
                storage.close_download(file_id, first, session_id)
            storage.close_download(file_id, second, "another-session")
        assert storage.active_downloads == storage.download_sessions == {}


def test_download_start_rate_limit(settings):
    app = create_app(replace(settings, download_requests_per_minute=1))
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        client.headers["X-SharedRoom-Request"] = "1"
        join_guest(client, app)
        record = client.post("/api/files", files={"file": ("one.bin", b"bytes")}).json()
        url = f"/api/files/{record['id']}/download"
        assert client.get(url).status_code == 200
        assert client.get(url).status_code == 429


def test_stalled_upload_closes_spool_and_releases_slot(settings, monkeypatch):
    from sharedroom import multipart

    spools = []
    original = multipart.SpooledTemporaryFile

    def track(*args, **kwargs):
        spool = original(*args, **kwargs)
        spools.append(spool)
        return spool

    monkeypatch.setattr(multipart, "SpooledTemporaryFile", track)
    app = create_app(replace(settings, upload_idle_seconds=0.02))
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        client.headers["X-SharedRoom-Request"] = "1"
        join_guest(client, app)
        header = b'--test\r\nContent-Disposition: form-data; name="file"; filename="stall"\r\n\r\nx'
        status, result = asyncio.run(raw_upload(app, client, [header], stall=True))
        assert status == 408 and result["error"]["code"] == "UPLOAD_STALLED"
        assert spools and all(spool.closed for spool in spools)
        assert_clean(app)
        assert client.post("/api/files", files={"file": ("works", b"ok")}).status_code == 201


def test_rotation_stops_upload_while_multipart_is_still_arriving(client, app):
    join_guest(client, app)

    def body():
        yield b'--test\r\nContent-Disposition: form-data; name="file"; filename="revoked"\r\n\r\nx'
        app.state.auth.rotate()
        yield b"remaining\r\n--test--\r\n"

    status, _ = asyncio.run(raw_upload(app, client, body()))
    assert status == 401
    assert_clean(app)
