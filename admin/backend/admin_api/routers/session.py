"""Signing in to the admin panel (E1-12). The session is an httpOnly cookie on this API's host
(app/platform/auth/admin_session.py); the panel gets the user and the session's CSRF token.

Two steps. First the password. Then either:
- a code from the admin's authenticator app, or a recovery code (app/platform/auth/admin_two_step.py);
- while the admin has no app, a code emailed to their staff address (app/platform/auth/admin_email.py).
  That sign-in also offers the app's set-up.
Between the steps the browser holds only a short-lived httpOnly challenge cookie, which names the step
it opens. The password alone never gives a session or an app key."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ratelimit import RateLimiter
from app.db.base import get_db
from app.dependencies import _session_user
from app.platform.auth import admin_email
from app.platform.auth import admin_session as session
from app.platform.auth import admin_two_step as two_step
from app.platform.auth import totp
from app.platform.auth.models.user import User
from app.platform.auth.services import auth as auth_service
from app.platform.auth.sessions import ensure_live, revoke

router = APIRouter(prefix="/auth", tags=["admin: session"])

login_limiter = RateLimiter(max_requests=10, window_seconds=60)
# Wrong codes per admin, wherever they come from (app, recovery or emailed): 5 in 15 minutes, then
# 429 until the window passes.
code_failures = RateLimiter(max_requests=5, window_seconds=900)
WRONG_CODE = "That code didn't work. Use the newest code in your authenticator app, or one of your recovery codes."
WRONG_EMAILED_CODE = "That code didn't work. Use the newest code we emailed you, or ask for a new one."
TOO_MANY = "Too many wrong codes. Wait 15 minutes and try again."
START_AGAIN = "Sign in again: enter your password first."
CONFIRM_FIRST = "Confirm this with a code: from your authenticator app, or one we email you if you have no app yet."


class SignIn(BaseModel):
    username: str = Field(max_length=150)
    password: str = Field(max_length=200)


class Code(BaseModel):
    code: str = Field(min_length=6, max_length=24)


class EmailCodeFor(BaseModel):
    purpose: str = Field(pattern="^(enrol|confirm)$")


def _answer(user: User, payload: dict, app_on: bool) -> dict:
    return {"id": str(user.id), "username": user.username, "full_name": user.full_name, "role": user.role,
            "is_superadmin": bool(user.is_superadmin), "tenant_id": str(user.tenant_id) if user.tenant_id else None,
            "permissions": [], "is_manager": bool(user.is_manager), "default_warehouse_id": None,
            "two_step": app_on, "csrf_token": session.csrf_token(payload)}


def _from_panel(request: Request) -> None:
    if not session.from_panel(request):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Sign in from the admin panel")


def _set_challenge(resp: JSONResponse, user: User, stage: str) -> JSONResponse:
    # Always Secure: the __Host- prefix requires it (app/core/cookies.py's rule lists this cookie).
    resp.set_cookie(two_step.CHALLENGE_COOKIE, two_step.challenge(user, stage), max_age=two_step.CHALLENGE_MINUTES * 60,
                    path="/", secure=True, httponly=True, samesite="strict")
    return resp


async def _challenged(request: Request, db: AsyncSession, stage: str) -> tuple[User, dict]:
    """The admin whose password opened a challenge for `stage`, still live, still staff."""
    payload = two_step.challenge_payload(request.cookies.get(two_step.CHALLENGE_COOKIE), stage)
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


def _signed_in(user: User, body: dict, app_on: bool) -> JSONResponse:
    token = session.issue(user)
    resp = JSONResponse({**_answer(user, session.payload_of(token), app_on), **body})
    session.set_session_cookie(resp, token)
    resp.delete_cookie(two_step.CHALLENGE_COOKIE, path="/", secure=True, httponly=True, samesite="strict")
    return resp


@router.post("/login")
async def login(data: SignIn, request: Request, db: AsyncSession = Depends(get_db), _=Depends(login_limiter)):
    """The password. No session and no app key: a challenge cookie for the second step. An admin with
    no app gets a code at their staff address."""
    _from_panel(request)
    user = await auth_service.authenticate(db, data.username, data.password)
    if not session.is_staff(user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="This account can't use the admin panel. Ask a teammate to give you access.")
    if await two_step.enabled(db, user.id):
        await db.commit()
        return _set_challenge(JSONResponse({"step": "code"}), user, "code")
    email = await admin_email.usable_address(db, user)  # the address on file, never one from the request
    body = {"step": "email", "to": admin_email.mask(email), "sent": True}
    try:
        await admin_email.send_code(db, user, "sign_in", email)
    except HTTPException as limited:  # asked again too soon: the code already sent still works
        if limited.status_code != status.HTTP_429_TOO_MANY_REQUESTS:
            raise
        body.update(sent=False, detail=limited.detail)
    return _set_challenge(JSONResponse(body), user, "email")


@router.post("/login/email-code/send")
async def resend_email_code(request: Request, db: AsyncSession = Depends(get_db), _=Depends(login_limiter)):
    """A new emailed code for this sign-in (the previous one stops working)."""
    _from_panel(request)
    user, _payload = await _challenged(request, db, "email")
    email = await admin_email.usable_address(db, user)
    await admin_email.send_code(db, user, "sign_in", email)
    return {"to": admin_email.mask(email)}


@router.post("/login/email-code")
async def login_email_code(data: Code, request: Request, db: AsyncSession = Depends(get_db), _=Depends(login_limiter)):
    """The second step of an admin with no app: the emailed code. Then the session, the address counts
    as proven, and the app's set-up is offered (its key, turned on by POST /auth/two-step/enable)."""
    _from_panel(request)
    user, payload = await _challenged(request, db, "email")
    key = await _not_locked(user)
    if await two_step.enabled(db, user.id):  # an emailed code never opens an admin who has an app
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="Your authenticator app is set up: sign in again and use its code.")
    email = await admin_email.usable_address(db, user)
    if not await admin_email.check_code(db, user, "sign_in", data.code, email):
        await code_failures.add(key)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=WRONG_EMAILED_CODE)
    await admin_email.mark_verified(db, user.id, email)
    secret = await two_step.start(db, user.id)
    await revoke(db, payload)  # the challenge works once
    await db.commit()
    setup = {"secret": secret, "otpauth": totp.otpauth_uri(secret, user.username)} if secret else None
    return _signed_in(user, {"setup": setup}, app_on=False)


