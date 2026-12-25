"""The admin panel's session for the tests (E1-12): its cookie, the CSRF token its writes carry, the
second step (an authenticator app's key and its codes), the staff address and the emailed codes."""
import re

from sqlalchemy import text

from app.db.base import AsyncSessionLocal
from app.platform.auth import admin_email, admin_session, admin_two_step, totp


def admin_session_headers(user) -> dict:
    token = admin_session.issue(user)
    return {"Cookie": f"{admin_session.COOKIE}={token}",
            "X-CSRF-Token": admin_session.csrf_token(admin_session.payload_of(token))}


async def two_step_key(user) -> str:
    """The user's authenticator key, set up as the panel would (made the first time)."""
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


async def staff_address(user, email: str | None = None) -> str:
    """Give the admin a staff address, as the operator's SQL or a teammate would."""
    email = email or f"{user.username}@staff.example"
    async with AsyncSessionLocal() as db:
        await admin_email.set_address(db, user.id, email)
        await db.commit()
    return email


async def forget_sent_codes(user, minutes: int = 2) -> None:
    """Move the admin's emailed codes `minutes` into the past, so the next one may be asked for."""
    async with AsyncSessionLocal() as db:
        await db.execute(text("UPDATE admin_email_codes SET created_at = created_at - make_interval(mins => :m) "
                              "WHERE user_id = :u"), {"u": user.id, "m": minutes})
        await db.commit()


def mail_sink(monkeypatch) -> list[dict]:
    """Mail is on, and every message lands in the returned list instead of leaving (as the owner
    mail tests do)."""
    from app.platform.notifications import service as mail

    sent: list[dict] = []

    async def fake_send(to_email, subject, html_content, attachments=None, text=None, reply_to=None):
        sent.append({"to": to_email, "subject": subject, "html": html_content, "text": text})
        return {"ok": True, "provider": "test"}

    monkeypatch.setattr(mail, "send_email", fake_send)
    monkeypatch.setattr(mail, "email_enabled", lambda: True)
    return sent


def code_in(message: dict) -> str:
    return re.search(r"\b(\d{6})\b", message["text"]).group(1)


def set_cookie(res, name: str) -> str | None:
    """The Set-Cookie line for `name` (at most one)."""
    lines = [v for k, v in res.headers.multi_items() if k == "set-cookie" and v.startswith(f"{name}=")]
    assert len(lines) <= 1, res.headers
    return lines[0] if lines else None
