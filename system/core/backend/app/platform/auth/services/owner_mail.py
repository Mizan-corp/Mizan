"""Owners' email (#71, #72): one-time codes, the verified address, and the emails Mizan sends.

- A **code** is 6 digits, emailed, valid 15 minutes, used once, 5 tries; only its keyed hash is
  stored. Asking again replaces the previous one; at most 3 per hour (and one a minute) per owner
  and purpose. Purposes: `verify_email` (prove the address on the account) and `reset_password`
  (forgot password; only to a verified address).
- **Sent emails** that must go out once (receipts, reminders) are logged by (kind, ref); a failed
  one is forgotten so the next run retries it.
- **Changing the address** (security, 2026-12-25) needs the current password (the owner API checks
  it). The new address is pending until a code proves it; until then the verified one stays in
  force for everything (reset codes, receipts). The verified address it would replace gets a notice
  whose link undoes the change once within UNDO_HOURS: the old address is back, every session ends,
  and the owner chooses a new password through "forgot password".
- **Platform staff**: an owner account linked to a staff login (the admin panel's IS_STAFF) never
  gets a reset code: its password is a staff password, not one to reset from a mailbox.
Platform tables: callers use them with no workspace bound.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint, delete, func, select, text, update
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

logger = logging.getLogger("mizan.owner_mail")

PURPOSES = ("verify_email", "reset_password")
CODE_MINUTES = 15
MAX_ATTEMPTS = 5
PER_HOUR = 3
UNDO_HOURS = 48     # the old address's undo link
PENDING_HOURS = 24  # a new address not verified by then lapses (inside the undo window)
UNDO_PURPOSE = "owner-email-undo"  # its own key: keys.SIGNED_LINK + this (app/framework/signed.py)


class OwnerCode(Base):
    __tablename__ = "owner_codes"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4,
                                          server_default=text("gen_random_uuid()"))
    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("owner_accounts.id", ondelete="CASCADE"), nullable=False)
    purpose: Mapped[str] = mapped_column(String(24), nullable=False)
    email: Mapped[str] = mapped_column(String(254), nullable=False)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class OwnerEmailLog(Base):
    __tablename__ = "owner_email_log"
    # send_once relies on it (ON CONFLICT): declared here too, since tests and fresh databases
    # create tables from the models before the migrations run.
    __table_args__ = (UniqueConstraint("kind", "ref", name="owner_email_log_kind_ref_key"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4,
                                          server_default=text("gen_random_uuid()"))
    owner_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("owner_accounts.id", ondelete="CASCADE"), nullable=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    ref: Mapped[str] = mapped_column(String(160), nullable=False)
    email: Mapped[str] = mapped_column(String(254), nullable=False)
    ok: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class OwnerEmailChange(Base):
    """One request to change an owner's address: pending until the new address is verified (then
    swapped in), cancelled (withdrawn, replaced by a newer request, undone) or undone from the old
    address's link, once."""
    __tablename__ = "owner_email_changes"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4,
                                          server_default=text("gen_random_uuid()"))
    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("owner_accounts.id", ondelete="CASCADE"),
                                                nullable=False, index=True)
    # The verified address it replaces, which gets the notice and the undo link (None: none was verified).
    old_email: Mapped[str | None] = mapped_column(String(254), nullable=True)
    new_email: Mapped[str] = mapped_column(String(254), nullable=False)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    undone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


def _hash(owner_id, purpose: str, code: str, key: bytes | None = None) -> str:
    from app.core import keys

    return hmac.new(key or keys.derive(keys.OWNER_CODE), f"{owner_id}:{purpose}:{code}".encode(), hashlib.sha256).hexdigest()


def _matches(row: OwnerCode, owner_id, purpose: str, code: str) -> bool:
    """The code's hash with the owners' code key, or (codes sent before it, until keys.LEGACY_UNTIL)
    with SECRET_KEY itself."""
    from app.core import keys

    legacy = keys.legacy()
    return hmac.compare_digest(row.code_hash, _hash(owner_id, purpose, code)) or (
        legacy is not None and hmac.compare_digest(row.code_hash, _hash(owner_id, purpose, code, legacy)))


