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

The cookie, its CSRF token and the origin rule are shared with the owner panel (cookie_session.py).
"""
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import keys
from app.db.base import get_db
from app.platform.auth.cookie_session import CookieSession, from_panel
from app.platform.auth.models.user import User
from app.platform.auth.security import create_access_token

COOKIE = "__Host-mizan_admin"
SCOPE = "admin"
SESSION = CookieSession(cookie=COOKIE, scope=SCOPE, session_key=keys.ADMIN_SESSION, csrf_key=keys.ADMIN_CSRF)


def is_staff(user: User) -> bool:
    return bool(user.is_superadmin or user.role == "superadmin")


def issue(user: User) -> str:
    return create_access_token({"sub": str(user.id), "username": user.username, "role": user.role,
                                "tid": str(user.tenant_id) if user.tenant_id else None, "scope": SCOPE},
                               key=keys.ADMIN_SESSION)


payload_of = SESSION.payload_of
csrf_token = SESSION.csrf_token
csrf_ok = SESSION.csrf_ok
set_session_cookie = SESSION.put_on
clear_session_cookie = SESSION.clear_from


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
