"""A panel's session as an httpOnly `__Host-` cookie on its own API (E1-12, SYSTEM-REVIEW R6).

The admin panel (admin_session.py) and the owner panel (owner_session.py) share one origin with the
website (ADR-008), so a token kept by a page there could be read by any script on it. The page keeps
no token: the browser sends the cookie, and writes also carry a CSRF token bound to the session (an
HMAC of its id), which the page holds in memory.

    __Host-mizan_admin    on admin-api.allmizan.live
    __Host-mizan_owner    on owner-api.allmizan.live
    both: Secure; HttpOnly; SameSite=Strict; Path=/; no Domain

An API declares its session in its main.py (`app.state.cookie_session`), and the CSRF middleware
checks that one only: on localhost the four APIs receive each other's cookies.
"""
import base64
import hashlib
import hmac
from dataclasses import dataclass

from fastapi import HTTPException, Request, Response

from app.core import keys
from app.core.config import settings
from app.platform.auth.security import decode_token


@dataclass(frozen=True)
class CookieSession:
    cookie: str
    scope: str
    session_key: str  # the label (app/core/keys.py) its tokens are signed with
    csrf_key: str     # the label of its CSRF token's key

    def __post_init__(self):
        if not self.cookie.startswith("__Host-"):
            raise ValueError("A panel's session cookie needs the __Host- prefix: Secure, Path=/, no Domain")

    def payload_of(self, token: str | None) -> dict | None:
        """The claims of a valid, unexpired session; None for anything else (revocation is checked
        by the panel's gate, which reads the database)."""
        if not token:
            return None
        try:
            payload = decode_token(token, key=self.session_key)
        except HTTPException:
            return None
        return payload if payload.get("scope") == self.scope and payload.get("jti") else None

    def read(self, request: Request) -> dict | None:
        """The claims of the session `request` carries, if any."""
        return self.payload_of(request.cookies.get(self.cookie))

    def csrf_token(self, payload: dict) -> str:
        mac = hmac.new(keys.derive(self.csrf_key), str(payload["jti"]).encode(), hashlib.sha256)
        return base64.urlsafe_b64encode(mac.digest()).rstrip(b"=").decode()

    def csrf_ok(self, payload: dict, header: str | None) -> bool:
        return bool(header) and hmac.compare_digest(header.encode(), self.csrf_token(payload).encode())

    def put_on(self, response: Response, token: str) -> None:
        # Always Secure: the __Host- prefix requires it (app/core/cookies.py's rule lists this file).
        response.set_cookie(self.cookie, token, max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60, path="/",
                            secure=True, httponly=True, samesite="strict")

    def clear_from(self, response: Response) -> None:
        response.delete_cookie(self.cookie, path="/", secure=True, httponly=True, samesite="strict")


def from_panel(request: Request) -> bool:
    """A browser names the page's origin on every cross-origin call, and the panels always call
    across origins (allmizan.live -> admin-api. or owner-api.allmizan.live). Workspace and shop hosts
    are same-site with those APIs, so SameSite alone would let their pages use the session. No
    Origin: a same-origin GET (the local dev proxy) or not a browser."""
    origin = request.headers.get("origin")
    return origin is None or origin in settings.CORS_ORIGINS