def mask(email: str) -> str:
    """a***@gmail.com: enough for the owner to recognise it."""
    user, _, domain = email.partition("@")
    return f"{user[:1]}{'*' * max(2, len(user) - 1)}@{domain}"


def require_email_service() -> None:
    from app.platform.notifications.service import email_enabled

    if not email_enabled():
        raise HTTPException(503, "إرسال البريد غير متاح على هذا الخادم الآن؛ تواصل مع الدعم.")


async def check_code_rate(db: AsyncSession, owner, purpose: str) -> None:
    """429 if a code for `purpose` went out in the last minute, or three in the last hour."""
    now = datetime.now(UTC)
    recent = (await db.execute(select(OwnerCode.created_at).where(
        OwnerCode.owner_id == owner.id, OwnerCode.purpose == purpose,
        OwnerCode.created_at > now - timedelta(hours=1)).order_by(OwnerCode.created_at.desc()))).scalars().all()
    if recent and recent[0] > now - timedelta(seconds=60):
        raise HTTPException(429, "أُرسل رمز قبل لحظات؛ انتظر دقيقة قبل طلب رمز جديد.")
    if len(recent) >= PER_HOUR:
        raise HTTPException(429, "طلبت رموزًا كثيرة خلال ساعة؛ حاول لاحقًا.")


async def send_code(db: AsyncSession, owner, purpose: str, email: str) -> None:
    """Email a new code (the previous one stops working). Commits."""
    from app.platform.notifications.emails import code_email
    from app.platform.notifications.service import send_email

    assert purpose in PURPOSES
    require_email_service()
    now = datetime.now(UTC)
    await check_code_rate(db, owner, purpose)
    await db.execute(update(OwnerCode).where(OwnerCode.owner_id == owner.id, OwnerCode.purpose == purpose,
                                             OwnerCode.used_at.is_(None)).values(used_at=now))
    code = f"{secrets.randbelow(1_000_000):06d}"
    db.add(OwnerCode(owner_id=owner.id, purpose=purpose, email=email, code_hash=_hash(owner.id, purpose, code),
                     expires_at=now + timedelta(minutes=CODE_MINUTES)))
    await db.commit()
    subject, html, plain = code_email(owner.full_name, code, purpose, CODE_MINUTES)
    result = await send_email(email, subject, html, text=plain)
    if not result.get("ok"):
        raise HTTPException(502, "تعذر إرسال البريد الآن؛ حاول بعد قليل.")


async def check_code(db: AsyncSession, owner, purpose: str, code: str) -> OwnerCode:
    """The owner's current code for `purpose` if `code` matches it (then it's used). Commits."""
    now = datetime.now(UTC)
    row = await db.scalar(select(OwnerCode).where(
        OwnerCode.owner_id == owner.id, OwnerCode.purpose == purpose, OwnerCode.used_at.is_(None),
        OwnerCode.expires_at > now).order_by(OwnerCode.created_at.desc()).limit(1))
    wrong = HTTPException(400, "الرمز غير صحيح أو انتهت صلاحيته؛ اطلب رمزًا جديدًا إن لزم.")
    if row is None or row.attempts >= MAX_ATTEMPTS:
        raise wrong
    if not _matches(row, owner.id, purpose, "".join(c for c in code if c.isdigit())):
        row.attempts += 1
        if row.attempts >= MAX_ATTEMPTS:
            row.used_at = now  # spent: ask for a new one
        await db.commit()
        raise wrong
    row.used_at = now
    await db.commit()
    return row


async def set_owner_password(db: AsyncSession, owner, password_hash: str) -> int:
    """The owner's new password, also for every workspace login linked to them; every session
    ends (#77). Returns how many workspace logins changed. The caller commits."""
    from app.platform.auth.models.user import User
    from app.platform.auth.services.owners import bypass_rls
    from app.platform.auth.sessions import sessions_end_now

    ended = sessions_end_now()
    owner.password_hash = password_hash
    owner.tokens_valid_after = ended
    await bypass_rls(db)
    changed = await db.execute(update(User).where(User.owner_account_id == owner.id)
                               .values(password_hash=password_hash, tokens_valid_after=ended))
    return changed.rowcount or 0


