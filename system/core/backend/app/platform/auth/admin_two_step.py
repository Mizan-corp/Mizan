"""The admin panel's two-step sign-in (E1-12): after the password, a code from an authenticator app.

It is off until an admin turns it on for himself on the panel's Account page (the owner's decision,
2026-12-27); on means `enabled_at` is set. Turning it on takes the password, then the app's first code.
From then on every sign-in asks for an app code or one of ten one-time recovery codes, until the admin turns
it off with the password and a code (admin_api/routers/session.py).

- The app's key is stored encrypted (Fernet, under keys.ADMIN_TWO_STEP), so a copy of the
  database alone does not give it away. A new SECRET_KEY makes every stored key and recovery
  code unusable: turn them all off (docs/SECURITY_STANDARDS.md §1a).
- No code works twice (last_step). Recovery codes are stored as HMACs and each works once.
- Attempts are limited per admin and per address (session.py).
- Phone and recovery codes lost: a teammate turns it off from the Team page. With no teammate, the SQL
  in §1a.
- `email`, `email_verified_at` and the table `admin_email_codes` are from the emailed codes that stood in
  for an app before that decision. Nothing reads them.
"""
import base64
import hashlib
import hmac
import json
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import keys
from app.platform.auth import totp
from app.platform.auth.security import create_access_token, decode_token

CHALLENGE_COOKIE = "__Host-mizan_admin_step"  # between the password and the code
CHALLENGE_SCOPE = "admin-2fa"  # signed with its own key (keys.ADMIN_STEP); no API takes it as a session
CHALLENGE_MINUTES = 10
RECOVERY_CODES = 10
SETUP_MINUTES = 15  # an issued key must be turned on within this, or the set-up starts again
_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"


def _fernet() -> Fernet:
    return Fernet(base64.urlsafe_b64encode(keys.derive(keys.ADMIN_TWO_STEP)))


def seal(secret: str) -> str:
    return _fernet().encrypt(secret.encode()).decode()


def unseal(sealed: str) -> str | None:
    """None when sealed under another SECRET_KEY: only a reset helps then."""
    try:
        return _fernet().decrypt(sealed.encode()).decode()
    except InvalidToken:
        return None


def _recovery_hash(code: str) -> str:
    plain = "".join(code.lower().replace("-", "").split())
    return hmac.new(keys.derive(keys.ADMIN_RECOVERY), plain.encode(), hashlib.sha256).hexdigest()


def new_recovery_codes() -> list[str]:
    def one() -> str:
        raw = "".join(secrets.choice(_ALPHABET) for _ in range(10))
        return f"{raw[:5]}-{raw[5:]}"
    return [one() for _ in range(RECOVERY_CODES)]


def challenge(user) -> str:
    """Proof that the password was right, for the next CHALLENGE_MINUTES (an httpOnly cookie)."""
    return create_access_token({"sub": str(user.id), "tid": str(user.tenant_id) if user.tenant_id else None,
                                "scope": CHALLENGE_SCOPE}, expires_delta=timedelta(minutes=CHALLENGE_MINUTES),
                               key=keys.ADMIN_STEP)


def challenge_payload(token: str | None) -> dict | None:
    if not token:
        return None
    try:
        payload = decode_token(token, key=keys.ADMIN_STEP)
    except HTTPException:
        return None
    return payload if payload.get("scope") == CHALLENGE_SCOPE and payload.get("jti") else None


async def state(db: AsyncSession, user_id: uuid.UUID, lock: bool = False):
    """The admin's row: secret (encrypted, or None), secret_issued_at, enabled_at (None until the
    app's first code), last_step, recovery_codes. None if the admin has no row."""
    return (await db.execute(text(
        "SELECT secret, secret_issued_at, enabled_at, last_step, recovery_codes FROM admin_two_step WHERE user_id = :u"
        + (" FOR UPDATE" if lock else "")), {"u": user_id})).first()