@router.post("/login/code")
async def login_code(data: Code, request: Request, db: AsyncSession = Depends(get_db), _=Depends(login_limiter)):
    """The second step of an admin with an app: its code, or a recovery code. Then the session."""
    _from_panel(request)
    user, payload = await _challenged(request, db, "code")
    key = await _not_locked(user)
    used = await two_step.check(db, user.id, data.code)
    if used is None:
        await db.rollback()
        await code_failures.add(key)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=WRONG_CODE)
    extra = {"recovery_codes_left": len((await two_step.state(db, user.id)).recovery_codes)} if used == "recovery" else {}
    await revoke(db, payload)
    await db.commit()
    return _signed_in(user, extra, app_on=True)


async def confirm_with_app(db: AsyncSession, user: User, code: str) -> None:
    """A current code from the admin's own app, for what the session alone must not do: a script
    riding the session in the panel's origin does not have the phone."""
    key = await _not_locked(user)
    if await two_step.check(db, user.id, code, recovery=False) is None:
        await db.rollback()
        await code_failures.add(key)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="That code didn't work. Use the newest code in your authenticator app.")


async def confirm_acting_admin(db: AsyncSession, user: User, code: str | None) -> str:
    """The acting admin's own confirmation, for what a session alone must not do: a current code from
    their app or, while they have none, a code emailed to their staff address (POST /auth/email-code,
    purpose "confirm"). 428 without a code. Returns "app" or "email", for the audit log."""
    if not code:
        raise HTTPException(status_code=status.HTTP_428_PRECONDITION_REQUIRED, detail=CONFIRM_FIRST)
    if await two_step.enabled(db, user.id):
        await confirm_with_app(db, user, code)
        return "app"
    key = await _not_locked(user)
    email = await admin_email.usable_address(db, user)
    if not await admin_email.check_code(db, user, "confirm", code, email):
        await code_failures.add(key)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=WRONG_EMAILED_CODE)
    return "email"


@router.post("/email-code")
async def email_code(data: EmailCodeFor, db: AsyncSession = Depends(get_db), user: User = Depends(session.require_admin)):
    """A code at your staff address, to set up your app ("enrol") or, while you have none, to confirm
    an action ("confirm")."""
    if await two_step.enabled(db, user.id):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Your authenticator app is set up: use its code.")
    email = await admin_email.usable_address(db, user)
    await admin_email.send_code(db, user, data.purpose, email)
    return {"to": admin_email.mask(email)}


@router.post("/two-step/start")
async def start_two_step(data: Code, db: AsyncSession = Depends(get_db), user: User = Depends(session.require_admin)):
    """Set up your app from inside a session: a fresh emailed code ("enrol") first, then its key."""
    if await two_step.enabled(db, user.id):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Your authenticator app is already set up.")
    key = await _not_locked(user)
    email = await admin_email.usable_address(db, user)
    if not await admin_email.check_code(db, user, "enrol", data.code, email):
        await code_failures.add(key)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=WRONG_EMAILED_CODE)
    secret = await two_step.start(db, user.id)
    await db.commit()
    return {"secret": secret, "otpauth": totp.otpauth_uri(secret, user.username)}


@router.post("/two-step/enable")
async def enable_two_step(data: Code, db: AsyncSession = Depends(get_db), user: User = Depends(session.require_admin)):
    """The app's first code turns it on, within 15 minutes of its key; the ten recovery codes, once."""
    key = await _not_locked(user)
    codes = await two_step.finish(db, user.id, data.code)
    if codes is None:
        await db.rollback()
        await code_failures.add(key)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="That code didn't work. Use the newest code in your authenticator app; if the key is "
                                   "more than 15 minutes old, start the set-up again.")
    await db.commit()
    return {"recovery_codes": codes}


@router.post("/recovery-codes")
async def new_recovery_codes(data: Code, db: AsyncSession = Depends(get_db), user: User = Depends(session.require_admin)):
    """Ten new recovery codes; the old ones stop working."""
    await confirm_with_app(db, user, data.code)
    codes = await two_step.renew_recovery_codes(db, user.id)
    await db.commit()
    return {"recovery_codes": codes}


@router.get("/me")
async def me(request: Request, db: AsyncSession = Depends(get_db), user: User = Depends(session.require_admin)):
    return _answer(user, session.payload_of(request.cookies.get(session.COOKIE)), await two_step.enabled(db, user.id))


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