async def end_sessions(db: AsyncSession, owner) -> None:
    """Every session of the owner and of their workspace logins ends now (#77), the password
    unchanged. The caller commits."""
    from app.platform.auth.models.user import User
    from app.platform.auth.services.owners import bypass_rls
    from app.platform.auth.sessions import sessions_end_now

    ended = sessions_end_now()
    owner.tokens_valid_after = ended
    await bypass_rls(db)
    await db.execute(update(User).where(User.owner_account_id == owner.id).values(tokens_valid_after=ended))


async def is_staff_linked(db: AsyncSession, owner) -> bool:
    """Whether a platform staff login (the admin panel's IS_STAFF: is_superadmin or the superadmin
    role) is linked to this owner account, so the owner's password is also a staff password."""
    from sqlalchemy import or_

    from app.platform.auth.models.user import User
    from app.platform.auth.services.owners import bypass_rls

    await bypass_rls(db)
    return await db.scalar(select(User.id).where(
        User.owner_account_id == owner.id, or_(User.is_superadmin.is_(True), User.role == "superadmin")).limit(1)) is not None


async def send_reset_off_notice(db: AsyncSession, owner) -> None:
    """Instead of a reset code, tell a staff-linked owner's verified address that the password
    isn't reset from here; at most once an hour. Commits."""
    from app.platform.notifications.emails import reset_off_email

    subject, html, plain = reset_off_email(owner.full_name, owner.login)
    await send_once(db, owner, "reset_off", f"{owner.id}:{datetime.now(UTC):%Y-%m-%dT%H}", subject, html, plain)


def _open_changes(owner_id):
    return (OwnerEmailChange.owner_id == owner_id, OwnerEmailChange.verified_at.is_(None),
            OwnerEmailChange.cancelled_at.is_(None), OwnerEmailChange.undone_at.is_(None))


async def pending_change(db: AsyncSession, owner) -> OwnerEmailChange | None:
    """The new address waiting for its code (asked for within PENDING_HOURS), if any."""
    return await db.scalar(select(OwnerEmailChange).where(
        *_open_changes(owner.id), OwnerEmailChange.requested_at > datetime.now(UTC) - timedelta(hours=PENDING_HOURS),
    ).order_by(OwnerEmailChange.requested_at.desc()).limit(1))


async def cancel_pending(db: AsyncSession, owner) -> None:
    """Drop the pending address and the codes sent to prove it. The caller commits."""
    now = datetime.now(UTC)
    await db.execute(update(OwnerEmailChange).where(*_open_changes(owner.id)).values(cancelled_at=now))
    await db.execute(update(OwnerCode).where(OwnerCode.owner_id == owner.id, OwnerCode.purpose == "verify_email",
                                             OwnerCode.used_at.is_(None)).values(used_at=now))


def undo_url(change: OwnerEmailChange) -> str:
    """The owner panel's undo page; the token rides in the fragment, so it reaches no server log."""
    from app.core.config import settings
    from app.framework import signed

    token = signed.sign(UNDO_PURPOSE, {"c": str(change.id), "o": str(change.owner_id)}, UNDO_HOURS * 3600)
    return f"{settings.OWNER_APP_URL.rstrip('/')}/email-undo#t={token}"


async def request_email_change(db: AsyncSession, owner, new_email: str) -> OwnerEmailChange:
    """Make `new_email` the owner's pending address (replacing an earlier pending one): a code to
    prove it, and a notice with the undo link to the verified address in force. The caller has
    checked the current password. Commits."""
    from app.platform.notifications.emails import email_change_email
    from app.platform.notifications.service import send_email

    require_email_service()
    await check_code_rate(db, owner, "verify_email")  # also bounds the notices: one code per request
    await cancel_pending(db, owner)
    old = owner.email if owner.email and owner.email_verified_at else None
    change = OwnerEmailChange(owner_id=owner.id, old_email=old, new_email=new_email, requested_at=datetime.now(UTC))
    db.add(change)
    await db.flush()
    # The notice first: no change is ever kept without it (if it fails, nothing is committed).
    if old:
        subject, html, plain = email_change_email(owner.full_name, owner.login, new_email, undo_url(change), UNDO_HOURS)
        if not (await send_email(old, subject, html, text=plain)).get("ok"):
            raise HTTPException(502, "تعذر إرسال البريد الآن؛ لم يتغير شيء. حاول بعد قليل.")
    await send_code(db, owner, "verify_email", new_email)  # commits the change with the code
    return change


