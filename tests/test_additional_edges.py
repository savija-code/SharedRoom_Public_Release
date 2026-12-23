import io
import time
from dataclasses import replace
from urllib.parse import unquote

import pytest
from conftest import join_guest, login_host
from fastapi.testclient import TestClient
from test_resource_limits import assert_clean, raw_upload

from sharedroom.app import create_app
from sharedroom.auth import COOKIE_NAME
from sharedroom.errors import RoomError
from sharedroom.storage import safe_display_name


def test_count_quota(settings):
    app = create_app(replace(settings, max_files=1))
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        client.headers["X-SharedRoom-Request"] = "1"
        join_guest(client, app)
        assert client.post("/api/files", files={"file": ("one", b"1")}).status_code == 201
        result = client.post("/api/files", files={"file": ("two", b"2")})
        assert result.status_code == 409
        assert result.json()["error"]["code"] == "FILE_COUNT_LIMIT"


def test_pagination_search_and_unknown_file(client, app):
    join_guest(client, app)
    for name in ["Alpha.txt", "Beta.txt", "Gamma.txt"]:
        assert client.post("/api/files", files={"file": (name, name.encode())}).status_code == 201
        time.sleep(0.01)
    first = client.get("/api/files?page_size=2").json()
    assert [item["display_name"] for item in first["items"]] == ["Gamma.txt", "Beta.txt"]
    assert (
        client.get("/api/files?page=2&page_size=2").json()["items"][0]["display_name"]
        == "Alpha.txt"
    )
    search = client.get("/api/files?q=ALPHA").json()
    assert search["total"] == 1 and search["room_total"] == 3
    assert client.get("/api/files?page_size=101").status_code == 422
    for file_id in ["not-an-id", "a" * 32, "..%5C..%5Cprivate"]:
        assert client.get(f"/api/files/{file_id}/download").status_code == 404


def test_windows_reserved_and_extension_normalization():
    for name in ["CON", "NUL.txt", "LPT9.dat", "COM1.tar.gz"]:
        safe = safe_display_name(name)
        # Nested extensions are still only a display label, never an actual path.
        assert "/" not in safe and "\\" not in safe
        if name != "COM1.tar.gz":
            assert safe.startswith("_")
    long_name = safe_display_name("a" * 200 + ".jpg")
    assert len(long_name) == 180 and long_name.endswith(".jpg")
    with pytest.raises(RoomError):
        safe_display_name("../..")


def test_unicode_download_filename(client, app):
    join_guest(client, app)
    name = "ගොනුව résumé.txt"
    result = client.post("/api/files", files={"file": (name, b"unicode filename")}).json()
    downloaded = client.get(f"/api/files/{result['id']}/download")
    assert unquote(downloaded.headers["content-disposition"].split("UTF-8''")[1]) == name


def test_missing_external_file_hidden(client, app):
    join_guest(client, app)
    record = client.post("/api/files", files={"file": ("missing", b"missing")}).json()
    (app.state.settings.data_dir / "uploads" / record["id"]).unlink()
    assert client.get("/api/files").json()["total"] == 0
    assert client.get(f"/api/files/{record['id']}/download").status_code == 404


def test_windows_delete_failure_retains_metadata(client, app, monkeypatch):
    login_host(client, app)
    record = client.post("/api/files", files={"file": ("locked", b"locked")}).json()
    from pathlib import Path

    original = Path.unlink

    def locked_unlink(path, *args, **kwargs):
        if path.name == record["id"]:
            raise PermissionError("private path")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", locked_unlink)
    response = client.delete(f"/api/files/{record['id']}")
    assert response.status_code == 409 and "private path" not in response.text
    assert client.get("/api/files").json()["total"] == 1


def test_host_token_throttled(client):
    for _ in range(5):
        assert client.post("/api/admin/login", json={"token": "wrong"}).status_code == 401
    assert client.post("/api/admin/login", json={"token": "wrong"}).status_code == 429


