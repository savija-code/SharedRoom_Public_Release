from conftest import login_host


def test_status_and_delete(client, app):
    login_host(client, app)
    record = client.post("/api/files", files={"file": ("delete.txt", b"contents")}).json()
    status = client.get("/api/admin/status").json()
    assert status["file_count"] == 1 and status["used_bytes"] == 8
    assert status["room_code"] == app.state.auth.room_code
    assert status["active_sessions"] == 1
    assert client.delete(f"/api/files/{record['id']}").status_code == 200
    assert not list((app.state.settings.data_dir / "uploads").iterdir())
    assert not list((app.state.settings.data_dir / "meta").glob("*.json"))


def test_qr_contains_url_only(client, app):
    login_host(client, app)
    app.state.join_urls = ["http://192.0.2.1:8765/"]
    response = client.get("/api/admin/qr")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/svg+xml")
    assert app.state.auth.room_code not in response.text
    assert app.state.auth.admin_token not in response.text
