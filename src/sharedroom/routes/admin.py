import io
import ipaddress

import qrcode
import qrcode.image.svg
from fastapi import APIRouter, Query, Request, Response
from starlette.concurrency import run_in_threadpool

from sharedroom.auth import (
    COOKIE_NAME,
    is_loopback,
    require_csrf,
    require_host,
    secure_equal,
    set_session_cookie,
)
from sharedroom.errors import RoomError
from sharedroom.network import describe_join_interfaces
from sharedroom.schemas import HostLogin

router = APIRouter(prefix="/api/admin")


@router.post("/login")
async def login(payload: HostLogin, request: Request, response: Response):
    if not is_loopback(request):
        raise RoomError(
            403, "HOST_LOCAL_ONLY", "Open the host interface using the loopback address."
        )
    auth = request.app.state.auth
    address = request.client.host
    auth.check_rate(address)
    if not secure_equal(payload.token, auth.admin_token):
        auth.failed(address)
        raise RoomError(401, "INVALID_CREDENTIAL", "The host token is incorrect or expired.")
    session = auth.create(
        "host",
        "Host",
        request.cookies.get(COOKIE_NAME),
        user_agent=request.headers.get("user-agent", ""),
    )
    set_session_cookie(response, request, session)
    return {"role": "host", "display_name": "Host"}


@router.get("/status")
async def status(request: Request, include_sessions: bool = Query(False)):
    require_host(request)
    state = request.app.state
    usage = await run_in_threadpool(state.storage.usage)
    interfaces = await run_in_threadpool(
        describe_join_interfaces,
        state.join_urls,
        state.settings.advertise_ip
        or (
            state.settings.host
            if state.settings.https and state.settings.host != "0.0.0.0"
            else None
        ),
    )
    return {
        "name": state.settings.room_name,
        "room_code": state.auth.room_code,
        "join_urls": state.join_urls,
        "join_interfaces": interfaces,
        "data_dir": str(state.settings.data_dir),
        "loopback_only": ipaddress.IPv4Address(state.settings.host).is_loopback,
        "network_notice": state.network_notice,
        **usage,
        **state.auth.activity_snapshot(include_sessions=include_sessions),
    }


@router.post("/rotate-code")
async def rotate_code(request: Request):
    session = require_host(request)
    require_csrf(request, session)
    return {"room_code": request.app.state.auth.rotate()}


@router.get("/qr")
async def qr(request: Request, interface: int = Query(0, ge=0)):
    require_host(request)
    urls = request.app.state.join_urls
    if interface >= len(urls):
        raise RoomError(404, "NO_LAN_ADDRESS", "No matching local network address is available.")

    def generate():
        image = qrcode.make(
            urls[interface], image_factory=qrcode.image.svg.SvgPathImage, border=4, box_size=6
        )
        stream = io.BytesIO()
        image.save(stream)
        return stream.getvalue()

    return Response(await run_in_threadpool(generate), media_type="image/svg+xml")
