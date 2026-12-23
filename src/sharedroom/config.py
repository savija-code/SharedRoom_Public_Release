"""Central defaults and explicit storage selection. No credentials live in configuration."""

import ipaddress
import os
import re
from dataclasses import dataclass
from pathlib import Path

MIB = 1024 * 1024
PROJECT_ROOT = Path(__file__).resolve().parents[2]


def select_data_dir(
    explicit: str | Path | None = None,
    *,
    project: Path = PROJECT_ROOT,
) -> tuple[Path, bool]:
    selected = explicit if explicit is not None else os.environ.get("SHAREDROOM_DATA_DIR")
    if selected is not None:
        if not str(selected).strip():
            raise ValueError("The explicitly selected data directory is empty.")
        return Path(os.path.expandvars(str(selected))).expanduser().resolve(), False
    if os.name == "nt":
        localappdata = os.environ.get("LOCALAPPDATA")
        if localappdata:
            return (Path(localappdata) / "SharedRoom" / "data").resolve(), False
    return (project / "data").resolve(), True


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    fallback_storage: bool = False
    host: str = "0.0.0.0"
    port: int = 8765
    room_name: str = "SharedRoom"
    max_file_bytes: int = 512 * MIB
    max_total_bytes: int = 2 * 1024 * MIB
    max_files: int = 1000
    max_uploads: int = 2
    chunk_bytes: int = MIB
    page_size: int = 30
    session_seconds: int = 7200
    refresh_seconds: int = 8
    disk_headroom_bytes: int = 32 * MIB
    max_sessions: int = 1000
    allowed_hosts: tuple[str, ...] = ()
    advertise_ip: str | None = None
    upload_idle_seconds: int = 120
    max_downloads: int = 16
    max_downloads_per_session: int = 4
    list_requests_per_minute: int = 600
    download_requests_per_minute: int = 60
    join_requests_per_minute: int = 30
    https: bool = False
    tls_certfile: Path | None = None
    tls_keyfile: Path | None = None
    tls_hostname: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "data_dir", Path(self.data_dir).resolve())
        for name in ("tls_certfile", "tls_keyfile"):
            if getattr(self, name) is not None:
                object.__setattr__(self, name, Path(getattr(self, name)).expanduser().resolve())
        if not self.https and any((self.tls_hostname, self.tls_certfile, self.tls_keyfile)):
            raise ValueError("TLS settings require --https or SHAREDROOM_HTTPS=1.")
        if self.tls_hostname:
            try:
                hostname = self.tls_hostname.encode("idna").decode("ascii").lower()
            except UnicodeError:
                raise ValueError(
                    "Use a valid certificate DNS hostname, without a URL or port."
                ) from None
            labels = hostname.split(".")
            if (
                len(hostname) > 253
                or hostname == "localhost"
                or hostname.endswith(".localhost")
                or re.fullmatch(r"[0-9.]+", hostname)
                or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", p) for p in labels)
            ):
                raise ValueError(
                    "Use a certificate DNS hostname reachable by LAN clients, not an IP/URL."
                )
            object.__setattr__(self, "tls_hostname", hostname)
        if self.host not in {"auto", "0.0.0.0"}:
            ipaddress.IPv4Address(self.host)
        for name in (
            "max_file_bytes",
            "max_total_bytes",
            "max_files",
            "max_uploads",
            "chunk_bytes",
            "session_seconds",
            "max_sessions",
            "page_size",
            "refresh_seconds",
            "upload_idle_seconds",
            "max_downloads",
            "max_downloads_per_session",
            "list_requests_per_minute",
            "download_requests_per_minute",
            "join_requests_per_minute",
        ):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be positive.")
        if not 1 <= self.port <= 65535:
            raise ValueError("Port must be between 1 and 65535.")
        if self.page_size > 100 or self.disk_headroom_bytes < 0:
            raise ValueError("Page size must be at most 100; disk headroom cannot be negative.")
        if self.refresh_seconds < 8:
            raise ValueError("The refresh interval must be at least 8 seconds.")

    @classmethod
    def from_environment(cls, data_dir: str | None = None, **overrides) -> "Settings":
        path, fallback = select_data_dir(data_dir)
        values = {"data_dir": path, "fallback_storage": fallback}
        for field in (
            "port",
            "max_file_bytes",
            "max_total_bytes",
            "max_files",
            "max_uploads",
            "session_seconds",
            "upload_idle_seconds",
            "max_downloads",
            "max_downloads_per_session",
            "list_requests_per_minute",
            "download_requests_per_minute",
            "join_requests_per_minute",
        ):
            env = os.environ.get(f"SHAREDROOM_{field.upper()}")
            if env is not None:
                values[field] = int(env)
        values["host"] = os.environ.get("SHAREDROOM_HOST", "0.0.0.0")
        tls_mode = os.environ.get("SHAREDROOM_HTTPS", "0").strip().lower()
        if tls_mode not in {"0", "1", "false", "true"}:
            raise ValueError("SHAREDROOM_HTTPS must be 0, 1, false, or true.")
        values["https"] = tls_mode in {"1", "true"}
        for field in ("tls_hostname", "tls_certfile", "tls_keyfile"):
            values[field] = os.environ.get(f"SHAREDROOM_{field.upper()}") or None
        values["allowed_hosts"] = tuple(
            x.strip().lower()
            for x in os.environ.get("SHAREDROOM_ALLOWED_HOSTS", "").split(",")
            if x.strip()
        )
        values.update({key: value for key, value in overrides.items() if value is not None})
        return cls(**values)

    def public_limits(self) -> dict[str, int]:
        return {
            "max_file_bytes": self.max_file_bytes,
            "max_total_bytes": self.max_total_bytes,
            "max_files": self.max_files,
            "max_uploads": self.max_uploads,
            "page_size": self.page_size,
            "refresh_seconds": self.refresh_seconds,
        }
