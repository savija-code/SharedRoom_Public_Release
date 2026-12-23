"""Run one process; multiple workers would split sessions and quota locks."""

import argparse
import ipaddress
import shutil
import socket
import sys

import uvicorn

from sharedroom.app import create_app
from sharedroom.config import MIB, Settings
from sharedroom.network import active_ipv4_addresses


def main() -> None:
    parser = argparse.ArgumentParser(description="SharedRoom: trusted-LAN file sharing")
    parser.add_argument(
        "--host", help="Listen IPv4 (default 0.0.0.0; use 127.0.0.1 for local only)"
    )
    parser.add_argument("--port", type=int, help="Listen port (default 8765)")
    parser.add_argument("--data-dir", help="Absolute or relative host storage directory")
    parser.add_argument("--advertise-ip", help="Preferred local adapter IPv4 for the join QR")
    parser.add_argument("--https", action="store_true", default=None, help="Require native TLS")
    parser.add_argument("--tls-hostname", help="Certificate DNS hostname for HTTPS invitations")
    parser.add_argument("--tls-certfile", help="PEM server certificate including its chain")
    parser.add_argument("--tls-keyfile", help="Matching PEM private key outside room storage")
    for name in ("max-file-bytes", "max-total-bytes", "max-files", "max-uploads"):
        parser.add_argument(f"--{name}", type=int)
    args = vars(parser.parse_args())
    sockets: list[socket.socket] = []
    app = None
    try:
        settings = Settings.from_environment(**args)
        addresses = active_ipv4_addresses()
        if settings.advertise_ip and settings.advertise_ip not in addresses:
            raise ValueError(
                "--advertise-ip must be an IPv4 assigned to an active local interface."
            )
        app = create_app(settings)
        settings = app.state.settings
        listen_ip = ipaddress.IPv4Address(settings.host)
        # Bind once and pass the same socket to Uvicorn, avoiding a check/bind race.
        listen_addresses = [settings.host]
        if not listen_ip.is_unspecified and not listen_ip.is_loopback:
            # Keep the separate host flow reachable when restricting the LAN adapter.
            listen_addresses.append("127.0.0.1")
        for address in listen_addresses:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sockets.append(sock)
            sock.bind((address, settings.port))
            sock.listen(128)
    except (OSError, ValueError) as error:
        for sock in sockets:
            sock.close()
        if app is not None:
            app.state.storage.close()
        if isinstance(error, OSError) and error.errno in (48, 98, 10048):
            print(
                "Port is already in use. Stop the other room or use --port 8766.", file=sys.stderr
            )
        else:
            print(f"SharedRoom cannot start: {error}", file=sys.stderr)
        raise SystemExit(1) from None
    scheme = "https" if settings.https else "http"
    print(
        f"\nSharedRoom | {scheme.upper()} server; listen address {settings.host}:{settings.port}."
    )
    if settings.https:
        print("TLS enabled. Verify certificate hostname, validity and trust on real browsers.")
    else:
        print("HTTP is not encrypted. Trusted HTTPS has not been configured.")
    print(f"Storage: {settings.data_dir}")
    if settings.fallback_storage:
        print("NOTICE: Using the project-local data/ storage directory.")
    print(f"Free disk space: {shutil.disk_usage(settings.data_dir).free / MIB:,.0f} MiB")
    host_name = settings.tls_hostname if settings.https else "127.0.0.1"
    print(f"Host UI: {scheme}://{host_name}:{settings.port}/")
    if settings.https:
        print("Host Admin: this certificate hostname must resolve to 127.0.0.1 on this host.")
    for url in app.state.join_urls:
        print(f"LAN candidate: {url}")
    print(app.state.network_notice)
    print(f"Guest room code: {app.state.auth.room_code}")
    print(f"Host admin token (localhost login only): {app.state.auth.admin_token}")
    print("Keep this terminal private. Ctrl+C stops the room; stored files remain.\n", flush=True)
    try:
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                host=settings.host,
                port=settings.port,
                workers=1,
                proxy_headers=False,
                ssl_context_factory=(
                    (lambda config, default: app.state.tls_context) if settings.https else None
                ),
                access_log=False,
                log_level="warning",
                timeout_graceful_shutdown=10,
                ws="none",
            )
        )
        server.run(sockets=sockets)
    except KeyboardInterrupt:
        print("\nRoom stopped. Your stored files remain on disk.")
    finally:
        for sock in sockets:
            sock.close()
        app.state.storage.close()


if __name__ == "__main__":
    main()
