"""Discover local adapter IPv4 addresses without probing other machines."""

import ipaddress
import json
import logging
import os
import socket
import subprocess
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)
IS_WINDOWS = os.name == "nt"


def local_ipv4_addresses() -> list[str]:
    addresses: set[str] = set()
    if os.name == "nt":
        # GetIpAddrTable lists all configured adapters, including ones without DNS names.
        import ctypes
        from ctypes import wintypes

        class Row(ctypes.Structure):
            _fields_ = [
                (name, wintypes.DWORD)
                for name in (
                    "address",
                    "index",
                    "mask",
                    "broadcast",
                    "reassembly",
                    "unused",
                )
            ]

        size = wintypes.ULONG(0)
        api = ctypes.windll.iphlpapi.GetIpAddrTable
        api(None, ctypes.byref(size), False)
        buffer = ctypes.create_string_buffer(size.value)
        if api(buffer, ctypes.byref(size), False) == 0:
            count = ctypes.cast(buffer, ctypes.POINTER(wintypes.DWORD)).contents.value
            for index in range(count):
                row = Row.from_buffer(buffer, 4 + index * ctypes.sizeof(Row))
                addresses.add(socket.inet_ntoa(int(row.address).to_bytes(4, "little")))
    try:
        addresses.update(
            x[4][0]
            for x in socket.getaddrinfo(
                socket.gethostname(),
                None,
                socket.AF_INET,
                socket.SOCK_STREAM,
            )
        )
    except socket.gaierror:
        # An offline machine may have no resolvable hostname; loopback still works.
        pass
    return sorted(
        address
        for address in addresses
        if not (
            ipaddress.ip_address(address).is_loopback
            or ipaddress.ip_address(address).is_unspecified
            or ipaddress.ip_address(address).is_multicast
        )
    )


def active_ipv4_addresses() -> list[str]:
    """Return discovered local IPv4s; optional adapter metadata never gates LAN use."""
    return local_ipv4_addresses()


def join_urls(
    addresses: list[str], port: int, *, scheme: str = "http", hostname: str | None = None
) -> list[str]:
    return [f"{scheme}://{hostname or address}:{port}/" for address in addresses]


@dataclass(frozen=True)
class BindingChoice:
    host: str
    notice: str


def select_binding(host: str, preferred_ip: str | None, addresses: list[str]) -> BindingChoice:
    """Preserve simple all-IPv4 listening while checking any selected invite address."""
    if host in {"auto", "0.0.0.0"}:
        if preferred_ip and preferred_ip not in addresses:
            raise ValueError("The advertised IPv4 is unavailable. Check the adapter and restart.")
        return BindingChoice(
            "0.0.0.0",
            "Listening on all IPv4 interfaces. Use a current LAN URL below for nearby devices.",
        )

    address = ipaddress.IPv4Address(host)
    if address.is_loopback:
        if preferred_ip:
            raise ValueError("A loopback-only run cannot advertise a LAN IP.")
        return BindingChoice(host, "Loopback-only run: guests cannot connect.")
    if host not in addresses:
        raise ValueError("The selected IPv4 is unavailable. Check the adapter and restart.")
    if preferred_ip and preferred_ip != host:
        raise ValueError("--advertise-ip must match the selected --host IPv4.")
    return BindingChoice(host, "Listening on the selected local IPv4 and loopback.")


@lru_cache(maxsize=1)
def windows_interface_details() -> list[dict]:
    """Read optional adapter labels and route hints once; this does not control binding."""
    if os.name != "nt":
        return []
    script = r"""
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$ErrorActionPreference = 'Stop'
@(Get-NetIPConfiguration -All | ForEach-Object {
    $configuration = $_
    $route = $configuration.IPv4DefaultGateway | Sort-Object RouteMetric | Select-Object -First 1
    $metric = [int]$configuration.NetIPv4Interface.InterfaceMetric + [int]$route.RouteMetric
    foreach ($address in $configuration.IPv4Address) {
        [PSCustomObject]@{
            ip = $address.IPAddress
            name = $configuration.InterfaceAlias
            hardware = $configuration.NetAdapter.HardwareInterface
            type = $configuration.NetAdapter.InterfaceType
            connected = ($configuration.NetAdapter.Status -eq 'Up')
            gateway = [bool]$route
            metric = $metric
        }
    }
}) | ConvertTo-Json -Compress
"""
    executable = Path(os.environ.get("SystemRoot", "C:/Windows")) / (
        "System32/WindowsPowerShell/v1.0/powershell.exe"
    )
    try:
        result = subprocess.run(
            [str(executable), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=8,
            check=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        rows = json.loads(result.stdout) if result.stdout.strip() else []
        if isinstance(rows, dict):
            rows = [rows]
        return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []
    except (OSError, subprocess.SubprocessError, ValueError):
        logger.warning("Adapter labels unavailable; keeping discovered IPv4 invite addresses.")
        return []


def describe_join_interfaces(urls: list[str], preferred_ip: str | None = None) -> list[dict]:
    """Enrich URLs without changing their order or the existing QR interface indices."""
    if not urls:
        return []
    details = {row.get("ip"): row for row in windows_interface_details()}
    candidates = []
    for index, url in enumerate(urls):
        address = urlsplit(url).hostname
        row = details.get(address, details.get(preferred_ip, {}))
        physical = row.get("hardware") is True
        kind = (
            {71: "Wi-Fi", 6: "Ethernet"}.get(row.get("type"), "Physical interface")
            if physical
            else ("Virtual / VPN" if row.get("hardware") is False else "Local interface")
        )
        candidates.append(
            {
                "index": index,
                "url": url,
                "name": str(row.get("name") or "Local interface")[:100],
                "kind": kind,
                "recommended": False,
                "configured": preferred_ip is not None
                and (address == preferred_ip or row.get("ip") == preferred_ip),
                "has_default_route": bool(physical and row.get("connected") and row.get("gateway")),
            }
        )
    eligible = [candidate for candidate in candidates if candidate["has_default_route"]]
    if eligible:
        recommended = min(
            eligible,
            key=lambda item: details.get(
                urlsplit(item["url"]).hostname, details.get(preferred_ip, {})
            ).get("metric", 2**31),
        )
        recommended["recommended"] = True
    return candidates