async def apply_change(db: AsyncSession, owner, change: OwnerEmailChange) -> None:
    """The pending address, proved by its code, becomes the owner's verified address. The caller commits."""
    now = datetime.now(UTC)
    owner.email, owner.email_verified_at = change.new_email, now
    change.verified_at = now


async def undo_change(db: AsyncSession, token: str):
    """Undo a change from the old address's link, once: that address is back (verified), any
    pending one is dropped and every session ends. Whoever made the change knew the password, so
    it stops working too, and the owner chooses a new one through "forgot password" (sent to the
    restored address); but a staff-linked account keeps its password, which isn't reset by mailbox.
    Returns (owner, whether a new password is needed). Commits."""
    from app.framework import signed
    from app.platform.auth.models.owner import OwnerAccount
    from app.platform.auth.security import hash_password

    invalid = HTTPException(400, "رابط التراجع غير صالح.")
    try:
        data = signed.verify(UNDO_PURPOSE, token)
        change_id, owner_id = uuid.UUID(str(data.get("c"))), uuid.UUID(str(data.get("o")))
    except signed.ExpiredToken:
        raise HTTPException(410, f"انتهت صلاحية رابط التراجع ({UNDO_HOURS} ساعة). إن لم تكن أنت من غيّر البريد فتواصل مع الدعم.") from None
    except (signed.InvalidToken, ValueError):
        raise invalid from None
    change = await db.scalar(select(OwnerEmailChange).where(OwnerEmailChange.id == change_id).with_for_update())
    if change is None or change.owner_id != owner_id or not change.old_email:
        raise invalid
    if change.undone_at is not None:
        raise HTTPException(409, "استُخدم رابط التراجع هذا من قبل.")
    owner = await db.get(OwnerAccount, owner_id)
    now = datetime.now(UTC)
    change.undone_at = now
    await cancel_pending(db, owner)
    owner.email, owner.email_verified_at = change.old_email, now
    staff = await is_staff_linked(db, owner)
    if staff:
        await end_sessions(db, owner)
    else:
        await set_owner_password(db, owner, hash_password(secrets.token_urlsafe(32)))
    await db.commit()
    return owner, not staff


async def find_for_reset(db: AsyncSession, login_or_email: str):
    """The active owner signing in as `login_or_email`, or whose verified email it is."""
    from app.platform.auth.models.owner import OwnerAccount
    from app.platform.auth.services.owners import normalize_login

    value = login_or_email.strip()
    if "@" in value:
        owner = await db.scalar(select(OwnerAccount).where(func.lower(OwnerAccount.email) == value.lower(),
                                                           OwnerAccount.email_verified_at.is_not(None)).limit(1))
        if owner is None:
            owner = await db.scalar(select(OwnerAccount).where(OwnerAccount.login == normalize_login(value)))
    else:
        owner = await db.scalar(select(OwnerAccount).where(OwnerAccount.login == normalize_login(value)))
    return owner if owner is not None and owner.is_active else None


async def send_once(db: AsyncSession, owner, kind: str, ref: str, subject: str, html: str, plain: str,
                    attachments: list[dict] | None = None) -> bool:
    """Send an email at most once per (kind, ref), to the owner's verified address. Commits."""
    from sqlalchemy.dialects.postgresql import insert

    from app.platform.notifications.service import email_enabled, send_email

    if not (owner and owner.email and owner.email_verified_at and email_enabled()):
        return False
    claimed = await db.execute(insert(OwnerEmailLog).values(owner_id=owner.id, kind=kind, ref=ref, email=owner.email)
                               .on_conflict_do_nothing(index_elements=["kind", "ref"]).returning(OwnerEmailLog.id))
    log_id = claimed.scalar()
    await db.commit()
    if log_id is None:
        return False  # already sent
    result = await send_email(owner.email, subject, html, attachments=attachments, text=plain)
    if not result.get("ok"):  # forget it, so the next run tries again
        await db.execute(delete(OwnerEmailLog).where(OwnerEmailLog.id == log_id))
        await db.commit()
        logger.warning("%s %s to %s failed: %s", kind, ref, mask(owner.email), result.get("error"))
        return False
    return True
