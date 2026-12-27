"""The owner's session and profile. Signing in starts on the system API (app.platform.auth.routes.
owner_login) and ends here, with the session's cookie (app.platform.auth.owner_session)."""
from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ratelimit import RateLimiter
from app.platform.auth.security import hash_password, verify_password
from app.db.base import get_db
from app.platform.auth import owner_session
from app.platform.auth.cookie_session import from_panel
from app.platform.auth.models.owner import OwnerAccount
from app.platform.auth.services.owners import get_current_owner

router = APIRouter(prefix="/account", tags=["account"])

# Wrong current passwords per owner: a session alone (a stolen token) can't guess its way to an
# email or password change.
password_failures = RateLimiter(max_requests=5, window_seconds=900)


def email_enabled() -> bool:
    from app.platform.notifications.service import email_enabled as enabled

    return enabled()


async def profile(db: AsyncSession, o: OwnerAccount) -> dict:
    from app.platform.auth.services.owner_mail import pending_change

    pending = await pending_change(db, o)
    return {
        "id": str(o.id),
        "login": o.login,
        "full_name": o.full_name,
        "email": o.email,
        "email_verified": bool(o.email and o.email_verified_at),
        # A new address waiting for its code; `email` stays in force until then.
        "pending_email": pending.new_email if pending else None,
        "email_service": email_enabled(),
        "phone": o.phone,
        "tour_done": bool((o.settings or {}).get("tour_done_at")),
        "created_at": o.created_at.isoformat() if o.created_at else None,
    }


async def check_current_password(owner: OwnerAccount, password: str | None, missing: str) -> None:
    """400 unless `password` is the owner's; after five wrong ones in 15 minutes, 429."""
    key = f"owner-password:{owner.id}"
    if await password_failures.count(key) >= password_failures.max_requests:
        raise HTTPException(status_code=429, detail="محاولات كثيرة بكلمة مرور خاطئة؛ حاول بعد 15 دقيقة.")
    if not password:
        raise HTTPException(status_code=400, detail=missing)
    if not verify_password(password, owner.password_hash):
        await password_failures.add(key)
        raise HTTPException(status_code=400, detail="كلمة المرور الحالية غير صحيحة")


class SessionCode(BaseModel):
    code: str = Field(min_length=16, max_length=1024)


@router.post("/session")
async def open_session(data: SessionCode, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    """Trade the one-time code of a sign-in or signup for the session's cookie."""
    if not from_panel(request):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Sign in from the owner panel")
    owner = await owner_session.redeem(db, data.code)
    await db.commit()
    return owner_session.open_on(response, owner)


@router.get("/me")
async def me(db: AsyncSession = Depends(get_db), owner: OwnerAccount = Depends(get_current_owner)):
    """The profile, and the session's CSRF token: a page keeps it in memory only, so it asks again
    after a reload."""
    return {**await profile(db, owner), "csrf_token": owner_session.SESSION.csrf_token(owner.token_payload)}


class ProfileUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=128)
    email: str | None = Field(default=None, max_length=254, pattern=r"^$|^[^@\s]+@[^@\s]+\.[^@\s]+$")
    phone: str | None = Field(default=None, max_length=32, pattern=r"^$|^[0-9+ ]{6,32}$")
    # Needed to change the email: the address resets the password of every workspace login.
    current_password: str | None = Field(default=None, max_length=128)


@router.patch("/me")
async def update_me(data: ProfileUpdate, db: AsyncSession = Depends(get_db), owner: OwnerAccount = Depends(get_current_owner)):
    """The name and phone with the session. A new email needs the current password, and stays
    pending (the old one in force) until its code proves it; the old verified address is told."""
    from app.platform.auth.services import owner_mail

    if data.full_name is not None:
        owner.full_name = data.full_name.strip()
    if data.phone is not None:
        owner.phone = data.phone.strip() or None
    new = (data.email or "").strip().lower()
    if data.email is not None and new != (owner.email or "").lower():
        if not new:
            raise HTTPException(status_code=422, detail="لا يمكن حذف البريد الإلكتروني؛ اكتب بريدًا آخر بدلًا منه.")
        pending = await owner_mail.pending_change(db, owner)
        if pending is None or pending.new_email != new:  # the same pending address again: nothing new
            await check_current_password(owner, data.current_password, "اكتب كلمة المرور الحالية لتغيير البريد الإلكتروني.")
            await owner_mail.request_email_change(db, owner, new)
    await db.commit()
    return await profile(db, owner)


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


