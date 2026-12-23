"""ASGI checks run before multipart parsing and never buffer entire request bodies."""

import asyncio
from urllib.parse import urlsplit

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.requests import Request

from sharedroom.auth import require_csrf, require_session
from sharedroom.errors import RoomError, error_response

MUTATIONS = {"POST", "PUT", "PATCH", "DELETE"}
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; "
    "img-src 'self'; connect-src 'self'; font-src 'self'; object-src 'none'; "
    "base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cache-Control": "no-store",
}


class SecurityMiddleware:
    def __init__(self, app, *, settings, allowed_hosts, storage):
        self.app = app
        self.settings = settings
        self.allowed_hosts = {host.lower() for host in allowed_hosts}
        self.storage = storage

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        started = False
        upload_slot = False

        async def secured_send(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                existing = {key.lower() for key, _ in message["headers"]}
                message["headers"] += [
                    (key.lower().encode(), value.encode())
                    for key, value in SECURITY_HEADERS.items()
                    if key.lower().encode() not in existing
                ]
            await send(message)

        try:
            if self.settings.https and scope["scheme"] != "https":
                raise RoomError(400, "HTTPS_REQUIRED", "HTTPS is required for this room.")
            hosts = headers.getlist("host")
            try:
                host = urlsplit("http://" + (hosts[0] if len(hosts) == 1 else ""))
                valid = (
                    host.hostname in self.allowed_hosts
                    and not host.username
                    and not host.password
                    and not host.path
                    and not host.query
                    and not host.fragment
                    and host.port != 0
                )
            except ValueError:
                valid = False
            if not valid:
                raise RoomError(
                    400, "INVALID_HOST", "Use a local address printed by the host server."
                )
            mutation = scope["method"] in MUTATIONS
            upload = scope["path"] == "/api/files" and scope["method"] == "POST"
            cap = self.settings.max_file_bytes + 65536 if upload else 16384
            if mutation:
                origin = headers.get("origin")
                expected = f"{scope['scheme']}://{headers['host']}"
                if (origin is not None and origin != expected) or headers.get(
                    "sec-fetch-site"
                ) == "cross-site":
                    raise RoomError(
                        403, "CROSS_ORIGIN", "Use SharedRoom from its own local address."
                    )
                if headers.get("x-sharedroom-request") != "1":
                    raise RoomError(
                        403, "REQUEST_REJECTED", "Refresh the room before trying again."
                    )
            length = headers.get("content-length")
            if length is not None:
                try:
                    size = int(length)
                    if size < 0:
                        raise ValueError
                except ValueError:
                    raise RoomError(400, "INVALID_REQUEST", "Invalid request length.") from None
                if mutation and size > cap:
                    raise RoomError(
                        413, "REQUEST_TOO_LARGE", "This request exceeds the room's size limit."
                    )
            else:
                size = None
            if upload:
                request = Request(scope)
                session = require_session(request)
                require_csrf(request, session)
                await run_in_threadpool(self.storage.begin_upload, size)
                upload_slot = True
            received = 0

            async def limited_receive():
                nonlocal received
                try:
                    message = (
                        await asyncio.wait_for(receive(), timeout=self.settings.upload_idle_seconds)
                        if upload
                        else await receive()
                    )
                except TimeoutError:
                    raise RoomError(
                        408,
                        "UPLOAD_STALLED",
                        "Upload stopped sending data. Check your connection and retry.",
                    ) from None
                if message["type"] == "http.request":
                    if upload:
                        request.app.state.auth.get(session.id, touch=False)
                    received += len(message.get("body", b""))
                    if mutation and received > cap:
                        raise RoomError(
                            413, "REQUEST_TOO_LARGE", "This request exceeds the room's size limit."
                        )
                return message

            await self.app(scope, limited_receive, secured_send)
        except RoomError as error:
            if started:
                raise
            await error_response(error.status, error.code, error.message)(
                scope, receive, secured_send
            )
        finally:
            if upload_slot:
                self.storage.end_upload()
