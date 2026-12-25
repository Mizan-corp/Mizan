"""Changing an owner's email address (security, 2026-12-25).

The address is how a forgotten password is reset, and the reset reaches every workspace login of
the owner. A session alone could change it, then verify the new address and reset the password.
Now:
- changing it needs the current password;
- the new address is pending until it is verified: the old one stays in force (reset codes,
  receipts) until then, and verifying the new one swaps it in;
- the old address gets a notice with an undo link (48 hours, once): undo restores it, ends every
  session and asks for a new password through "forgot password";
- an owner account linked to platform staff gets no reset code (staff passwords are not reset by
  mailbox), with the same answer as for an unknown login.
"""
import os
import re
import time
import types
import uuid

import pytest
from sqlalchemy import text

from app.db.base import AsyncSessionLocal
from app.platform.auth.security import hash_password
from tests.test_owner_api import client, login, make_owner
from tests.test_owner_email import code_in, forget_codes, fresh_engine, inbox, public_client  # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

PASSWORD = "secret123"


def address(tag: str) -> str:
    return f"{tag}-{uuid.uuid4().hex[:8]}@example.com"


async def verified_owner(email: str | None = None):
    """An owner (and their workspace login) whose address `email` is verified."""
    owner, _, user = await make_owner(PASSWORD)
    email = email or address("old")
    async with AsyncSessionLocal() as db:
        await db.execute(text("UPDATE owner_accounts SET email = :e, email_verified_at = now() WHERE id = :o"),
                         {"e": email, "o": owner.id})
        await db.commit()
    return owner, user, email


async def stored(owner_id) -> dict:
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        row = (await db.execute(text("""SELECT email, email_verified_at, password_hash, tokens_valid_after
                                        FROM owner_accounts WHERE id = :o"""), {"o": owner_id})).mappings().one()
        return dict(row)


async def user_row(user_id) -> dict:
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        row = (await db.execute(text("SELECT password_hash, tokens_valid_after FROM users WHERE id = :u"),
                                {"u": user_id})).mappings().one()
        return dict(row)


def to(inbox: list[dict], email: str) -> list[dict]:
    return [m for m in inbox if m["to"] == email]


def undo_token(message: dict) -> str:
    return re.search(r"/email-undo#t=([A-Za-z0-9_\-.]+)", message["text"]).group(1)


async def request_change(c, h, new: str) -> dict:
    r = await c.patch("/account/me", headers=h, json={"email": new, "current_password": PASSWORD})
    assert r.status_code == 200, r.text
    return r.json()


async def test_changing_the_email_needs_the_current_password(inbox):
    owner, _, old = await verified_owner()
    new = address("attacker")
    async with client() as c:
        h = await login(c, owner)
        for body in ({"email": new}, {"email": new, "current_password": "wrong-password"}):
            r = await c.patch("/account/me", headers=h, json=body)
            assert r.status_code == 400, r.text
        me = (await c.get("/account/me", headers=h)).json()
        assert me["email"] == old and me["email_verified"] is True and me.get("pending_email") is None
        assert inbox == []
        # The rest of the profile still saves with the session alone.
        r = await c.patch("/account/me", headers=h, json={"full_name": "اسم جديد", "email": old})
        assert r.status_code == 200 and r.json()["full_name"] == "اسم جديد"
    assert (await stored(owner.id))["email"] == old


async def test_wrong_current_passwords_are_limited():
    owner, _, _ = await verified_owner()
    async with client() as c:
        h = await login(c, owner)
        codes = [(await c.patch("/account/me", headers=h, json={"email": address("x"), "current_password": f"wrong-{i}"})).status_code
                 for i in range(6)]
        assert codes[:5] == [400] * 5 and codes[5] == 429
        r = await c.patch("/account/me", headers=h, json={"email": address("x"), "current_password": PASSWORD})
        assert r.status_code == 429


async def test_a_new_address_is_pending_until_verified(inbox):
    owner, _, old = await verified_owner()
    new = address("new")
    async with client() as c:
        h = await login(c, owner)
        me = await request_change(c, h, new.upper())
        assert me["email"] == old and me["email_verified"] is True and me["pending_email"] == new

        # Nothing that reads the owner's address changed: the old one stays verified.
        row = await stored(owner.id)
        assert row["email"] == old and row["email_verified_at"] is not None
        # The new address gets a code to prove it; the old one a notice.
        assert [m["subject"] for m in to(inbox, new)] and "تأكيد" in to(inbox, new)[-1]["subject"]
        assert len(to(inbox, old)) == 1 and new in to(inbox, old)[0]["text"]

        # A forgotten password is still reset through the old address, never the pending one.
        async with public_client() as pub:
            await pub.post("/account/password/forgot", json={"login": owner.login})
            await pub.post("/account/password/forgot", json={"login": new})
        resets = [m for m in inbox if "استعادة" in m["subject"]]
        assert [m["to"] for m in resets] == [old]

        # Verifying the pending address swaps it in.
        r = await c.post("/account/email/verify", headers=h, json={"code": code_in(to(inbox, new)[-1])})
        assert r.status_code == 200, r.text
        assert r.json()["email"] == new and r.json()["email_verified"] is True and r.json()["pending_email"] is None
    row = await stored(owner.id)
    assert row["email"] == new and row["email_verified_at"] is not None