@router.post("/password")
async def change_password(data: PasswordChange, response: Response, db: AsyncSession = Depends(get_db),
                          owner: OwnerAccount = Depends(get_current_owner)):
    await check_current_password(owner, data.current_password, "كلمة المرور الحالية غير صحيحة")
    from app.platform.auth.services.owner_mail import set_owner_password

    # Every session ends (#77), and this page gets a new one; the workspaces' logins take the same password.
    changed = await set_owner_password(db, owner, hash_password(data.new_password))
    await db.commit()
    return {"ok": True, "workspace_logins_updated": changed, **owner_session.open_on(response, owner)}


# ── Verifying the email (#72) ───────────────────────────────────────────────────

@router.post("/email/send-code")
async def send_email_code(db: AsyncSession = Depends(get_db), owner: OwnerAccount = Depends(get_current_owner)):
    """Email a code to the pending address (or an unverified one on the account), to prove it."""
    from app.platform.auth.services import owner_mail

    pending = await owner_mail.pending_change(db, owner)
    if pending is not None:
        target = pending.new_email
    elif not owner.email:
        raise HTTPException(status_code=422, detail="أضف بريدك الإلكتروني أولًا")
    elif owner.email_verified_at:
        return {"ok": True, "already": True}
    else:
        target = owner.email
    await owner_mail.send_code(db, owner, "verify_email", target)
    return {"ok": True, "to": owner_mail.mask(target)}


class EmailCode(BaseModel):
    code: str = Field(min_length=6, max_length=12)


@router.post("/email/verify")
async def verify_email(data: EmailCode, db: AsyncSession = Depends(get_db), owner: OwnerAccount = Depends(get_current_owner)):
    """Prove the pending address (it becomes the account's) or an unverified one on the account."""
    from app.platform.auth.services import owner_mail

    from sqlalchemy import func, select

    row = await owner_mail.check_code(db, owner, "verify_email", data.code)
    sent_to = (row.email or "").lower()
    pending = await owner_mail.pending_change(db, owner)
    if pending is not None and sent_to == pending.new_email.lower():
        pass
    elif pending is None and not owner.email_verified_at and sent_to == (owner.email or "").lower():
        pass
    else:
        raise HTTPException(status_code=409, detail="تغيّر بريدك بعد إرسال الرمز؛ اطلب رمزًا جديدًا.")
    # One verified owner per address: it is how a forgotten password is reset (#71).
    if await db.scalar(select(OwnerAccount.id).where(func.lower(OwnerAccount.email) == sent_to,
                                                     OwnerAccount.email_verified_at.is_not(None), OwnerAccount.id != owner.id).limit(1)):
        raise HTTPException(status_code=409, detail="هذا البريد مؤكَّد لحساب آخر على ميزان؛ استخدم بريدًا غيره.")
    if pending is not None:
        await owner_mail.apply_change(db, owner, pending)
    else:
        owner.email_verified_at = datetime.now(UTC)
    await db.commit()
    return await profile(db, owner)


@router.delete("/email/pending")
async def cancel_pending_email(db: AsyncSession = Depends(get_db), owner: OwnerAccount = Depends(get_current_owner)):
    """Withdraw the pending address; the account keeps the one it has."""
    from app.platform.auth.services import owner_mail

    await owner_mail.cancel_pending(db, owner)
    await db.commit()
    return await profile(db, owner)


class EmailUndo(BaseModel):
    token: str = Field(min_length=16, max_length=1024)


@router.post("/email/undo")
async def undo_email_change(data: EmailUndo, db: AsyncSession = Depends(get_db)):
    """From the link in the notice to the old address (no session: whoever reads that mailbox may
    be signed out): the old address is back, every session ends, and unless the account is linked to
    platform staff the password must be chosen again through "forgot password"."""
    from app.platform.auth.services import owner_mail

    owner, new_password_needed = await owner_mail.undo_change(db, data.token)
    return {"ok": True, "email": owner_mail.mask(owner.email), "login": owner.login, "new_password_needed": new_password_needed}


@router.post("/logout", status_code=204)
async def logout(request: Request, db: AsyncSession = Depends(get_db)):
    """Ends this session on the server too (#77): its token is refused from now on."""
    from app.platform.auth.sessions import revoke

    payload = owner_session.SESSION.read(request)
    if payload:
        await revoke(db, payload)
        await db.commit()
    resp = Response(status_code=204)
    owner_session.SESSION.clear_from(resp)
    return resp


@router.post("/tour-done")
async def tour_done(db: AsyncSession = Depends(get_db), owner: OwnerAccount = Depends(get_current_owner)):
    owner.settings = {**(owner.settings or {}), "tour_done_at": datetime.now(UTC).isoformat()}
    await db.commit()
    return await profile(db, owner)
