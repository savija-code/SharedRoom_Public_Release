import pytest
from conftest import join_guest


def test_oversize_and_cleanup(client, app):
    join_guest(client, app)
    response = client.post("/api/files", files={"file": ("large.txt", b"x" * 1025)})
    assert response.status_code == 413
    assert not list((app.state.settings.data_dir / "temp").iterdir())
    assert not list((app.state.settings.data_dir / "uploads").iterdir())


def test_csrf_origin_and_host(client, app):
    join_guest(client, app)
    assert (
        client.post(
            "/api/files", files={"file": ("test", b"x")}, headers={"X-CSRF-Token": "wrong"}
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/files",
            files={"file": ("test", b"x")},
            headers={"Origin": "http://attacker.invalid"},
        ).status_code
        == 403
    )
    assert client.get("/api/health", headers={"Host": "attacker.invalid"}).status_code == 400


@pytest.mark.parametrize(
    "name",
    [
        "../../outside.txt",
        "C:\\private\\photo.jpg",
        "CON.txt",
        "<script>alert(1)</script>.html",
        "සිංහල.txt",
        "a\u202etxt.jpg",
    ],
)
def test_safe_names(client, app, name):
    join_guest(client, app)
    response = client.post("/api/files", files={"file": (name, b"test")})
    assert response.status_code == 201, response.text
    record = response.json()
    assert "/" not in record["display_name"] and "\\" not in record["display_name"]
    assert "\u202e" not in record["display_name"]
    assert (app.state.settings.data_dir / "uploads" / record["id"]).read_bytes() == b"test"