async def test_an_owner_without_a_verified_address_sets_one_with_the_password(inbox):
    owner, _, _ = await make_owner(PASSWORD)
    new = address("first")
    async with client() as c:
        h = await login(c, owner)
        assert (await c.patch("/account/me", headers=h, json={"email": new})).status_code == 400
        me = await request_change(c, h, new)
        assert me["email"] is None and me["pending_email"] == new and me["email_verified"] is False
        assert [m["to"] for m in inbox] == [new]  # no verified address to notify
        r = await c.post("/account/email/verify", headers=h, json={"code": code_in(inbox[-1])})
        assert r.status_code == 200 and r.json()["email"] == new and r.json()["email_verified"] is True


async def test_resending_and_cancelling_the_pending_address(inbox):
    owner, _, old = await verified_owner()
    new = address("new")
    async with client() as c:
        h = await login(c, owner)
        await request_change(c, h, new)
        first = code_in(to(inbox, new)[-1])
        await forget_codes(owner.id)
        r = await c.post("/account/email/send-code", headers=h)
        assert r.status_code == 200 and r.json()["to"].endswith("@example.com")
        assert len(to(inbox, new)) == 2

        r = await c.delete("/account/email/pending", headers=h)
        assert r.status_code == 200 and r.json()["pending_email"] is None and r.json()["email"] == old
        for code in {first, code_in(to(inbox, new)[-1])}:
            assert (await c.post("/account/email/verify", headers=h, json={"code": code})).status_code in (400, 409)
        assert (await c.post("/account/email/send-code", headers=h)).json().get("already") is True
    assert (await stored(owner.id))["email"] == old


async def test_the_old_address_undoes_the_change_once(inbox):
    owner, user, old = await verified_owner()
    new = address("attacker")
    async with client() as c:
        h = await login(c, owner)
        await request_change(c, h, new)
        await c.post("/account/email/verify", headers=h, json={"code": code_in(to(inbox, new)[-1])})
        assert (await stored(owner.id))["email"] == new
        token = undo_token(to(inbox, old)[0])

        # The link needs no session: the person reading the old mailbox may be signed out.
        r = await c.post("/account/email/undo", json={"token": token})
        assert r.status_code == 200, r.text
        assert r.json()["new_password_needed"] is True

        row = await stored(owner.id)
        assert row["email"] == old and row["email_verified_at"] is not None
        assert row["tokens_valid_after"] is not None and (await user_row(user.id))["tokens_valid_after"] is not None
        assert (await c.get("/account/me", headers=h)).status_code == 401  # every session ended
        assert (await c.post("/account/email/undo", json={"token": token})).status_code == 409  # once

    async with public_client() as pub:
        # Whoever changed it knew the password: it no longer signs in, here or in the workspaces.
        assert (await pub.post("/account/login", json={"login": owner.login, "password": PASSWORD})).status_code == 401
        await pub.post("/account/password/forgot", json={"login": owner.login})
        reset = [m for m in inbox if "استعادة" in m["subject"]][-1]
        assert reset["to"] == old
        r = await pub.post("/account/password/reset", json={"login": owner.login, "code": code_in(reset), "new_password": "a-new-pass-1"})
        assert r.status_code == 200


async def test_undo_while_the_new_address_is_still_pending(inbox):
    owner, _, old = await verified_owner()
    new = address("attacker")
    async with client() as c:
        h = await login(c, owner)
        await request_change(c, h, new)
        r = await c.post("/account/email/undo", json={"token": undo_token(to(inbox, old)[0])})
        assert r.status_code == 200
        assert (await stored(owner.id))["email"] == old
        assert (await c.get("/account/me", headers=h)).status_code == 401
    # The pending address is gone.
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        open_changes = await db.scalar(text("""SELECT count(*) FROM owner_email_changes WHERE owner_id = :o
                                               AND verified_at IS NULL AND cancelled_at IS NULL AND undone_at IS NULL"""),
                                       {"o": owner.id})
        assert open_changes == 0