def test_request_marker_and_null_origin_rejected(client, app):
    client.headers.pop("X-SharedRoom-Request")
    assert client.post("/api/auth/join", json={"code": app.state.auth.room_code}).status_code == 403
    client.headers["X-SharedRoom-Request"] = "1"
    assert (
        client.post(
            "/api/auth/join", json={"code": app.state.auth.room_code}, headers={"Origin": "null"}
        ).status_code
        == 403
    )


def test_spooled_disconnect_uses_data_drive_and_closes(settings, monkeypatch):
    import asyncio

    from sharedroom import multipart

    app = create_app(replace(settings, max_file_bytes=2 * 1024 * 1024))
    original = multipart.SpooledTemporaryFile
    spools = []

    def track_spool(*args, **kwargs):
        assert kwargs["dir"] == settings.data_dir / "temp"
        spool = original(*args, **kwargs)
        spools.append(spool)
        return spool

    monkeypatch.setattr(multipart, "SpooledTemporaryFile", track_spool)
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        client.headers["X-SharedRoom-Request"] = "1"
        join_guest(client, app)
        header = b'--test\r\nContent-Disposition: form-data; name="file"; filename="broken"\r\n\r\n'
        chunks = [header] + [b"x" * 65536] * 20
        status, _ = asyncio.run(raw_upload(app, client, chunks, disconnect=True))
        assert status == 400 and spools
        assert all(spool.closed for spool in spools)
        assert_clean(app)


def test_streaming_limit_reads_in_bounded_chunks(client, app):
    join_guest(client, app)

    class CheckedStream(io.BytesIO):
        def read(self, size=-1):
            assert 0 < size <= app.state.settings.chunk_bytes
            return super().read(size)

    from starlette.datastructures import UploadFile

    from sharedroom.errors import RoomError

    upload = UploadFile(filename="bounded", file=CheckedStream(b"x" * 1025))
    with pytest.raises(RoomError) as result:
        app.state.storage.save_upload(upload, "Guest", lambda: None)
    assert result.value.status == 413
    assert_clean(app)


def test_sessions_bounded_and_host_cookie_not_remote(app):
    from starlette.requests import Request

    from sharedroom.auth import require_session
    from sharedroom.errors import RoomError

    host = app.state.auth.create("host", "Host")
    scope = {
        "type": "http",
        "app": app,
        "client": ("192.0.2.10", 40000),
        "headers": [(b"cookie", f"{COOKIE_NAME}={host.id}".encode())],
    }
    with pytest.raises(RoomError) as rejected:
        require_session(Request(scope))
    assert rejected.value.status == 403
    for _ in range(app.state.settings.max_sessions - 1):
        app.state.auth.create("guest", "Guest")
    with pytest.raises(RoomError) as full:
        app.state.auth.create("guest", "Extra")
    assert full.value.status == 503


def test_disconnect_before_download_headers_releases_lease(client, app):
    import asyncio

    from starlette.requests import ClientDisconnect, Request

    from sharedroom.routes.files import download_file

    join_guest(client, app)
    record = client.post("/api/files", files={"file": ("disconnect", b"contents")}).json()
    scope = {
        "type": "http",
        "app": app,
        "asgi": {"version": "3.0", "spec_version": "2.4"},
        "client": ("127.0.0.1", 40000),
        "headers": [(b"cookie", f"{COOKIE_NAME}={client.cookies[COOKIE_NAME]}".encode())],
    }

    async def interrupted_response():
        response = await download_file(record["id"], Request(scope))

        async def disconnected_send(message):
            raise OSError("Client disconnected before receiving headers")

        async def receive():
            return {"type": "http.disconnect"}

        with pytest.raises(ClientDisconnect):
            await response(scope, receive, disconnected_send)

    asyncio.run(interrupted_response())
    assert app.state.storage.active_downloads == {}
    app.state.storage.delete(record["id"])
