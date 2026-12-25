"""Platform admins' staff address, and the codes emailed to it (E1-12).

Each platform admin's emailed codes go to their staff address. They need one to sign in until they
set up an authenticator app, to set one up, and to confirm actions while they have none. It is kept in
admin_two_step.email and set only by:
- the operator, with the SQL in docs/SECURITY_STANDARDS.md §1a (the first admin on a new server);
- a teammate in the admin panel, who confirms with their own app (admin_api/routers/team.py).
It is never set by the admin themselves or through the owner panel. It must not be the mailbox of the
admin's owner account either, because the owner panel can change that address. The first emailed code
accepted at sign-in proves the address (email_verified_at).

Codes follow owner_mail's rules: 6 digits, only a keyed hash is stored (keys.ADMIN_EMAIL_CODE), valid
15 minutes, used once, 5 tries. Asking again replaces the previous one; at most one a minute and 3 an
hour per admin and purpose. Platform tables: no workspace bound.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import keys
from app.platform.auth.services import owner_mail

PURPOSES = ("sign_in", "enrol", "confirm")
CODE_MINUTES = owner_mail.CODE_MINUTES
MAX_ATTEMPTS = owner_mail.MAX_ATTEMPTS
PER_HOUR = owner_mail.PER_HOUR
ADDRESS_RE = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")

NO_ADDRESS = ("No staff email address is set for your account, so no code can be sent. Ask a teammate to set one on "
              "the Team page, or ask the operator (docs/SECURITY_STANDARDS.md §1a).")
SAME_AS_OWNER = ("Your staff email address is also your owner account's address, and that can't be used here. Ask a "
                 "teammate or the operator to set a different one.")
NO_MAIL = ("This server can't send email yet, so no code can be sent. Ask the operator to set up mail "
           "(EMAIL_SMTP_HOST, or a Resend or SendGrid key).")
mask = owner_mail.mask


def normalize(email: str) -> str:
    return email.strip().lower()


async def address_on_file(db: AsyncSession, user) -> tuple[str, bool] | None:
    """The admin's staff address and whether an emailed code has proven it, or None if none is set."""
    row = (await db.execute(text("SELECT email, email_verified_at FROM admin_two_step WHERE user_id = :u"),
                            {"u": user.id})).first()
    if row is None or not row.email:
        return None
    return row.email, row.email_verified_at is not None


async def owner_mailbox(db: AsyncSession, user) -> str | None:
    """The address of the owner account linked to the admin's user, which the owner panel can change."""
    if not user.owner_account_id:
        return None
    return await db.scalar(text("SELECT lower(email) FROM owner_accounts WHERE id = :o"), {"o": user.owner_account_id})


async def usable_address(db: AsyncSession, user) -> str:
    """Where to email the admin's codes, or an HTTPException that says why they can't be sent."""
    found = await address_on_file(db, user)
    if found is None:
        raise HTTPException(status_code=409, detail=NO_ADDRESS)
    if found[0] == await owner_mailbox(db, user):
        raise HTTPException(status_code=409, detail=SAME_AS_OWNER)
    try:
        owner_mail.require_email_service()
    except HTTPException:
        raise HTTPException(status_code=503, detail=NO_MAIL) from None
    return found[0]


async def set_address(db: AsyncSession, user_id: uuid.UUID, email: str) -> None:
    """A new staff address, not proven yet: the next code accepted at sign-in proves it. The caller commits."""
    await db.execute(text(
        "INSERT INTO admin_two_step (user_id, email) VALUES (:u, :e) "
        "ON CONFLICT (user_id) DO UPDATE SET email = EXCLUDED.email, email_verified_at = NULL"),
        {"u": user_id, "e": normalize(email)})


async def mark_verified(db: AsyncSession, user_id: uuid.UUID, email: str) -> None:
    await db.execute(text("UPDATE admin_two_step SET email_verified_at = now() "
                          "WHERE user_id = :u AND email = :e AND email_verified_at IS NULL"), {"u": user_id, "e": email})


def _hash(user_id, purpose: str, code: str) -> str:
    return hmac.new(keys.derive(keys.ADMIN_EMAIL_CODE), f"{user_id}:{purpose}:{code}".encode(), hashlib.sha256).hexdigest()


async def send_code(db: AsyncSession, user, purpose: str, email: str) -> None:
    """Email a new code for `purpose` (the previous one stops working). Commits."""
    from app.platform.notifications.emails import code_email
    from app.platform.notifications.service import send_email

    assert purpose in PURPOSES
    now = datetime.now(UTC)
    recent = (await db.execute(text(
        "SELECT created_at FROM admin_email_codes WHERE user_id = :u AND purpose = :p AND created_at > :since "
        "ORDER BY created_at DESC"), {"u": user.id, "p": purpose, "since": now - timedelta(hours=1)})).scalars().all()
    if recent and recent[0] > now - timedelta(seconds=60):
        raise HTTPException(status_code=429, detail="A code was sent a moment ago. Wait a minute before asking for another.")
    if len(recent) >= PER_HOUR:
        raise HTTPException(status_code=429, detail=f"You asked for {PER_HOUR} codes in the last hour. Try again later.")
    await db.execute(text("UPDATE admin_email_codes SET used_at = :now WHERE user_id = :u AND purpose = :p AND used_at IS NULL"),
                     {"u": user.id, "p": purpose, "now": now})
    code = f"{secrets.randbelow(1_000_000):06d}"
    await db.execute(text(
        "INSERT INTO admin_email_codes (user_id, purpose, email, code_hash, expires_at, created_at) "
        "VALUES (:u, :p, :e, :h, :x, :now)"),
        {"u": user.id, "p": purpose, "e": email, "h": _hash(user.id, purpose, code),
         "x": now + timedelta(minutes=CODE_MINUTES), "now": now})
    await db.commit()
    subject, html, plain = code_email(user.full_name, code, f"admin_{purpose}", CODE_MINUTES)
    result = await send_email(email, subject, html, text=plain)
    if not result.get("ok"):
        raise HTTPException(status_code=502, detail="The email couldn't be sent just now. Try again in a minute.")


async def check_code(db: AsyncSession, user, purpose: str, code: str, email: str) -> bool:
    """Whether `code` is the admin's current code for `purpose`, sent to `email` (their address now).
    A match uses it up; a miss counts as a try, and the fifth spends it. Commits."""
    now = datetime.now(UTC)
    row = (await db.execute(text(
        "SELECT id, email, code_hash, attempts FROM admin_email_codes WHERE user_id = :u AND purpose = :p "
        "AND used_at IS NULL AND expires_at > :now ORDER BY created_at DESC LIMIT 1 FOR UPDATE"),
        {"u": user.id, "p": purpose, "now": now})).first()
    if row is None or row.attempts >= MAX_ATTEMPTS:
        return False
    digits = "".join(c for c in code if c in "0123456789")
    if row.email != email or not hmac.compare_digest(row.code_hash, _hash(user.id, purpose, digits)):
        attempts = row.attempts + 1
        spent = now if attempts >= MAX_ATTEMPTS else None  # the fifth miss spends it: ask for a new one
        await db.execute(text("UPDATE admin_email_codes SET attempts = :a, used_at = :spent WHERE id = :id"),
                         {"a": attempts, "spent": spent, "id": row.id})
        await db.commit()
        return False
    await db.execute(text("UPDATE admin_email_codes SET used_at = :now WHERE id = :id"), {"now": now, "id": row.id})
    await db.commit()
    return True
