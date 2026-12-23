import pytest
from fastapi.testclient import TestClient

from sharedroom.app import create_app
from sharedroom.config import Settings


@pytest.fixture
def settings(tmp_path):
    return Settings(
        data_dir=tmp_path / "room", max_file_bytes=1024, max_total_bytes=4096, disk_headroom_bytes=0
    )


@pytest.fixture
def app(settings):
    application = create_app(settings)
    try:
        yield application
    finally:
        application.state.storage.close()


@pytest.fixture
def client(app):
    with TestClient(app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 42000)) as client:
        client.headers["X-SharedRoom-Request"] = "1"
        yield client


def join_guest(client, app):
    response = client.post(
        "/api/auth/join", json={"code": app.state.auth.room_code, "display_name": "Test device"}
    )
    assert response.status_code == 200, response.text
    client.headers["X-CSRF-Token"] = client.get("/api/auth/session").json()["csrf_token"]


def login_host(client, app):
    response = client.post("/api/admin/login", json={"token": app.state.auth.admin_token})
    assert response.status_code == 200, response.text
    client.headers["X-CSRF-Token"] = client.get("/api/auth/session").json()["csrf_token"]