async def enabled(db: AsyncSession, user_id: uuid.UUID) -> bool:
    row = await state(db, user_id)
    return row is not None and row.enabled_at is not None


async def start(db: AsyncSession, user_id: uuid.UUID) -> tuple[str, list[str]] | None:
    """A new key and its recovery codes, off until a code from the app turns them on (finish). The caller
    has checked the password. None if two-step is on: what is set up is never replaced, only turned off."""
    secret, codes = totp.new_secret(), new_recovery_codes()
    stored = (await db.execute(text(
        "INSERT INTO admin_two_step (user_id, secret, secret_issued_at, recovery_codes) "
        "VALUES (:u, :s, now(), CAST(:rc AS jsonb)) "
        "ON CONFLICT (user_id) DO UPDATE SET secret = EXCLUDED.secret, secret_issued_at = now(), last_step = 0, "
        "recovery_codes = EXCLUDED.recovery_codes WHERE admin_two_step.enabled_at IS NULL RETURNING user_id"),
        {"u": user_id, "s": seal(secret), "rc": json.dumps([_recovery_hash(c) for c in codes])})).first()
    return (secret, codes) if stored else None


def _step(row, code: str) -> int | None:
    secret = unseal(row.secret) if row.secret else None
    if secret is None:
        return None
    step = totp.matching_step(secret, code)
    return step if step is not None and step > row.last_step else None


async def finish(db: AsyncSession, user_id: uuid.UUID, code: str) -> bool:
    """The app's first code, within SETUP_MINUTES of the key, turns two-step sign-in on."""
    row = await state(db, user_id, lock=True)
    fresh = (row is not None and row.secret is not None and row.enabled_at is None and row.secret_issued_at is not None
             and row.secret_issued_at > datetime.now(UTC) - timedelta(minutes=SETUP_MINUTES))
    step = _step(row, code) if fresh else None
    if step is None:
        return False
    await db.execute(text("UPDATE admin_two_step SET enabled_at = now(), last_step = :st WHERE user_id = :u"),
                     {"u": user_id, "st": step})
    return True


async def check(db: AsyncSession, user_id: uuid.UUID, code: str, recovery: bool = True) -> str | None:
    """A sign-in's code: "app" (a code from the app), "recovery" (one recovery code, now used), or None."""
    row = await state(db, user_id, lock=True)
    if row is None or row.enabled_at is None or row.secret is None:
        return None
    step = _step(row, code)
    if step is not None:
        await db.execute(text("UPDATE admin_two_step SET last_step = :st WHERE user_id = :u"), {"u": user_id, "st": step})
        return "app"
    if recovery:
        hashed = _recovery_hash(code)
        if any(hmac.compare_digest(hashed, h) for h in row.recovery_codes):
            left = [h for h in row.recovery_codes if not hmac.compare_digest(hashed, h)]
            await db.execute(text("UPDATE admin_two_step SET recovery_codes = CAST(:rc AS jsonb) WHERE user_id = :u"),
                             {"u": user_id, "rc": json.dumps(left)})
            return "recovery"
    return None


async def renew_recovery_codes(db: AsyncSession, user_id: uuid.UUID) -> list[str]:
    codes = new_recovery_codes()
    await db.execute(text("UPDATE admin_two_step SET recovery_codes = CAST(:rc AS jsonb) WHERE user_id = :u"),
                     {"u": user_id, "rc": json.dumps([_recovery_hash(c) for c in codes])})
    return codes


async def reset(db: AsyncSession, user_id: uuid.UUID) -> bool:
    """Two-step sign-in off: the app's key and the recovery codes are forgotten."""
    return bool((await db.execute(text(
        "UPDATE admin_two_step SET secret = NULL, secret_issued_at = NULL, enabled_at = NULL, last_step = 0, "
        "recovery_codes = '[]'::jsonb WHERE user_id = :u AND secret IS NOT NULL"), {"u": user_id})).rowcount)
