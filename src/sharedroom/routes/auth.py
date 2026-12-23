from fastapi import APIRouter, Request, Response

from sharedroom.auth import (
    COOKIE_NAME,
    require_csrf,
    require_session,
    secure_equal,
    set_session_cookie,
)
from sharedroom.errors import RoomError
from sharedroom.schemas import JoinRequest

router = APIRouter(prefix="/api/auth")


@router.post("/join")
async def join(payload: JoinRequest, request: Request, response: Response):
    auth = request.app.state.auth
    address = request.client.host if request.client else "unknown"
    auth.check_rate(address)
    if not secure_equal(payload.code, auth.room_code):
        auth.failed(address)
        raise RoomError(
            401,
            "INVALID_CODE",
            "That code is incorrect or expired. Ask the host for the current code.",
        )
    rate = request.app.state.settings.join_requests_per_minute
    request.app.state.traffic.check("join", address, per_minute=rate, burst=min(10, rate))
    session = auth.create(
        "guest",
        payload.display_name,
        request.cookies.get(COOKIE_NAME),
        user_agent=request.headers.get("user-agent", ""),
    )
    set_session_cookie(response, request, session)
    return {"role": session.role, "display_name": session.display_name}


@router.get("/session")
async def session_info(request: Request):
    session = require_session(request)
    return {
        "role": session.role,
        "display_name": session.display_name,
        "csrf_token": session.csrf,
        "expires_in_seconds": request.app.state.settings.session_seconds,
    }


@router.post("/logout")
async def logout(request: Request, response: Response):
    session = require_session(request)
    require_csrf(request, session)
    request.app.state.auth.revoke(session.id)
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}
