import os
import subprocess

import pytest
from conftest import join_guest, login_host

from sharedroom import network

URLS = ["http://192.0.2.10:8765/", "http://198.51.100.20:8765/"]


def test_recommend_physical_default_route_without_changing_qr_indices(monkeypatch):
    monkeypatch.setattr(
        network,
        "windows_interface_details",
        lambda: [
            {
                "ip": "192.0.2.10",
                "name": "Virtual adapter",
                "hardware": False,
                "type": 6,
                "connected": True,
                "gateway": True,
                "metric": 5,
            },
            {
                "ip": "198.51.100.20",
                "name": "Wireless adapter",
                "hardware": True,
                "type": 71,
                "connected": True,
                "gateway": True,
                "metric": 50,
            },
        ],
    )
    choices = network.describe_join_interfaces(URLS)
    assert [choice["url"] for choice in choices] == URLS
    assert [choice["index"] for choice in choices] == [0, 1]
    assert choices[0]["kind"] == "Virtual / VPN" and not choices[0]["recommended"]
    assert choices[1]["kind"] == "Wi-Fi" and choices[1]["recommended"]
    configured = network.describe_join_interfaces(URLS, "192.0.2.10")
    assert configured[0]["configured"]


def test_route_metric_and_unknown_fallback(monkeypatch):
    monkeypatch.setattr(
        network,
        "windows_interface_details",
        lambda: [
            {
                "ip": "192.0.2.10",
                "hardware": True,
                "type": 6,
                "connected": True,
                "gateway": True,
                "metric": 10,
            },
            {
                "ip": "198.51.100.20",
                "hardware": True,
                "type": 71,
                "connected": True,
                "gateway": True,
                "metric": 30,
            },
        ],
    )
    choices = network.describe_join_interfaces(URLS)
    assert choices[0]["recommended"] and choices[0]["kind"] == "Ethernet"
    assert not choices[1]["recommended"]
    monkeypatch.setattr(network, "windows_interface_details", lambda: [])
    choices = network.describe_join_interfaces(URLS)
    assert len(choices) == 2
    assert all(
        not choice["recommended"] and choice["kind"] == "Local interface" for choice in choices
    )


@pytest.mark.skipif(os.name != "nt", reason="Windows presentation metadata helper")
def test_metadata_query_timeout_leaves_adapter_labels_optional(monkeypatch, caplog):
    def denied(*args, **kwargs):
        raise subprocess.TimeoutExpired("private system command", 8)

    monkeypatch.setattr(network.subprocess, "run", denied)
    assert network.windows_interface_details.__wrapped__() == []
    assert "keeping discovered IPv4 invite addresses" in caplog.text
    assert "private system command" not in caplog.text


def test_no_query_for_loopback_only_or_empty_urls(monkeypatch):
    def unexpected():
        raise AssertionError("No adapter query needed")

    monkeypatch.setattr(network, "windows_interface_details", unexpected)
    assert network.describe_join_interfaces([]) == []


def test_metadata_is_host_only_and_additive(client, app, monkeypatch):
    calls = []

    def describe(urls, preferred):
        calls.append(urls)
        return [
            {
                "index": 1,
                "url": URLS[1],
                "name": "Wireless adapter",
                "kind": "Wi-Fi",
                "recommended": True,
            }
        ]

    monkeypatch.setattr("sharedroom.routes.admin.describe_join_interfaces", describe)
    app.state.join_urls = URLS.copy()
    join_guest(client, app)
    assert client.get("/api/admin/status").status_code == 403
    assert not calls
    login_host(client, app)
    result = client.get("/api/admin/status").json()
    assert result["join_urls"] == URLS
    assert result["join_interfaces"][0]["recommended"]
    assert result["file_count"] == 0
    assert result["room_code"] == app.state.auth.room_code


def test_qr_still_encodes_the_original_selected_url(client, app, monkeypatch):
    login_host(client, app)
    app.state.join_urls = URLS.copy()
    encoded = []
    original = __import__("qrcode").make

    def record_url(url, **kwargs):
        encoded.append(url)
        return original(url, **kwargs)

    monkeypatch.setattr("sharedroom.routes.admin.qrcode.make", record_url)
    assert client.get("/api/admin/qr?interface=1").status_code == 200
    assert client.get("/api/admin/qr?interface=0").status_code == 200
    assert encoded == [URLS[1], URLS[0]]
