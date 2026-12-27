import uuid
from datetime import UTC, datetime, timedelta

import bcrypt
from fastapi import HTTPException, Request, status
from jose import JWTError, jwt

from app.core import keys
from app.core.config import settings

# Each kind of token is signed with its own key (app/core/keys.py), so a token of one kind never
# verifies as another, whatever its claims say. Workspace sessions carry no scope; the admin API's
# have scope "admin" (its httpOnly cookie, app/platform/auth/admin_session.py).
KEY_BY_SCOPE = {None: keys.ERP_SESSION, "print": keys.PRINT_TOKEN, "owner": keys.OWNER_SESSION,
                "developer": keys.DEVELOPER_SESSION, "admin": keys.ADMIN_SESSION}


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode(), hashed.encode())


def session_key(request: Request | None) -> str:
    """The key of the sessions of the API serving `request`: the admin API's own (its main.py sets
    `app.state.session_key`), otherwise the ERP's. The four APIs share one process in production,
    so this is decided per app, not per process."""
    app = request.scope.get("app") if request is not None else None
    return getattr(getattr(app, "state", None), "session_key", None) or keys.ERP_SESSION


def create_access_token(data: dict, expires_delta: timedelta | None = None, *, key: str | None = None) -> str:
    """A JWT signed with `key`, by default the key of the token's scope (KEY_BY_SCOPE)."""
    to_encode = data.copy()
    now = datetime.now(UTC)
    expire = now + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode["exp"] = expire
    to_encode["iat"] = now
    to_encode["iat_ms"] = int(now.timestamp() * 1000)  # exact issue time: sessions ended "before now" (#77)
    to_encode["jti"] = str(uuid.uuid4())
    return jwt.encode(to_encode, keys.derive(key or KEY_BY_SCOPE[data.get("scope")]), algorithm=settings.ALGORITHM)


def decode_token(token: str, *, key: str) -> dict:
    """The claims of a token signed with `key`. Until keys.LEGACY_UNTIL, a token signed with
    SECRET_KEY itself (issued before per-purpose keys) is still accepted; callers check its scope."""
    for secret in (keys.derive(key), keys.legacy()):
        if secret is None:
            continue
        try:
            return jwt.decode(token, secret, algorithms=[settings.ALGORITHM])
        except JWTError:
            continue
    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")
