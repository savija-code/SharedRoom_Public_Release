import asyncio
import errno
import io
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from types import SimpleNamespace

import pytest
from conftest import join_guest, login_host
from fastapi.testclient import TestClient
from starlette.datastructures import UploadFile

from sharedroom.app import create_app
from sharedroom.auth import COOKIE_NAME
from sharedroom.storage import Storage


def assert_clean(app):
    assert not list((app.state.settings.data_dir / "temp").iterdir())
    assert not list((app.state.settings.data_dir / "uploads").iterdir())
    assert not list((app.state.settings.data_dir / "meta").glob("*.part"))
    assert app.state.storage.active_uploads == 0


def test_declared_request_cap_before_parser(client, app, monkeypatch):
    join_guest(client, app)

    def unexpected_parse(*args, **kwargs):
        raise AssertionError("Parser must not run")

    monkeypatch.setattr("sharedroom.routes.files.LocalMultipartParser", unexpected_parse)
    result = client.post(
        "/api/files",
        content=b"x",
        headers={
            "Content-Type": "multipart/form-data; boundary=x",
            "Content-Length": "9999999",
        },
    )
    assert result.status_code == 413
    assert_clean(app)


def test_large_multipart_headers_rejected_before_unbounded_buffering(client, app):
    join_guest(client, app)
    result = client.post("/api/files", files={"file": ("x" * 20000, b"small file")})
    assert result.status_code == 400
    assert_clean(app)


async def raw_upload(app, client, chunks, *, disconnect=False, stall=False):
    messages = []
    scope = {
        "type": "http",
        "http_version": "1.1",
        "asgi": {"version": "3.0"},
        "scheme": "http",
        "method": "POST",
        "path": "/api/files",
        "raw_path": b"/api/files",
        "query_string": b"",
        "root_path": "",
        "server": ("127.0.0.1", 8765),
        "client": ("127.0.0.1", 42000),
        "headers": [
            (b"host", b"127.0.0.1:8765"),
            (b"content-type", b"multipart/form-data; boundary=test"),
            (b"x-sharedroom-request", b"1"),
            (b"x-csrf-token", client.headers["X-CSRF-Token"].encode()),
            (b"cookie", f"{COOKIE_NAME}={client.cookies[COOKIE_NAME]}".encode()),
        ],
    }
    remaining = iter(chunks)

    async def receive():
        try:
            return {"type": "http.request", "body": next(remaining), "more_body": True}
        except StopIteration:
            if stall:
                await asyncio.Event().wait()
            if disconnect:
                return {"type": "http.disconnect"}
            return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        messages.append(message)

    await app(scope, receive, send)
    status = next(
        message["status"] for message in messages if message["type"] == "http.response.start"
    )
    body = b"".join(message.get("body", b"") for message in messages)
    return status, json.loads(body)


def test_chunked_ingress_limit_no_content_length(client, app):
    join_guest(client, app)
    header = b'--test\r\nContent-Disposition: form-data; name="file"; filename="huge.bin"\r\n\r\n'
    chunks = [header] + [b"x" * 16384] * 6
    status, result = asyncio.run(raw_upload(app, client, chunks))
    assert status == 413 and result["error"]["code"] == "REQUEST_TOO_LARGE"
    assert_clean(app)


def test_disconnect_during_multipart_closes_spool(client, app):
    join_guest(client, app)
    header = b'--test\r\nContent-Disposition: form-data; name="file"; filename="broken.bin"\r\n\r\n'
    status, _ = asyncio.run(raw_upload(app, client, [header, b"x" * 300], disconnect=True))
    assert status == 400
    assert_clean(app)


@pytest.mark.parametrize(
    "payload", [[], [("wrong", ("x", b"x"))], [("file", ("x", b"x")), ("file", ("y", b"y"))]]
)
def test_exactly_one_file(client, app, payload):
    join_guest(client, app)
    assert client.post("/api/files", files=payload).status_code == 400
    assert_clean(app)


