"""Signing in to the admin panel (E1-12), and an admin's own sign-in settings. The session is an httpOnly
cookie on this API's host (app/platform/auth/admin_session.py); the panel gets the user and the session's
CSRF token.

Two-step sign-in is off until an admin turns it on for himself, on the panel's Account page (the owner's
decision, 2026-12-27):
- off: the username and password open the session;
- on: the password gives only a short-lived httpOnly challenge cookie, and a code from the admin's
  authenticator app, or a recovery code, opens the session (app/platform/auth/admin_two_step.py).

Whoever holds only a challenge gets no session and no app key. What a session alone must not do takes the
admin's own proof again: a code while two-step is on, the password while it is off (confirm_acting_admin)."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from admin_api.common import record
from app.core.ratelimit import RateLimiter
from app.db.base import get_db
from app.dependencies import _session_user
from app.platform.auth import admin_session as session
from app.platform.auth import admin_two_step as two_step
from app.platform.auth import totp
from app.platform.auth.models.user import User
from app.platform.auth.security import hash_password, verify_password
from app.platform.auth.services import auth as auth_service
from app.platform.auth.sessions import ensure_live, revoke, sessions_end_now

router = APIRouter(prefix="/auth", tags=["admin: session"])

login_limiter = RateLimiter(max_requests=10, window_seconds=60)
# Wrong codes, and wrong passwords typed inside a session, per admin: 5 in 15 minutes, then 429 until the
# window passes.
code_failures = RateLimiter(max_requests=5, window_seconds=900)
WRONG_CODE = "That code didn't work. Use the newest code in your authenticator app, or one of your recovery codes."
WRONG_APP_CODE = "That code didn't work. Use the newest code in your authenticator app."
WRONG_PASSWORD = "That isn't your password."
TOO_MANY = "Too many wrong tries. Wait 15 minutes and try again."
START_AGAIN = "Sign in again: enter your password first."
MIN_PASSWORD = 10


class SignIn(BaseModel):
    username: str = Field(max_length=150)
    password: str = Field(max_length=200)


class Code(BaseModel):
    code: str = Field(min_length=6, max_length=24)


class Password(BaseModel):
    password: str = Field(max_length=200)


class PasswordAndCode(Password, Code):
    pass


class Confirmation(BaseModel):
    """The acting admin's own proof: `code` while their two-step sign-in is on, `password` while it is off."""
    code: str | None = Field(default=None, max_length=24)
    password: str | None = Field(default=None, max_length=200)


class NewPassword(BaseModel):
    code: str | None = Field(default=None, max_length=24)
    current: str = Field(max_length=200)
    new: str = Field(min_length=MIN_PASSWORD, max_length=128)


def _answer(user: User, payload: dict, two_step_on: bool) -> dict:
    return {"id": str(user.id), "username": user.username, "full_name": user.full_name, "role": user.role,
            "is_superadmin": bool(user.is_superadmin), "tenant_id": str(user.tenant_id) if user.tenant_id else None,
            "permissions": [], "is_manager": bool(user.is_manager), "default_warehouse_id": None,
            "two_step": two_step_on, "csrf_token": session.csrf_token(payload)}


def _from_panel(request: Request) -> None:
    if not session.from_panel(request):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Sign in from the admin panel")


async def _challenged(request: Request, db: AsyncSession) -> tuple[User, dict]:
    """The admin whose password opened a challenge, still live, still staff."""
    payload = two_step.challenge_payload(request.cookies.get(two_step.CHALLENGE_COOKIE))
    if payload is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=START_AGAIN)
    user = await _session_user(db, payload)
    await ensure_live(db, payload, user.tokens_valid_after)
    if not session.is_staff(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This account can't use the admin panel.")
    return user, payload


async def _not_locked(user: User) -> str:
    key = f"admin-two-step:{user.id}"
    if await code_failures.count(key) >= code_failures.max_requests:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=TOO_MANY)
    return key


def _signed_in(user: User, body: dict, two_step_on: bool) -> JSONResponse:
    token = session.issue(user)
    resp = JSONResponse({**_answer(user, session.payload_of(token), two_step_on), **body})
    session.set_session_cookie(resp, token)
    resp.delete_cookie(two_step.CHALLENGE_COOKIE, path="/", secure=True, httponly=True, samesite="strict")
    return resp


@router.post("/login")
async def login(data: SignIn, request: Request, db: AsyncSession = Depends(get_db), _=Depends(login_limiter)):
    """The password. The session, or with two-step sign-in on, only a challenge cookie for the code."""
    _from_panel(request)
    user = await auth_service.authenticate(db, data.username, data.password)
    if not session.is_staff(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="This account can't use the admin panel. Ask a teammate to give you access.")
    if await two_step.enabled(db, user.id):
        await db.commit()
        resp = JSONResponse({"step": "code"})
        # Always Secure: the __Host- prefix requires it (app/core/cookies.py's rule lists this cookie).
        resp.set_cookie(two_step.CHALLENGE_COOKIE, two_step.challenge(user), max_age=two_step.CHALLENGE_MINUTES * 60,
                        path="/", secure=True, httponly=True, samesite="strict")
        return resp
    await record(db, user, "platform_signed_in", request=request, second_step="off")
    return _signed_in(user, {}, two_step_on=False)


