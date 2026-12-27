"""The owner panel's session (E1-12 part 2): an httpOnly `__Host-` cookie on the owner API
(cookie_session.py). It was a bearer token in localStorage, on the origin the website and the admin
panel share.

Owners sign in on the system API (owner_login.py: it also sends employees and platform staff where
they belong) and sign up on the website API. A `__Host-` cookie belongs to the host that sets it, so
those two answer with a one-time code instead, and the page trades it at the owner API's
`POST /account/session` for the cookie. A code lasts a minute, works once, never travels in a URL,
and opens nothing by itself.
"""
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, Response, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import keys
from app.core.config import settings
from app.framework import signed
from app.platform.auth.cookie_session import CookieSession
from app.platform.auth.models.owner import OwnerAccount
from app.platform.auth.security import create_access_token

SESSION = CookieSession(cookie="__Host-mizan_owner", scope="owner", session_key=keys.OWNER_SESSION, csrf_key=keys.OWNER_CSRF)
EXCHANGE = "owner-session"  # the code's purpose, with its own key (app/framework/signed.py)
EXCHANGE_SECONDS = 60


def issue(owner: OwnerAccount) -> str:
    return create_access_token({"sub": str(owner.id), "scope": SESSION.scope}, key=SESSION.session_key)


def exchange_code(owner: OwnerAccount) -> str:
    """What a sign-in gives the page: a one-time code for the owner API."""
    return signed.sign(EXCHANGE, {"o": str(owner.id), "n": str(uuid.uuid4()), "ms": int(datetime.now(UTC).timestamp() * 1000)},
                       EXCHANGE_SECONDS)


async def redeem(db: AsyncSession, code: str) -> OwnerAccount:
    """The owner a code was given to, once (401 otherwise). The caller commits."""
    from app.platform.auth.sessions import ensure_live

    refused = HTTPException(status.HTTP_401_UNAUTHORIZED, "انتهت مهلة تسجيل الدخول؛ سجّل الدخول مرة أخرى.")
    try:
        data = signed.verify(EXCHANGE, code)
        owner_id, nonce, issued = uuid.UUID(str(data["o"])), str(uuid.UUID(str(data["n"]))), int(data["ms"])
    except (signed.InvalidToken, KeyError, TypeError, ValueError):
        raise refused from None
    # Used codes go where signed-out sessions go (sessions.py), until they would have expired. The
    # insert decides: of two requests with one code, only one gets a row back.
    first = await db.scalar(text(
        "INSERT INTO revoked_tokens (jti, expires_at) VALUES (:n, :e) ON CONFLICT DO NOTHING RETURNING jti"
    ), {"n": nonce, "e": datetime.now(UTC) + timedelta(seconds=2 * EXCHANGE_SECONDS)})
    owner = await db.get(OwnerAccount, owner_id) if first else None
    if owner is None or not owner.is_active:
        raise refused
    await ensure_live(db, {"iat_ms": issued}, owner.tokens_valid_after)
    return owner


def open_on(response: Response, owner: OwnerAccount) -> dict:
    """Start the owner's session on `response`. The body for the page: the CSRF token its writes
    carry, and how long the session lasts. Never the session itself."""
    token = issue(owner)
    SESSION.put_on(response, token)
    return {"csrf_token": SESSION.csrf_token(SESSION.payload_of(token)), "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60}
