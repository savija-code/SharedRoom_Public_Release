"""Storage portability tests using isolated temporary directories.

Every test uses tmp_path so no test ever touches the real user storage directory.
"""
import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sharedroom.app import create_app
from sharedroom.config import Settings, select_data_dir


@pytest.fixture
def isolated_settings(tmp_path):
    """Settings using an isolated temporary storage directory."""
    return Settings(data_dir=tmp_path / "room")


@pytest.fixture
def isolated_app(isolated_settings):
    application = create_app(isolated_settings)
    try:
        yield application
    finally:
        application.state.storage.close()


@pytest.fixture
def isolated_client(isolated_app):
    with TestClient(
        isolated_app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 42001)
    ) as client:
        client.headers["X-SharedRoom-Request"] = "1"
        yield client


def join_guest(client, app):
    response = client.post(
        "/api/auth/join", json={"code": app.state.auth.room_code, "display_name": "Test"}
    )
    assert response.status_code == 200, response.text
    client.headers["X-CSRF-Token"] = client.get("/api/auth/session").json()["csrf_token"]


# --- First-run directory creation ---


def test_first_run_creates_storage_subdirectories(tmp_path):
    data_dir = tmp_path / "brand_new_room"
    assert not data_dir.exists()
    settings = Settings(data_dir=data_dir)
    app = create_app(settings)
    try:
        assert data_dir.exists()
        assert (data_dir / "uploads").is_dir()
        assert (data_dir / "meta").is_dir()
        assert (data_dir / "temp").is_dir()
        assert (data_dir / ".sharedroom.lock").exists()
    finally:
        app.state.storage.close()


# --- Windows default path selection (LOCALAPPDATA) ---


def test_windows_default_uses_localappdata(monkeypatch, tmp_path):
    import sharedroom.config as config

    monkeypatch.delenv("SHAREDROOM_DATA_DIR", raising=False)
    monkeypatch.setattr(config.os, "name", "nt")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))
    selected, fallback = select_data_dir()
    assert selected == tmp_path / "localappdata" / "SharedRoom" / "data"
    assert fallback is False


def test_windows_default_without_localappdata_falls_back(monkeypatch, tmp_path):
    import sharedroom.config as config

    monkeypatch.delenv("SHAREDROOM_DATA_DIR", raising=False)
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.setattr(config.os, "name", "nt")
    selected, fallback = select_data_dir(project=tmp_path)
    assert selected == tmp_path / "data"
    assert fallback is True


# --- Custom environment path ---


def test_sharedroom_data_dir_env_var(monkeypatch, tmp_path):
    monkeypatch.setenv("SHAREDROOM_DATA_DIR", str(tmp_path / "env_chosen"))
    selected, fallback = select_data_dir()
    assert selected == tmp_path / "env_chosen"
    assert fallback is False


def test_empty_sharedroom_data_dir_rejected(monkeypatch):
    monkeypatch.setenv("SHAREDROOM_DATA_DIR", "")
    with pytest.raises(ValueError, match="empty"):
        select_data_dir()


# --- CLI override ---


def test_cli_data_dir_overrides_env(monkeypatch, tmp_path):
    monkeypatch.setenv("SHAREDROOM_DATA_DIR", str(tmp_path / "env"))
    settings = Settings.from_environment(data_dir=str(tmp_path / "cli"))
    assert settings.data_dir == tmp_path / "cli"


# --- Missing/unavailable path behavior ---


def test_nonexistent_parent_creates_directory(tmp_path):
    """A nonexistent root under an available parent drive is created."""
    new_dir = tmp_path / "nonexistent_parent" / "room"
    settings = Settings(data_dir=new_dir)
    app = create_app(settings)
    try:
        assert new_dir.is_dir()
    finally:
        app.state.storage.close()


# --- Upload and download with isolated storage ---


def test_upload_and_download_isolated_storage(isolated_client, isolated_app):
    join_guest(isolated_client, isolated_app)
    payload = b"portable storage test content"
    result = isolated_client.post(
        "/api/files", files={"file": ("portable.txt", payload)}
    )
    assert result.status_code == 201, result.text
    record = result.json()
    file_id = record["id"]

    # Download
    dl = isolated_client.get(f"/api/files/{file_id}/download")
    assert dl.status_code == 200
    assert dl.content == payload

    # File persists in storage directory
    storage_dir = isolated_app.state.settings.data_dir
    assert (storage_dir / "uploads" / file_id).exists()
    assert (storage_dir / "meta" / f"{file_id}.json").exists()


# --- Storage persistence after restart ---


def test_storage_persists_after_restart(tmp_path):
    data_dir = tmp_path / "persist_room"
    first_app = create_app(Settings(data_dir=data_dir))
    with TestClient(first_app, base_url="http://127.0.0.1:8765") as first:
        first.headers["X-SharedRoom-Request"] = "1"
        join_guest(first, first_app)
        record = first.post(
            "/api/files", files={"file": ("persist.txt", b"survives restart")}
        ).json()
        file_id = record["id"]
    first_app.state.storage.close()

    # New process, same storage directory
    second_app = create_app(Settings(data_dir=data_dir))
    try:
        with TestClient(second_app, base_url="http://127.0.0.1:8765") as second:
            second.headers["X-SharedRoom-Request"] = "1"
            # Old session cookie is invalid (new process), rejoin
            join_guest(second, second_app)
            dl = second.get(f"/api/files/{file_id}/download")
            assert dl.status_code == 200
            assert dl.content == b"survives restart"
    finally:
        second_app.state.storage.close()


# --- Storage isolation between different data directories ---


def test_storage_isolation_between_directories(tmp_path):
    dir_a = tmp_path / "room_a"
    dir_b = tmp_path / "room_b"

    app_a = create_app(Settings(data_dir=dir_a))
    app_b = create_app(Settings(data_dir=dir_b))
    try:
        with TestClient(app_a, base_url="http://127.0.0.1:8765") as client_a:
            client_a.headers["X-SharedRoom-Request"] = "1"
            join_guest(client_a, app_a)
            client_a.post("/api/files", files={"file": ("file_a.txt", b"data A")})

        with TestClient(app_b, base_url="http://127.0.0.1:8765") as client_b:
            client_b.headers["X-SharedRoom-Request"] = "1"
            join_guest(client_b, app_b)
            client_b.post("/api/files", files={"file": ("file_b.txt", b"data B")})

        # Verify isolation: app_a only sees its own file
        records_a = app_a.state.storage.records()
        assert len(records_a) == 1
        assert records_a[0].display_name == "file_a.txt"

        # app_b only sees its own file
        records_b = app_b.state.storage.records()
        assert len(records_b) == 1
        assert records_b[0].display_name == "file_b.txt"
    finally:
        app_a.state.storage.close()
        app_b.state.storage.close()


# --- Environment variable expansion ---


def test_expandvars_in_explicit_path(monkeypatch, tmp_path):
    monkeypatch.setenv("SHAREDROOM_CUSTOM_ROOT", str(tmp_path))
    monkeypatch.setenv(
        "SHAREDROOM_DATA_DIR", "%SHAREDROOM_CUSTOM_ROOT%/expanded_room"
    )
    import sharedroom.config as config

    if config.os.name == "nt":
        selected, _ = select_data_dir()
        assert selected == tmp_path / "expanded_room"
