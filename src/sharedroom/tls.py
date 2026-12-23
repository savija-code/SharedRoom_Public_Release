"""Opt-in native TLS configuration. Client trust must be verified outside the server."""

import ssl
from pathlib import Path

from sharedroom.config import Settings


def load_tls_context(settings: Settings) -> ssl.SSLContext | None:
    if not settings.https:
        return None
    if not all((settings.tls_hostname, settings.tls_certfile, settings.tls_keyfile)):
        raise ValueError("HTTPS requires --tls-hostname, --tls-certfile, and --tls-keyfile.")
    certfile = Path(settings.tls_certfile)
    keyfile = Path(settings.tls_keyfile)
    if not certfile.is_file() or not keyfile.is_file():
        raise ValueError("HTTPS certificate or private-key file is missing or unreadable.")
    served_paths = [
        Path(__file__).parent / "static",
        Path(__file__).parent / "templates",
        *(settings.data_dir / name for name in ("uploads", "meta", "temp")),
    ]
    if any(keyfile.is_relative_to(path.resolve()) for path in served_paths):
        raise ValueError("Keep the TLS private key outside frontend and room storage directories.")
    try:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        # An unsupported encrypted key must fail instead of opening an interactive password prompt.
        context.load_cert_chain(certfile=str(certfile), keyfile=str(keyfile), password=lambda: "")
    except (OSError, ssl.SSLError):
        raise ValueError(
            "Cannot load the HTTPS certificate and matching unencrypted PEM private key. "
            "Check file permissions, PEM format, and key/certificate pairing. HTTP was not enabled."
        ) from None
    return context
