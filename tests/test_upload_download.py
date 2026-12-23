import hashlib

import pytest
from conftest import join_guest
from fastapi.testclient import TestClient

from sharedroom.app import create_app


@pytest.mark.parametrize("payload", [b"", b"hello shared room", bytes(range(256)) * 4])
def test_transfer_bytes_and_checksum(client, app, payload):
    join_guest(client, app)
    result = client.post("/api/files", files={"file": ("example.txt", payload)})
    assert result.status_code == 201, result.text
    record = result.json()
    assert record["sha256"] == hashlib.sha256(payload).hexdigest()
    assert record["size_bytes"] == len(payload)
    result = client.get(f"/api/files/{record['id']}/download")
    assert result.content == payload
    assert result.headers["content-type"] == "application/octet-stream"
    assert result.headers["content-disposition"].startswith("attachment;")
    assert result.headers["x-content-type-options"] == "nosniff"
    assert len(client.get("/api/files").json()["items"]) == 1


def test_duplicate_names_preserved(client, app):
    join_guest(client, app)
    first = client.post("/api/files", files={"file": ("same.txt", b"one")}).json()
    second = client.post("/api/files", files={"file": ("same.txt", b"two")}).json()
    assert first["id"] != second["id"]
    assert client.get(f"/api/files/{first['id']}/download").content == b"one"
    assert client.get(f"/api/files/{second['id']}/download").content == b"two"


def test_files_survive_restart_sessions_do_not(settings):
    first_app = create_app(settings)
    with TestClient(first_app, base_url="http://127.0.0.1:8765") as first:
        first.headers["X-SharedRoom-Request"] = "1"
        join_guest(first, first_app)
        record = first.post("/api/files", files={"file": ("persistent.txt", b"persist")}).json()
        cookies = dict(first.cookies)
        code = first_app.state.auth.room_code
    second_app = create_app(settings)
    with TestClient(second_app, base_url="http://127.0.0.1:8765") as second:
        second.headers["X-SharedRoom-Request"] = "1"
        second.cookies.update(cookies)
        assert second.get("/api/files").status_code == 401
        assert second_app.state.auth.room_code != code
        join_guest(second, second_app)
        assert second.get(f"/api/files/{record['id']}/download").content == b"persist"
