from pathlib import Path

import pytest

from sharedroom.config import Settings, select_data_dir


def test_same_origin_assets_and_mime_types(client):
    assert client.get("/").headers["content-type"].startswith("text/html")
    for path, expected in [
        ("css/styles.css", "text/css"),
        ("js/app.js", "text/javascript"),
        ("js/api.js", "text/javascript"),
        ("img/favicon.svg", "image/svg+xml"),
    ]:
        response = client.get("/static/" + path)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith(expected)
    assert client.get("/api/health").json() == {"status": "ready"}
    assert "default-src 'self'" in client.get("/").headers["content-security-policy"]
    assert client.get("/data/uploads/private").status_code == 404


def test_data_dir_precedence_and_no_drive_notice(tmp_path, monkeypatch):
    monkeypatch.setenv("SHAREDROOM_DATA_DIR", str(tmp_path / "environment"))
    assert Settings.from_environment().data_dir == tmp_path / "environment"
    assert Settings.from_environment(data_dir=str(tmp_path / "cli")).data_dir == tmp_path / "cli"
    monkeypatch.delenv("SHAREDROOM_DATA_DIR")
    import sharedroom.config as config

    monkeypatch.setattr(config.os, "name", "nt")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))
    assert select_data_dir() == (tmp_path / "localappdata" / "SharedRoom" / "data", False)
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    assert select_data_dir(project=tmp_path) == (tmp_path / "data", True)


def test_explicit_invalid_path_fails(tmp_path):
    from sharedroom.storage import Storage

    blocked = tmp_path / "file"
    blocked.write_text("unrelated")
    with pytest.raises(OSError):
        Storage(Settings(data_dir=blocked))
    assert blocked.read_text() == "unrelated"


def test_default_windows_storage_uses_localappdata(monkeypatch, tmp_path):
    monkeypatch.delenv("SHAREDROOM_DATA_DIR", raising=False)
    import sharedroom.config as config

    monkeypatch.setattr(config.os, "name", "nt")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))
    assert select_data_dir() == (tmp_path / "localappdata" / "SharedRoom" / "data", False)


def test_default_windows_storage_without_localappdata_falls_back(monkeypatch, tmp_path):
    monkeypatch.delenv("SHAREDROOM_DATA_DIR", raising=False)
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    import sharedroom.config as config

    monkeypatch.setattr(config.os, "name", "nt")
    assert select_data_dir(project=tmp_path) == (tmp_path / "data", True)


def test_frontend_has_no_runtime_remote_dependencies():
    root = Path(__file__).resolve().parents[1] / "src" / "sharedroom"
    for directory in ["templates", "static"]:
        for path in (root / directory).rglob("*"):
            if path.is_file():
                source = path.read_text(encoding="utf-8")
                assert "https://" not in source
                assert "http://" not in source.replace("http://www.w3.org/2000/svg", "")
                assert "innerHTML" not in source
                assert "cloudflare" not in source.lower()