def test_quota_race_cannot_overcommit(settings, monkeypatch):
    app = create_app(replace(settings, max_total_bytes=600))
    with TestClient(app, base_url="http://127.0.0.1:8765") as client:
        client.headers["X-SharedRoom-Request"] = "1"
        join_guest(client, app)
        barrier = threading.Barrier(2)
        original = app.state.storage.save_upload

        def concurrent_save(*args):
            barrier.wait(timeout=5)
            return original(*args)

        monkeypatch.setattr(app.state.storage, "save_upload", concurrent_save)
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(client.post, "/api/files", files={"file": ("same", b"x" * 400)})
                for _ in range(2)
            ]
            statuses = sorted(future.result().status_code for future in futures)
        assert statuses == [201, 409]
        assert app.state.storage.usage()["used_bytes"] == 400
        assert not list((settings.data_dir / "temp").iterdir())


def test_upload_slot_limit(client, app):
    join_guest(client, app)
    app.state.storage.begin_upload(100)
    app.state.storage.begin_upload(100)
    try:
        assert client.post("/api/files", files={"file": ("x", b"x")}).status_code == 429
    finally:
        app.state.storage.end_upload()
        app.state.storage.end_upload()


def test_disk_space_before_parse(client, app, monkeypatch):
    join_guest(client, app)
    monkeypatch.setattr(
        "sharedroom.storage.shutil.disk_usage", lambda path: SimpleNamespace(free=0)
    )
    result = client.post("/api/files", files={"file": ("x", b"x")})
    assert result.status_code == 507
    assert_clean(app)


@pytest.mark.parametrize(
    "error,expected",
    [
        (OSError(errno.ENOSPC, "private disk path"), 507),
        (PermissionError("private disk path"), 503),
    ],
)
def test_atomic_metadata_failure_rolls_back(client, app, monkeypatch, error, expected):
    join_guest(client, app)

    def cannot_save(record):
        raise error

    monkeypatch.setattr(app.state.storage.metadata, "save", cannot_save)
    result = client.post("/api/files", files={"file": ("x", b"x")})
    assert result.status_code == expected
    assert "private disk path" not in result.text
    assert_clean(app)


def test_active_download_blocks_delete(client, app):
    login_host(client, app)
    record = client.post("/api/files", files={"file": ("x", b"contents")}).json()
    _, stream = app.state.storage.open_download(record["id"])
    try:
        assert client.delete(f"/api/files/{record['id']}").status_code == 409
        assert app.state.storage.find(record["id"])
    finally:
        app.state.storage.close_download(record["id"], stream)
    assert client.delete(f"/api/files/{record['id']}").status_code == 200


def test_rotation_prevents_inflight_commit(client, app, monkeypatch):
    join_guest(client, app)
    original = app.state.storage.save_upload

    def rotated_before_commit(*args):
        app.state.auth.rotate()
        return original(*args)

    monkeypatch.setattr(app.state.storage, "save_upload", rotated_before_commit)
    assert client.post("/api/files", files={"file": ("x", b"x")}).status_code == 401
    assert_clean(app)


def test_second_process_storage_lock(settings):
    first = Storage(settings)
    try:
        with pytest.raises(ValueError, match="locked"):
            Storage(settings)
    finally:
        first.close()
    reopened = Storage(settings)
    reopened.close()


def test_recovery_preserves_committed_and_unrelated(settings):
    first = Storage(settings)
    record = first.save_upload(
        UploadFile(filename="kept", file=io.BytesIO(b"kept")), "Guest", lambda: None
    )
    first.close()
    (settings.data_dir / "temp" / ("a" * 32 + ".part")).write_bytes(b"incomplete")
    unrelated = settings.data_dir / "temp" / "user-note.txt"
    unrelated.write_text("keep me")
    orphan = settings.data_dir / "uploads" / ("b" * 32)
    orphan.write_bytes(b"incomplete")
    corrupt_id = "c" * 32
    corrupt_blob = settings.data_dir / "uploads" / corrupt_id
    corrupt_blob.write_bytes(b"recover manually")
    (settings.data_dir / "meta" / f"{corrupt_id}.json").write_text("invalid")
    recovered = Storage(settings)
    try:
        assert [item.id for item in recovered.records()] == [record.id]
        assert not orphan.exists()
        assert unrelated.read_text() == "keep me"
        assert corrupt_blob.read_bytes() == b"recover manually"
        assert not list((settings.data_dir / "temp").glob("*.part"))
    finally:
        recovered.close()
