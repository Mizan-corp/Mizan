"""The admin panel's session for the tests (E1-12): its cookie, the CSRF token its writes carry, and
two-step sign-in (an authenticator app's key and its codes)."""
import uuid

from sqlalchemy import text

from app.db.base import AsyncSessionLocal
from app.platform.auth import admin_session, admin_two_step, totp
from app.platform.auth.models.staff import PlatformStaff
from app.platform.auth.security import hash_password


async def staff_member(password: str = "x", username: str | None = None) -> PlatformStaff:
    """Someone on the platform team: an account of their own, in no workspace (ADR-022)."""
    async with AsyncSessionLocal() as db:
        staff = PlatformStaff(id=uuid.uuid4(), username=username or f"staff-{uuid.uuid4().hex[:8]}", full_name="Platform test",
                              password_hash=hash_password(password))
        db.add(staff)
        await db.commit()
        return staff


def admin_session_headers(user) -> dict:
    token = admin_session.issue(user)
    return {"Cookie": f"{admin_session.COOKIE}={token}",
            "X-CSRF-Token": admin_session.csrf_token(admin_session.payload_of(token))}


async def two_step_key(user) -> str:
    """The user's authenticator key: two-step sign-in on, as the panel turns it on (made the first time)."""
    async with AsyncSessionLocal() as db:
        row = await admin_two_step.state(db, user.id)
        if row is not None and row.enabled_at is not None:
            return admin_two_step.unseal(row.secret)
        secret = totp.new_secret()
        await db.execute(text(
            "INSERT INTO admin_two_step (user_id, secret, secret_issued_at, enabled_at) VALUES (:u, :s, now(), now()) "
            "ON CONFLICT (user_id) DO UPDATE SET secret = EXCLUDED.secret, secret_issued_at = now(), enabled_at = now()"),
            {"u": user.id, "s": admin_two_step.seal(secret)})
        await db.commit()
        return secret


async def fresh_code(user) -> str:
    """The app's current code. No code works twice, and the tests sign in more often than every 30 s,
    so the last used step is forgotten first."""
    secret = await two_step_key(user)
    async with AsyncSessionLocal() as db:
        await db.execute(text("UPDATE admin_two_step SET last_step = 0 WHERE user_id = :u"), {"u": user.id})
        await db.commit()
    return totp.code_at(secret, totp.current_step())


def set_cookie(res, name: str) -> str | None:
    """The Set-Cookie line for `name` (at most one)."""
    lines = [v for k, v in res.headers.multi_items() if k == "set-cookie" and v.startswith(f"{name}=")]
    assert len(lines) <= 1, res.headers
    return lines[0] if lines else None