async def test_the_undo_link_expires_and_cant_be_forged(inbox, monkeypatch):
    from app.framework import signed

    owner, _, old = await verified_owner()
    async with client() as c:
        h = await login(c, owner)
        await request_change(c, h, address("new"))
        token = undo_token(to(inbox, old)[0])
        payload, mac = token.split(".")
        assert (await c.post("/account/email/undo", json={"token": f"{payload}.{mac[::-1]}"})).status_code == 400
        # A link signed for another purpose (a clinic media link) is refused.
        other = signed.sign("clinic-media", {"c": "x"}, 3600)
        assert (await c.post("/account/email/undo", json={"token": other})).status_code == 400

        later = lambda seconds: types.SimpleNamespace(time=lambda: time.time() + seconds)  # noqa: E731
        monkeypatch.setattr(signed, "time", later(48 * 3600 + 60))
        assert (await c.post("/account/email/undo", json={"token": token})).status_code == 410
        monkeypatch.setattr(signed, "time", later(47 * 3600))
        assert (await c.post("/account/email/undo", json={"token": token})).status_code == 200
    assert (await stored(owner.id))["email"] == old


async def _staff_linked_owner(flag: str):
    """An owner whose account is linked to a platform admin, whose password is the same."""
    owner, user, email = await verified_owner()
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        staff_id = uuid.uuid4()
        tenant_id = await db.scalar(text("SELECT tenant_id FROM users WHERE id = :u"), {"u": user.id})
        await db.execute(text("""INSERT INTO users (id, tenant_id, username, full_name, role, is_superadmin, is_active,
                                                     password_hash, owner_account_id)
                                 VALUES (:id, :t, :n, 'Staff', :role, :sa, true, :p, :o)"""),
                         {"id": staff_id, "t": tenant_id, "n": f"staff-{staff_id.hex[:8]}", "o": owner.id,
                          "role": "superadmin" if flag == "role" else "admin", "sa": flag == "is_superadmin",
                          "p": hash_password(PASSWORD)})
        await db.commit()
    return owner, staff_id, email


@pytest.mark.parametrize("flag", ["is_superadmin", "role"])
async def test_forgot_password_never_resets_a_staff_linked_account(inbox, flag):
    from app.platform.auth.services import owner_mail

    owner, staff_id, email = await _staff_linked_owner(flag)
    before = await user_row(staff_id)
    async with public_client() as pub:
        unknown = await pub.post("/account/password/forgot", json={"login": f"nobody-{uuid.uuid4().hex[:6]}"})
        for login_as in (owner.login, email):
            r = await pub.post("/account/password/forgot", json={"login": login_as})
            assert (r.status_code, r.json()) == (unknown.status_code, unknown.json())
        # No code: a note to the verified address that reset is off for this account.
        assert not [m for m in inbox if re.search(r"\b\d{6}\b", m["text"] or "")]
        assert [m["to"] for m in inbox] == [email] and "غير متاحة" in inbox[0]["subject"]

        # A code issued before this change (or by the admin panel) doesn't reset it either.
        async with AsyncSessionLocal() as db:
            await db.execute(text("""INSERT INTO owner_codes (owner_id, purpose, email, code_hash, expires_at)
                                     VALUES (:o, 'reset_password', :e, :h, now() + interval '10 minutes')"""),
                             {"o": owner.id, "e": email, "h": owner_mail._hash(owner.id, "reset_password", "123456")})
            await db.commit()
        r = await pub.post("/account/password/reset", json={"login": owner.login, "code": "123456", "new_password": "taken-over-1"})
        assert r.status_code == 403
    assert (await user_row(staff_id))["password_hash"] == before["password_hash"]
    assert (await stored(owner.id))["password_hash"] == owner.password_hash


async def test_undo_on_a_staff_linked_account_ends_sessions_but_keeps_the_password(inbox):
    owner, staff_id, old = await _staff_linked_owner("is_superadmin")
    before = await user_row(staff_id)
    async with client() as c:
        h = await login(c, owner)
        await request_change(c, h, address("new"))
        r = await c.post("/account/email/undo", json={"token": undo_token(to(inbox, old)[0])})
        assert r.status_code == 200 and r.json()["new_password_needed"] is False
        assert (await c.get("/account/me", headers=h)).status_code == 401
    after = await user_row(staff_id)
    assert after["password_hash"] == before["password_hash"] and after["tokens_valid_after"] is not None
    assert (await stored(owner.id))["password_hash"] == owner.password_hash
