"""Ephemeral room credentials, revocable sessions, and bounded guess throttling."""

import hashlib
import ipaddress
import secrets
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass

from fastapi import Request

from sharedroom.config import Settings
from sharedroom.errors import RoomError

COOKIE_NAME = "sharedroom_session"
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
RECENT_ACTIVITY_SECONDS = 60


def classify_user_agent(user_agent: str) -> tuple[str, str]:
    """Coarse, spoofable presentation hints only; never used for authorization."""
    agent = user_agent[:1024].casefold()
    if "ipad" in agent or "tablet" in agent or ("android" in agent and "mobile" not in agent):
        category = "Tablet"
    elif any(marker in agent for marker in ("iphone", "ipod", "android", "windows phone")):
        category = "Mobile"
    elif "mobile" not in agent and any(
        marker in agent for marker in ("windows nt", "macintosh", "x11", "cros")
    ):
        category = "Desktop"
    else:
        category = "Unknown"

    if any(marker in agent for marker in ("edg/", "edga/", "edgios/")):
        browser = "Edge"
    elif any(marker in agent for marker in ("firefox/", "fxios/")):
        browser = "Firefox"
    elif any(marker in agent for marker in ("opr/", "opera", "samsungbrowser/", "vivaldi/")):
        browser = "Unknown"
    elif "chrome/" in agent or "crios/" in agent:
        browser = "Chrome"
    elif "safari/" in agent and "version/" in agent:
        browser = "Safari"
    else:
        browser = "Unknown"
    return category, browser


def secure_equal(left: str, right: str) -> bool:
    return secrets.compare_digest(
        hashlib.sha256(left.encode()).digest(),
        hashlib.sha256(right.encode()).digest(),
    )


def is_loopback(request: Request) -> bool:
    try:
        return request.client is not None and ipaddress.ip_address(request.client.host).is_loopback
    except ValueError:
        return False


@dataclass
class Session:
    id: str
    csrf: str
    role: str
    display_name: str
    last_seen: float
    device_category: str = "Unknown"
    browser_family: str = "Unknown"


class AuthManager:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.room_code = self.new_code()
        self.admin_token = secrets.token_urlsafe(32)
        self.sessions: dict[str, Session] = {}
        self.failures: OrderedDict[str, tuple[int, float]] = OrderedDict()
        self.lock = threading.RLock()

    @staticmethod
    def new_code() -> str:
        return "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))

    def prune(self, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        for key, session in list(self.sessions.items()):
            if now - session.last_seen >= self.settings.session_seconds:
                del self.sessions[key]
        for key, (_, started) in list(self.failures.items()):
            if now - started >= 60:
                del self.failures[key]

    def check_rate(self, address: str) -> None:
        with self.lock:
            self.prune()
            count, _ = self.failures.get(address, (0, 0))
            if count >= 5:
                raise RoomError(429, "TOO_MANY_ATTEMPTS", "Too many attempts. Wait one minute.")

    def failed(self, address: str) -> None:
        with self.lock:
            count, started = self.failures.pop(address, (0, time.monotonic()))
            self.failures[address] = (count + 1, started)
            while len(self.failures) > 2048:
                self.failures.popitem(last=False)

    def create(
        self, role: str, display_name: str, previous: str | None = None, *, user_agent: str = ""
    ) -> Session:
        with self.lock:
            self.prune()
            if previous:
                self.sessions.pop(previous, None)
            if len(self.sessions) >= self.settings.max_sessions:
                raise RoomError(503, "ROOM_BUSY", "This room has reached its session limit.")
            category, browser = classify_user_agent(user_agent)
            session = Session(
                secrets.token_urlsafe(32),
                secrets.token_urlsafe(32),
                role,
                display_name or ("Host" if role == "host" else "Guest"),
                time.monotonic(),
                category,
                browser,
            )
            self.sessions[session.id] = session
            return session

    def get(self, session_id: str | None, *, touch: bool = True) -> Session:
        with self.lock:
            self.prune()
            session = self.sessions.get(session_id or "")
            if session is None:
                raise RoomError(401, "SESSION_EXPIRED", "Your session ended. Join the room again.")
            if touch:
                session.last_seen = time.monotonic()
            return session

    def revoke(self, session_id: str) -> None:
        with self.lock:
            self.sessions.pop(session_id, None)

    def rotate(self) -> str:
        with self.lock:
            old_code = self.room_code
            while self.room_code == old_code:
                self.room_code = self.new_code()
            self.sessions = {
                key: value for key, value in self.sessions.items() if value.role == "host"
            }
            return self.room_code

    def counts(self) -> dict[str, int]:
        return self.activity_snapshot()

    def activity_snapshot(self, *, include_sessions: bool = False) -> dict:
        """Count and optionally serialize the same recent records under one lock/clock."""
        with self.lock:
            now = time.monotonic()
            self.prune(now)
            recent = [
                session
                for session in self.sessions.values()
                if now - session.last_seen < RECENT_ACTIVITY_SECONDS
            ]
            snapshot = {
                "active_sessions": len(self.sessions),
                "recent_sessions": len(recent),
            }
            if include_sessions:
                snapshot.update(
                    {
                        "recent_window_seconds": RECENT_ACTIVITY_SECONDS,
                        "sessions": [
                            {
                                "display_name": session.display_name or "Guest",
                                "role": session.role,
                                "device_category": session.device_category,
                                "browser_family": session.browser_family,
                                "last_seen_seconds_ago": max(0, now - session.last_seen),
                                "activity": "recent",
                            }
                            for session in sorted(
                                recent,
                                key=lambda item: (
                                    item.role != "host",
                                    -item.last_seen,
                                ),
                            )
                        ],
                    }
                )
            return snapshot


def require_session(request: Request) -> Session:
    session = request.app.state.auth.get(request.cookies.get(COOKIE_NAME))
    if session.role == "host" and not is_loopback(request):
        raise RoomError(403, "HOST_LOCAL_ONLY", "Host access requires the loopback address.")
    return session


def require_host(request: Request) -> Session:
    session = require_session(request)
    if session.role != "host":
        raise RoomError(403, "HOST_REQUIRED", "Only the host can do this.")
    return session


def require_csrf(request: Request, session: Session) -> None:
    if not secure_equal(request.headers.get("x-csrf-token", ""), session.csrf):
        raise RoomError(403, "CSRF_REJECTED", "Refresh the room and try again.")


def set_session_cookie(response, request: Request, session: Session) -> None:
    response.set_cookie(
        COOKIE_NAME,
        session.id,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
        path="/",
        max_age=request.app.state.settings.session_seconds,
    )
