"""Signing in to the admin panel (E1-12). The session is an httpOnly cookie on this API's host
(app/platform/auth/admin_session.py); the panel gets the user and the session's CSRF token.

Two steps: the password, then a code from an authenticator app or a recovery code
(app/platform/auth/admin_two_step.py). Between them the browser holds only a short-lived httpOnly
challenge cookie. An admin who has no second step yet sets it up in the same sign-in."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ratelimit import RateLimiter
from app.db.base import get_db
from app.dependencies import _session_user
from app.platform.auth import admin_session as session
from app.platform.auth import admin_two_step as two_step
from app.platform.auth import totp
from app.platform.auth.models.user import User
from app.platform.auth.services import auth as auth_service
from app.platform.auth.sessions import ensure_live, revoke

router = APIRouter(prefix="/auth", tags=["admin: session"])

login_limiter = RateLimiter(max_requests=10, window_seconds=60)
# Wrong codes per admin, wherever they come from: 5 in 15 minutes, then 429 until the window passes.
code_failures = RateLimiter(max_requests=5, window_seconds=900)
WRONG_CODE = "That code didn't work. Use the newest code in your authenticator app, or one of your recovery codes."


class SignIn(BaseModel):
    username: str = Field(max_length=150)
    password: str = Field(max_length=200)


class Code(BaseModel):
    code: str = Field(min_length=6, max_length=24)


def _answer(user: User, payload: dict) -> dict:
    return {"id": str(user.id), "username": user.username, "full_name": user.full_name, "role": user.role,
            "is_superadmin": bool(user.is_superadmin), "tenant_id": str(user.tenant_id) if user.tenant_id else None,
            "permissions": [], "is_manager": bool(user.is_manager), "default_warehouse_id": None,
            "csrf_token": session.csrf_token(payload)}


@router.post("/login")
async def login(data: SignIn, request: Request, db: AsyncSession = Depends(get_db), _=Depends(login_limiter)):
    """The password. No session yet: a challenge cookie, and what the second step needs."""
    if not session.from_panel(request):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Sign in from the admin panel")
    user = await auth_service.authenticate(db, data.username, data.password)
    if not session.is_staff(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="This account can't use the admin panel. Ask a teammate to give you access.")
    row = await two_step.state(db, user.id)
    secret = await two_step.start(db, user.id) if row is None or row.enabled_at is None else None
    await db.commit()
    body = {"step": "setup", "secret": secret, "otpauth": totp.otpauth_uri(secret, user.username)} if secret else {"step": "code"}
    resp = JSONResponse(body)
    resp.set_cookie(two_step.CHALLENGE_COOKIE, two_step.challenge(user), max_age=two_step.CHALLENGE_MINUTES * 60,
                    path="/", secure=True, httponly=True, samesite="strict")
    return resp


@router.post("/login/code")
async def login_code(data: Code, request: Request, db: AsyncSession = Depends(get_db), _=Depends(login_limiter)):
    """The second step: a code from the app (or, once set up, a recovery code). Then the session.
    Setting up answers the ten recovery codes, once."""
    if not session.from_panel(request):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Sign in from the admin panel")
    payload = two_step.challenge_payload(request.cookies.get(two_step.CHALLENGE_COOKIE))
    if payload is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sign in again: enter your password first.")
    user = await _session_user(db, payload)
    await ensure_live(db, payload, user.tokens_valid_after)
    if not session.is_staff(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This account can't use the admin panel.")
    key = f"admin-two-step:{user.id}"
    if await code_failures.count(key) >= code_failures.max_requests:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                            detail="Too many wrong codes. Wait 15 minutes and sign in again.")
    row = await two_step.state(db, user.id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sign in again: enter your password first.")
    extra: dict = {}
    if row.enabled_at is None:
        codes = await two_step.finish(db, user.id, data.code)
        ok = codes is not None
        extra["recovery_codes"] = codes
    else:
        used = await two_step.check(db, user.id, data.code)
        ok = used is not None
        if used == "recovery":
            extra["recovery_codes_left"] = len((await two_step.state(db, user.id)).recovery_codes)
    if not ok:
        await db.rollback()
        await code_failures.add(key)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=WRONG_CODE)
    await revoke(db, payload)  # the challenge works once
    await db.commit()
    token = session.issue(user)
    resp = JSONResponse({**_answer(user, session.payload_of(token)), **extra})
    session.set_session_cookie(resp, token)
    resp.delete_cookie(two_step.CHALLENGE_COOKIE, path="/", secure=True, httponly=True, samesite="strict")
    return resp


async def confirm_with_app(db: AsyncSession, user: User, code: str) -> None:
    """A current code from the admin's own app, for what the session alone must not do: a script
    riding the session in the panel's origin does not have the phone."""
    key = f"admin-two-step:{user.id}"
    if await code_failures.count(key) >= code_failures.max_requests:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Too many wrong codes. Wait 15 minutes.")
    if await two_step.check(db, user.id, code, recovery=False) is None:
        await db.rollback()
        await code_failures.add(key)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="That code didn't work. Use the newest code in your authenticator app.")


@router.post("/recovery-codes")
async def new_recovery_codes(data: Code, db: AsyncSession = Depends(get_db), user: User = Depends(session.require_admin)):
    """Ten new recovery codes; the old ones stop working."""
    await confirm_with_app(db, user, data.code)
    codes = await two_step.renew_recovery_codes(db, user.id)
    await db.commit()
    return {"recovery_codes": codes}


@router.get("/me")
async def me(request: Request, user: User = Depends(session.require_admin)):
    return _answer(user, session.payload_of(request.cookies.get(session.COOKIE)))


@router.post("/logout", status_code=204)
async def logout(request: Request, db: AsyncSession = Depends(get_db)):
    """Ends this session on the server too (#77): its token is refused from now on."""
    payload = session.payload_of(request.cookies.get(session.COOKIE))
    if payload:
        await revoke(db, payload)
        await db.commit()
    resp = Response(status_code=204)
    session.clear_session_cookie(resp)
    return resp
