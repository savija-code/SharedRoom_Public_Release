import ssl
from dataclasses import replace
from types import SimpleNamespace

import pytest
from conftest import login_host
from fastapi.testclient import TestClient

from sharedroom.app import create_app
from sharedroom.config import Settings
from sharedroom.network import BindingChoice
from sharedroom.tls import load_tls_context


@pytest.mark.parametrize("field", [None, "tls_certfile", "tls_keyfile"])
def test_missing_tls_configuration_never_initializes_storage(settings, tmp_path, field):
    values = {"https": True, "tls_hostname": "room.example.test"}
    if field:
        values[field] = tmp_path / "missing.pem"
    with pytest.raises(ValueError, match="HTTPS requires"):
        create_app(replace(settings, **values))
    assert not settings.data_dir.exists()


def test_missing_or_invalid_certificate_fails_without_http(settings, tmp_path):
    certificate = tmp_path / "chain.pem"
    key = tmp_path / "key.pem"
    configured = replace(
        settings,
        https=True,
        tls_hostname="room.example.test",
        tls_certfile=certificate,
        tls_keyfile=key,
    )
    with pytest.raises(ValueError, match="missing or unreadable"):
        create_app(configured)
    certificate.write_text("malformed test data")
    key.write_text("malformed test data")
    with pytest.raises(ValueError, match="HTTP was not enabled"):
        create_app(configured)
    assert not settings.data_dir.exists()


@pytest.mark.parametrize(
    "hostname",
    ["127.0.0.1", "localhost", "x.localhost", "https://room.test", "room:8765", "*.room.test"],
)
def test_invalid_or_non_lan_tls_hostnames_rejected(settings, hostname):
    with pytest.raises(ValueError, match="DNS hostname"):
        replace(settings, https=True, tls_hostname=hostname)


def test_tls_options_require_explicit_https_and_validate_environment(settings, monkeypatch):
    with pytest.raises(ValueError, match="TLS settings require"):
        replace(settings, tls_hostname="room.test")
    monkeypatch.setenv("SHAREDROOM_HTTPS", "maybe")
    with pytest.raises(ValueError, match="must be"):
        Settings.from_environment(data_dir=str(settings.data_dir))
    monkeypatch.setenv("SHAREDROOM_HTTPS", "true")
    monkeypatch.setenv("SHAREDROOM_TLS_HOSTNAME", "Room.Example.Test")
    configured = Settings.from_environment(data_dir=str(settings.data_dir))
    assert configured.https and configured.tls_hostname == "room.example.test"


def test_tls_context_requires_tls12_and_never_prompts_for_password(settings, tmp_path, monkeypatch):
    certificate = tmp_path / "chain.pem"
    key = tmp_path / "key.pem"
    certificate.write_text("synthetic input; no certificate generated")
    key.write_text("synthetic input; no key generated")
    calls = []

    class Context:
        def load_cert_chain(self, **kwargs):
            calls.append(kwargs)

    context = Context()
    monkeypatch.setattr(
        "sharedroom.tls.ssl",
        SimpleNamespace(
            SSLContext=lambda protocol: context,
            PROTOCOL_TLS_SERVER=ssl.PROTOCOL_TLS_SERVER,
            TLSVersion=ssl.TLSVersion,
            SSLError=ssl.SSLError,
        ),
    )
    configured = replace(
        settings, https=True, tls_hostname="room.test", tls_certfile=certificate, tls_keyfile=key
    )
    assert load_tls_context(configured) is context
    assert context.minimum_version == ssl.TLSVersion.TLSv1_2
    assert calls[0]["password"]() == ""
    assert calls[0]["keyfile"] == str(key)


def test_private_key_cannot_live_in_room_storage(settings, tmp_path):
    certificate = tmp_path / "chain.pem"
    certificate.write_text("synthetic input")
    key = settings.data_dir / "uploads" / "private.pem"
    key.parent.mkdir(parents=True)
    key.write_text("synthetic input")
    with pytest.raises(ValueError, match="outside frontend and room storage"):
        load_tls_context(
            replace(
                settings,
                https=True,
                tls_hostname="room.test",
                tls_certfile=certificate,
                tls_keyfile=key,
            )
        )


