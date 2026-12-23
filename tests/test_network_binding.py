from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from sharedroom import network
from sharedroom.app import create_app
from sharedroom.config import Settings

LAN = "192.168.10.20"
SECOND = "192.168.137.1"


def test_environment_default_restores_wildcard_listener(tmp_path, monkeypatch):
    monkeypatch.delenv("SHAREDROOM_HOST", raising=False)
    settings = Settings.from_environment(data_dir=str(tmp_path / "room"))
    assert settings.host == "0.0.0.0"


@pytest.mark.parametrize("host", ["0.0.0.0", "auto"])
def test_default_binding_listens_on_all_interfaces_without_profile_checks(host, monkeypatch):
    monkeypatch.setattr(
        network,
        "windows_interface_details",
        lambda: pytest.fail("optional adapter metadata must not gate binding"),
    )
    result = network.select_binding(host, None, [LAN, SECOND])
    assert result.host == "0.0.0.0"
    assert "all IPv4" in result.notice


def test_wifi_ethernet_hotspot_and_virtual_interface_addresses_remain_usable(monkeypatch):
    addresses = [LAN, "192.168.1.8", SECOND, "172.27.240.1"]
    monkeypatch.setattr(network, "local_ipv4_addresses", lambda: addresses)
    monkeypatch.setattr(
        network,
        "windows_interface_details",
        lambda: pytest.fail("optional adapter metadata must not filter invite addresses"),
    )
    assert network.active_ipv4_addresses() == addresses
    assert (
        network.select_binding("0.0.0.0", None, network.active_ipv4_addresses()).host == "0.0.0.0"
    )


def test_missing_adapter_metadata_does_not_filter_discovered_addresses(monkeypatch):
    monkeypatch.setattr(network, "local_ipv4_addresses", lambda: [LAN, SECOND])
    monkeypatch.setattr(
        network,
        "windows_interface_details",
        lambda: pytest.fail("metadata lookup is unnecessary for invite addresses"),
    )
    assert network.active_ipv4_addresses() == [LAN, SECOND]
    assert network.select_binding("0.0.0.0", None, [LAN, SECOND]).host == "0.0.0.0"


def test_selected_invite_ip_is_validated_and_prioritized():
    addresses = [LAN, SECOND]
    assert network.select_binding("0.0.0.0", SECOND, addresses).host == "0.0.0.0"
    with pytest.raises(ValueError, match="unavailable"):
        network.select_binding("0.0.0.0", "192.0.2.7", addresses)
    with pytest.raises(ValueError, match="unavailable"):
        network.select_binding(LAN, None, [SECOND])
    assert network.select_binding("127.0.0.1", None, addresses).host == "127.0.0.1"


def test_app_invites_every_active_ipv4_and_preserves_host_loopback(monkeypatch, settings):
    monkeypatch.setattr("sharedroom.app.active_ipv4_addresses", lambda: [LAN, SECOND])
    app = create_app(settings)
    try:
        assert app.state.settings.host == "0.0.0.0"
        assert app.state.join_urls == [f"http://{LAN}:8765/", f"http://{SECOND}:8765/"]
        with TestClient(app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 41000)) as host:
            assert host.get("/api/health").status_code == 200
            assert host.get("/api/health", headers={"Host": LAN}).status_code == 200
            assert host.get("/api/health", headers={"Host": SECOND}).status_code == 200
            assert host.get("/api/health", headers={"Host": "0.0.0.0"}).status_code == 400
            assert host.get("/api/room").json()["host_login_available"] is True
        with TestClient(app, base_url=f"http://{LAN}:8765", client=("192.0.2.5", 43000)) as guest:
            assert guest.get("/api/room").json()["host_login_available"] is False
    finally:
        app.state.storage.close()


def test_advertise_ip_changes_invite_order_not_listener(monkeypatch, settings):
    monkeypatch.setattr("sharedroom.app.active_ipv4_addresses", lambda: [LAN, SECOND])
    app = create_app(replace(settings, advertise_ip=SECOND))
    try:
        assert app.state.settings.host == "0.0.0.0"
        assert app.state.join_urls == [f"http://{SECOND}:8765/", f"http://{LAN}:8765/"]
    finally:
        app.state.storage.close()


def test_loopback_only_mode_has_no_lan_invites(monkeypatch, settings):
    monkeypatch.setattr("sharedroom.app.active_ipv4_addresses", lambda: [LAN, SECOND])
    app = create_app(replace(settings, host="127.0.0.1"))
    try:
        assert app.state.join_urls == []
    finally:
        app.state.storage.close()


def test_cli_binds_wildcard_and_prints_real_lan_candidates(monkeypatch, tmp_path, capsys):
    from sharedroom import __main__ as cli

    sockets = []

    class Socket:
        def __init__(self, *args):
            self.address = None
            self.closed = False
            sockets.append(self)

        def bind(self, address):
            self.address = address

        def listen(self, backlog):
            pass

        def close(self):
            self.closed = True

    monkeypatch.setattr(cli, "active_ipv4_addresses", lambda: [LAN, SECOND])
    monkeypatch.setattr("sharedroom.app.active_ipv4_addresses", lambda: [LAN, SECOND])
    monkeypatch.setattr(cli.socket, "socket", Socket)
    monkeypatch.setattr(cli.uvicorn.Server, "run", lambda self, sockets: None)
    monkeypatch.setattr(cli.sys, "argv", ["sharedroom", "--data-dir", str(tmp_path / "room")])
    cli.main()
    assert [sock.address for sock in sockets] == [("0.0.0.0", 8765)]
    assert all(sock.closed for sock in sockets)
    output = capsys.readouterr().out
    assert f"http://{LAN}:8765/" in output
    assert f"http://{SECOND}:8765/" in output
