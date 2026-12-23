"""Application factory: frontend and API are served by the same local process."""

import ipaddress
import logging
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

from sharedroom.auth import AuthManager, is_loopback
from sharedroom.config import Settings
from sharedroom.errors import RoomError, error_response, room_error_handler
from sharedroom.network import active_ipv4_addresses, join_urls, select_binding
from sharedroom.routes import admin, auth, files
from sharedroom.security import SecurityMiddleware
from sharedroom.storage import Storage
from sharedroom.tls import load_tls_context
from sharedroom.traffic import RequestLimits

PACKAGE_DIR = Path(__file__).parent


class FrontendFiles(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        # Windows registry MIME mappings can incorrectly identify .js as text/plain.
        content_types = {
            ".js": "text/javascript; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".svg": "image/svg+xml",
        }
        suffix = Path(path).suffix
        if suffix in content_types:
            response.headers["content-type"] = content_types[suffix]
        return response


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_environment()
    tls_context = load_tls_context(settings)
    addresses = active_ipv4_addresses()
    binding = select_binding(settings.host, settings.advertise_ip, addresses)
    settings = replace(settings, host=binding.host)
    storage = Storage(settings)

    @asynccontextmanager
    async def lifespan(app):
        try:
            yield
        finally:
            storage.close()

    app = FastAPI(
        title="SharedRoom", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan
    )
    app.state.settings = settings
    app.state.tls_context = tls_context
    app.state.storage = storage
    app.state.auth = AuthManager(settings)
    app.state.traffic = RequestLimits(max_entries=max(4096, settings.max_sessions * 2))
    app.state.network_notice = binding.notice
    listen_ip = ipaddress.IPv4Address(settings.host)
    advertised = [] if listen_ip.is_loopback else addresses
    if settings.advertise_ip and settings.advertise_ip in advertised:
        advertised.remove(settings.advertise_ip)
        advertised.insert(0, settings.advertise_ip)
    if not listen_ip.is_unspecified and not listen_ip.is_loopback:
        advertised = [settings.host]
    app.state.join_urls = join_urls(
        advertised,
        settings.port,
        scheme="https" if settings.https else "http",
        hostname=settings.tls_hostname,
    )
    tls_hosts = [settings.tls_hostname] if settings.tls_hostname else []
    app.add_middleware(
        SecurityMiddleware,
        settings=settings,
        storage=storage,
        allowed_hosts=[
            "127.0.0.1",
            "localhost",
            "::1",
            *advertised,
            *tls_hosts,
            *settings.allowed_hosts,
        ],
    )
    app.add_exception_handler(RoomError, room_error_handler)

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request, error):
        return error_response(422, "INVALID_INPUT", "Check the fields and try again.")

    @app.exception_handler(HTTPException)
    async def http_error(request, error):
        return error_response(
            error.status_code,
            "INVALID_REQUEST" if error.status_code < 500 else "SERVER_ERROR",
            "The request could not be completed.",
        )

    @app.exception_handler(Exception)
    async def unexpected_error(request, error):
        logging.getLogger(__name__).error("Request failed (%s).", type(error).__name__)
        return error_response(500, "SERVER_ERROR", "The host encountered a problem. Try again.")

    app.include_router(auth.router)
    app.include_router(files.router)
    app.include_router(admin.router)

    @app.get("/")
    async def index():
        return FileResponse(PACKAGE_DIR / "templates" / "index.html", media_type="text/html")

    @app.get("/api/health")
    async def health():
        return {"status": "ready"}

    @app.get("/api/room")
    async def room(request: Request):
        return {
            "name": settings.room_name,
            "limits": settings.public_limits(),
            "host_login_available": is_loopback(request),
        }

    app.mount("/static", FrontendFiles(directory=PACKAGE_DIR / "static"), name="static")
    return app
