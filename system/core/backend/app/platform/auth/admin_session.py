"""The admin panel's session (E1-12, SYSTEM-REVIEW R6).

The panel shares its origin with the website and the owner panel (ADR-008), so a script on any of
them could read whatever the panel keeps in the page. The session therefore lives only in an
httpOnly cookie on the admin API's own host:

    __Host-mizan_admin    Secure; HttpOnly; SameSite=Strict; Path=/; no Domain

The sign-in answer never carries the token, and the panel stores nothing of it. The token is
signed with the admin API's own key (keys.ADMIN_SESSION, SYSTEM-REVIEW R17) and has scope "admin":
the ERP, website and owner APIs neither verify it nor take scoped tokens (get_current_user), and the
admin API takes nothing else: no bearer token, no `access_token` cookie. The scope also keeps out
what SECRET_KEY itself signed before per-purpose keys (still verified until keys.LEGACY_UNTIL).

The browser sends a cookie on its own, so every write must also show that the panel asked for it:
the X-CSRF-Token header carries an HMAC of the session's id (jti), under its own key
(keys.ADMIN_CSRF). The panel gets that value in
the sign-in answer and from GET /auth/me. No other page can read those answers (CORS). The value
cannot be forged, and a sibling host cannot plant it the way it could plant a double-submit cookie
(app/middleware.py checks it). The session is also taken only from the panels' own origins: the
exact CORS_ORIGINS list, never CORS_ORIGIN_REGEX, which admits every workspace's host.
"""
import base64
import hashlib
import hmac

from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import keys
from app.core.config import settings
from app.db.base import get_db
from app.platform.auth.models.user import User
from app.platform.auth.security import create_access_token, decode_token

COOKIE = "__Host-mizan_admin"
SCOPE = "admin"


def is_staff(user: User) -> bool:
    return bool(user.is_superadmin or user.role == "superadmin")


def issue(user: User) -> str:
    return create_access_token({"sub": str(user.id), "username": user.username, "role": user.role,
                                "tid": str(user.tenant_id) if user.tenant_id else None, "scope": SCOPE},
                               key=keys.ADMIN_SESSION)


def payload_of(token: str | None) -> dict | None:
    """The claims of a valid, unexpired admin token; None for anything else (revocation is
    checked by require_admin, which reads the database)."""
    if not token:
        return None
    try:
        payload = decode_token(token, key=keys.ADMIN_SESSION)
    except HTTPException:
        return None
    return payload if payload.get("scope") == SCOPE and payload.get("jti") else None


def csrf_token(payload: dict) -> str:
    mac = hmac.new(keys.derive(keys.ADMIN_CSRF), str(payload["jti"]).encode(), hashlib.sha256)
    return base64.urlsafe_b64encode(mac.digest()).rstrip(b"=").decode()


def csrf_ok(payload: dict, header: str | None) -> bool:
    return bool(header) and hmac.compare_digest(header.encode(), csrf_token(payload).encode())


def from_panel(request: Request) -> bool:
    """A browser names the page's origin on every cross-origin call, and the panel always calls
    across origins (allmizan.live -> admin-api.allmizan.live). No Origin: a same-origin GET (the
    local dev proxy) or not a browser."""
    origin = request.headers.get("origin")
    return origin is None or origin in settings.CORS_ORIGINS


def set_session_cookie(response: Response, token: str) -> None:
    # Always Secure: the __Host- prefix requires it (app/core/cookies.py's rule lists this cookie).
    response.set_cookie(COOKIE, token, max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60, path="/",
                        secure=True, httponly=True, samesite="strict")


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="strict")


async def require_admin(request: Request, db: AsyncSession = Depends(get_db)) -> User:
    """The admin API's gate: a live admin session, used from a panel origin, of a user who is still
    platform staff. Then require_superadmin's cross-workspace reading, as before."""
    from app.dependencies import _session_user, require_superadmin
    from app.platform.auth.sessions import ensure_live

    payload = payload_of(request.cookies.get(COOKIE))
    if payload is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not signed in to the admin panel")
    if not from_panel(request):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="The admin session works only from the admin panel")
    user = await _session_user(db, payload)
    await ensure_live(db, payload, user.tokens_valid_after)
    return await require_superadmin(current_user=user, db=db)