@router.post("/login/code")
async def login_code(data: Code, request: Request, db: AsyncSession = Depends(get_db), _=Depends(login_limiter)):
    """The second step: a code from the admin's app, or a recovery code. Then the session."""
    _from_panel(request)
    user, payload = await _challenged(request, db)
    key = await _not_locked(user)
    used = await two_step.check(db, user.id, data.code)
    if used is None:
        await db.rollback()
        await code_failures.add(key)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=WRONG_CODE)
    extra = {"recovery_codes_left": len((await two_step.state(db, user.id)).recovery_codes)} if used == "recovery" else {}
    await revoke(db, payload)
    await db.commit()
    await record(db, user, "platform_signed_in", request=request, second_step=used)
    return _signed_in(user, extra, two_step_on=True)


async def _check_password(user: User, password: str) -> None:
    key = await _not_locked(user)
    if not verify_password(password, user.password_hash):
        await code_failures.add(key)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=WRONG_PASSWORD)


async def confirm_with_app(db: AsyncSession, user: User, code: str, recovery: bool = False) -> str:
    """A current code from the admin's own app: a script riding the session in the panel's origin does not
    have the phone. Returns "app", or "recovery" where a recovery code will do."""
    key = await _not_locked(user)
    used = await two_step.check(db, user.id, code, recovery=recovery)
    if used is None:
        await db.rollback()
        await code_failures.add(key)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=WRONG_CODE if recovery else WRONG_APP_CODE)
    return used


async def confirm_acting_admin(db: AsyncSession, user: User, given: Confirmation) -> str:
    """The acting admin's own proof, for what a session alone must not do: a code from their app or, with
    two-step sign-in off, their password. 428 says which one is missing. Returns "app" or "password",
    for the audit log."""
    if await two_step.enabled(db, user.id):
        if not given.code:
            raise HTTPException(status_code=status.HTTP_428_PRECONDITION_REQUIRED,
                                detail="Confirm this with a code from your authenticator app.")
        return await confirm_with_app(db, user, given.code)
    if not given.password:
        raise HTTPException(status_code=status.HTTP_428_PRECONDITION_REQUIRED, detail="Confirm this with your password.")
    await _check_password(user, given.password)
    return "password"


@router.post("/two-step/start")
async def start_two_step(data: Password, db: AsyncSession = Depends(get_db), user: User = Depends(session.require_admin)):
    """Turning two-step sign-in on: your password, then the app's key and ten recovery codes, shown once.
    Nothing changes until POST /auth/two-step/enable gets a code from the app."""
    if await two_step.enabled(db, user.id):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Two-step sign-in is already on.")
    await _check_password(user, data.password)
    started = await two_step.start(db, user.id)
    if started is None:  # turned on meanwhile, in another tab
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Two-step sign-in is already on.")
    await db.commit()
    secret, codes = started
    return {"secret": secret, "otpauth": totp.otpauth_uri(secret, user.username), "recovery_codes": codes}


@router.post("/two-step/enable")
async def enable_two_step(data: Code, request: Request, db: AsyncSession = Depends(get_db),
                          user: User = Depends(session.require_admin)):
    """The app's first code turns it on, within 15 minutes of its key."""
    key = await _not_locked(user)
    if not await two_step.finish(db, user.id, data.code):
        await db.rollback()
        await code_failures.add(key)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="That code didn't work. Use the newest code in your authenticator app; if the key is "
                                   "more than 15 minutes old, start again.")
    await db.commit()
    await record(db, user, "platform_two_step_on", request=request)
    return {"two_step": True}


@router.post("/two-step/disable")
async def disable_two_step(data: PasswordAndCode, request: Request, db: AsyncSession = Depends(get_db),
                           user: User = Depends(session.require_admin)):
    """Turning it off: your password, and a code from the app or a recovery code. The app's key and the
    recovery codes are forgotten."""
    if not await two_step.enabled(db, user.id):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Two-step sign-in is already off.")
    await _check_password(user, data.password)
    used = await confirm_with_app(db, user, data.code, recovery=True)
    await two_step.reset(db, user.id)
    await db.commit()
    await record(db, user, "platform_two_step_off", request=request, confirmed_with=used)
    return {"two_step": False}


@router.post("/recovery-codes")
async def new_recovery_codes(data: Code, db: AsyncSession = Depends(get_db), user: User = Depends(session.require_admin)):
    """Ten new recovery codes; the old ones stop working."""
    await confirm_with_app(db, user, data.code)
    codes = await two_step.renew_recovery_codes(db, user.id)
    await db.commit()
    return {"recovery_codes": codes}


@router.post("/password")
async def change_password(data: NewPassword, request: Request, db: AsyncSession = Depends(get_db),
                          user: User = Depends(session.require_admin)):
    """Your own password: the current one and, with two-step sign-in on, a code (428 without it). Every
    other session ends. It is your workspace login's password too, until platform staff have accounts of
    their own (ADR-022)."""
    if user.owner_account_id:  # the owner's own login: its password is the owner account's (#75)
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="This password is your owner account's: change it in the owner panel.")
    await _check_password(user, data.current)
    if data.new == data.current:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Choose a password you don't use here now.")
    two_step_on = await two_step.enabled(db, user.id)
    if two_step_on:
        await confirm_acting_admin(db, user, Confirmation(code=data.code))
    user.password_hash, user.tokens_valid_after = hash_password(data.new), sessions_end_now()
    await db.commit()
    await record(db, user, "platform_password_changed", request=request)
    return _signed_in(user, {}, two_step_on)


@router.get("/me")
async def me(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(session.require_admin)):
    row = await two_step.state(db, user.id)
    on = row is not None and row.enabled_at is not None
    return {**_answer(user, session.payload_of(request.cookies.get(session.COOKIE)), on),
            "recovery_codes_left": len(row.recovery_codes) if on else None}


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