def test_https_urls_cookies_origin_qr_and_loopback_roles(settings, monkeypatch):
    # Configuration/ASGI simulation only: this does not assert TLS or browser trust.
    monkeypatch.setattr("sharedroom.app.load_tls_context", lambda settings: object())
    monkeypatch.setattr("sharedroom.app.active_ipv4_addresses", lambda: ["192.168.10.20"])
    monkeypatch.setattr(
        "sharedroom.network.windows_interface_details",
        lambda: [
            {
                "ip": "192.168.10.20",
                "name": "Test Wi-Fi",
                "hardware": True,
                "type": 71,
                "connected": True,
                "gateway": True,
                "metric": 20,
                "profile": "Private",
            }
        ],
    )
    monkeypatch.setattr(
        "sharedroom.app.select_binding", lambda *args: BindingChoice("192.168.10.20", "test")
    )
    app = create_app(replace(settings, https=True, tls_hostname="room.example.test"))
    origin = "https://room.example.test:8765"
    encoded = []
    import qrcode

    original = qrcode.make

    def record_url(url, **kwargs):
        encoded.append(url)
        return original(url, **kwargs)

    monkeypatch.setattr("sharedroom.routes.admin.qrcode.make", record_url)
    with TestClient(app, base_url=origin, client=("127.0.0.1", 42000)) as host:
        host.headers["X-SharedRoom-Request"] = "1"
        result = host.post("/api/admin/login", json={"token": app.state.auth.admin_token})
        assert result.status_code == 200
        assert "Secure" in result.headers["set-cookie"]
        login_host(host, app)
        assert host.get("/api/room").json()["host_login_available"] is True
        assert app.state.join_urls == [origin + "/"]
        status = host.get("/api/admin/status")
        assert status.status_code == 200
        interface = status.json()["join_interfaces"][0]
        assert interface["kind"] == "Wi-Fi" and interface["configured"]
        assert interface["recommended"] and interface["url"] == origin + "/"
        assert host.get("/api/admin/qr").status_code == 200
        assert encoded == [origin + "/"]
        assert host.post("/api/admin/rotate-code", headers={"Origin": origin}).status_code == 200
        assert (
            host.post(
                "/api/admin/rotate-code", headers={"Origin": "http://room.example.test:8765"}
            ).status_code
            == 403
        )
        with TestClient(app, base_url=origin, client=("192.168.10.50", 43000)) as guest:
            guest.headers["X-SharedRoom-Request"] = "1"
            assert guest.get("/api/room").json()["host_login_available"] is False
            assert (
                guest.post(
                    "/api/admin/login", json={"token": app.state.auth.admin_token}
                ).status_code
                == 403
            )
            guest.cookies.update(host.cookies)
            assert guest.get("/api/admin/status").status_code == 403
        with TestClient(app, base_url="http://room.example.test:8765") as plain:
            result = plain.get("/api/health")
            assert result.status_code == 400 and result.json()["error"]["code"] == "HTTPS_REQUIRED"


def test_cli_https_without_certificate_exits_before_binding(tmp_path, monkeypatch, capsys):
    from sharedroom import __main__ as cli

    arguments = [
        "sharedroom",
        "--https",
        "--host",
        "127.0.0.1",
        "--data-dir",
        str(tmp_path / "room"),
    ]
    monkeypatch.setattr(cli.sys, "argv", arguments)
    with pytest.raises(SystemExit) as result:
        cli.main()
    assert result.value.code == 1
    output = capsys.readouterr()
    assert "HTTPS requires" in output.err and not output.out
    assert not (tmp_path / "room").exists()


def test_native_uvicorn_uses_prevalidated_context(tmp_path, monkeypatch, capsys):
    from sharedroom import __main__ as cli

    # No certificate or TLS handshake: verify the installed Uvicorn configuration API.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    monkeypatch.setattr("sharedroom.app.load_tls_context", lambda settings: context)
    with __import__("socket").socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    observed = []

    def configured(server, sockets):
        server.config.load()
        assert server.config.ssl is context and server.config.proxy_headers is False
        observed.append(True)

    monkeypatch.setattr(cli.uvicorn.Server, "run", configured)
    arguments = [
        "sharedroom",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--data-dir",
        str(tmp_path / "room"),
        "--https",
        "--tls-hostname",
        "room.example.test",
    ]
    monkeypatch.setattr(cli.sys, "argv", arguments)
    cli.main()
    assert observed
    assert "https://room.example.test" in capsys.readouterr().out
