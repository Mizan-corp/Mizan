"""Platform admins' staff address (E1-12, option B), and the admin actions a session alone can't take.

The address is set only by the operator's documented SQL or by a teammate who confirms with their own
app; never by the admin, never through the owner panel, and never to the owner account's mailbox.
Resetting the password of, merging, or moving a workspace of an owner account linked to a platform
admin, and giving someone access, take the acting admin's own code."""
import os
import uuid

import pytest
from sqlalchemy import text

from admin_api.routers import session as session_routes
from app.db.base import AsyncSessionLocal
from app.platform.auth import admin_email, admin_session
from app.platform.auth.models.owner import OwnerAccount
from app.platform.auth.models.user import User
from app.platform.auth.security import hash_password
from app.platform.tenancy.models import Tenant
from main import app
from tests.sessions import code_in, forget_sent_codes, fresh_code, mail_sink, set_cookie, staff_address, two_step_key
from tests.test_admin_session import PANEL, PASSWORD, client, person, sign_in
from tests.test_admin_two_step import emailed, password, row_of, run_documented, wrong_code

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture(autouse=True)
async def fresh_engine():
    from app.db.base import engine

    await engine.dispose()
    app.dependency_overrides[session_routes.login_limiter] = lambda: None
    yield
    app.dependency_overrides.pop(session_routes.login_limiter, None)
    await engine.dispose()


@pytest.fixture
def inbox(monkeypatch) -> list[dict]:
    return mail_sink(monkeypatch)


async def forget_failures(*users) -> None:
    for u in users:
        await session_routes.code_failures.reset(f"admin-two-step:{u.id}")


async def owner_of(user: User | None = None, email: str | None = None) -> OwnerAccount:
    """An owner account with a workspace; `user` (if any) linked to it, as signup or the owner panel do."""
    tag = uuid.uuid4().hex[:8]
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        owner = OwnerAccount(id=uuid.uuid4(), login=f"own-{tag}", full_name="Owner", password_hash=hash_password(PASSWORD),
                             email=email)
        db.add(owner)
        await db.flush()
        db.add(Tenant(id=uuid.uuid4(), name=f"Owned {tag}", slug=f"owned-{tag}", owner_account_id=owner.id))
        if user is not None:
            await db.execute(text("UPDATE users SET owner_account_id = :o WHERE id = :u"), {"o": owner.id, "u": user.id})
            user.owner_account_id = owner.id
        await db.commit()
        return owner


async def audit(actor: User, action: str) -> list[dict]:
    async with AsyncSessionLocal() as db:
        return list((await db.execute(text("SELECT details FROM platform_audit_logs WHERE platform_user_id = :u AND action = :a"),
                                      {"u": actor.id, "a": action})).scalars())


async def test_only_the_address_set_by_the_operator_or_a_teammate_is_used(inbox):
    me, them = await person(staff=True), await person(staff=True)
    # Their owner account's verified address is not an address on file.
    await owner_of(them, email=f"{them.username}@owner.example")
    async with AsyncSessionLocal() as db:
        await db.execute(text("UPDATE owner_accounts SET email_verified_at = now() WHERE id = :o"), {"o": them.owner_account_id})
        await db.commit()
    async with client() as c:
        res = await c.post("/auth/login", json={"username": them.username, "password": PASSWORD}, headers={"origin": PANEL})
        assert res.status_code == 409 and res.json()["detail"] == admin_email.NO_ADDRESS and inbox == []
        # The operator's SQL (docs/SECURITY_STANDARDS.md §1a).
        counts = await run_documented("INSERT INTO admin_two_step", username=them.username, address="Ops.Them@Staff.Example")
        assert counts[-1] == 1
        _, step = await password(c, them)
        assert inbox[-1]["to"] == "ops.them@staff.example"
        first = code_in(inbox[-1])
        # A teammate sets a new one, with a code from their own app: it is used from now on, unproven.
        headers, csrf = await sign_in(c, me)
        writes = {**headers, "X-CSRF-Token": csrf}
        res = await c.put(f"/admoon/team/{them.id}/address", headers=writes,
                          json={"email": "New.Them@Staff.Example", "code": await fresh_code(me)})
        assert res.status_code == 200, res.text
        assert (await row_of(them))["email"] == "new.them@staff.example" and (await row_of(them))["email_verified_at"] is None
        assert (await audit(me, "platform_staff_address_set"))[-1]["email"] == "new.them@staff.example"
        # The code sent to the old address no longer opens anything.
        assert (await emailed(c, step, first)).status_code == 400
        await forget_sent_codes(them)
        _, step = await password(c, them)
        assert inbox[-1]["to"] == "new.them@staff.example"
        assert (await emailed(c, step, code_in(inbox[-1]))).status_code == 200
        assert (await row_of(them))["email_verified_at"] is not None
        listing = (await run_documented("BEGIN READ ONLY"))[-1]
        mine = next(r for r in listing if r.username == them.username)
        assert mine.staff_address == "new.them@staff.example" and mine.proven is True and mine.app is False
        assert mine.owner_address == f"{them.username}@owner.example"
    await forget_failures(me, them)


async def test_an_admin_cannot_set_their_own_address():
    me = await person(staff=True)
    await staff_address(me, "mine@staff.example")
    async with client() as c:
        headers, csrf = await sign_in(c, me)
        res = await c.put(f"/admoon/team/{me.id}/address", headers={**headers, "X-CSRF-Token": csrf},
                          json={"email": "elsewhere@evil.example", "code": await fresh_code(me)})
    assert res.status_code == 409 and (await row_of(me))["email"] == "mine@staff.example"


async def test_setting_a_teammates_address_takes_a_code_from_your_own_app(inbox):
    me, them, unenrolled = await person(staff=True), await person(staff=True), await person(staff=True)
    await staff_address(unenrolled)
    async with client() as c:
        headers, csrf = await sign_in(c, me)
        writes = {**headers, "X-CSRF-Token": csrf}
        url = f"/admoon/team/{them.id}/address"
        assert (await c.put(url, headers=writes, json={"email": "t@staff.example"})).status_code == 422
        res = await c.put(url, headers=writes, json={"email": "t@staff.example", "code": wrong_code(await two_step_key(me))})
        assert res.status_code == 400
        assert await row_of(them) is None
        # An admin without an app can't set one, not even with an emailed code.
        _, step = await password(c, unenrolled)
        signed = await emailed(c, step, code_in(inbox[-1]))
        theirs = {"Cookie": set_cookie(signed, admin_session.COOKIE).split(";")[0], "Origin": PANEL,
                  "X-CSRF-Token": signed.json()["csrf_token"]}
        await c.post("/auth/email-code", headers=theirs, json={"purpose": "confirm"})
        res = await c.put(url, headers=theirs, json={"email": "t@staff.example", "code": code_in(inbox[-1])})
        assert res.status_code == 403 and await row_of(them) is None
        res = await c.put(url, headers=writes, json={"email": "t@staff.example", "code": await fresh_code(me)})
        assert res.status_code == 200 and (await row_of(them))["email"] == "t@staff.example"
    await forget_failures(me, unenrolled)


async def test_the_owner_accounts_mailbox_is_refused_everywhere(inbox):
    me, them = await person(staff=True), await person(staff=True)
    await owner_of(them, email=f"{them.username}@owner.example")
    async with client() as c:
        headers, csrf = await sign_in(c, me)
        res = await c.put(f"/admoon/team/{them.id}/address", headers={**headers, "X-CSRF-Token": csrf},
                          json={"email": f"{them.username.upper()}@OWNER.example", "code": await fresh_code(me)})
        assert res.status_code == 409 and await row_of(them) is None
        counts = await run_documented("INSERT INTO admin_two_step", username=them.username,
                                      address=f"{them.username}@Owner.Example")
        assert counts[-1] == 0 and await row_of(them) is None
        # Set some other way, it is still refused at sign-in.
        await staff_address(them, f"{them.username}@owner.example")
        res = await c.post("/auth/login", json={"username": them.username, "password": PASSWORD}, headers={"origin": PANEL})
        assert res.status_code == 409 and res.json()["detail"] == admin_email.SAME_AS_OWNER and inbox == []
    await forget_failures(me)


async def test_owner_actions_on_a_platform_admins_account_take_the_acting_admins_code(inbox):
    me, them = await person(staff=True), await person(staff=True)
    linked, other = await owner_of(them), await owner_of()
    async with client() as c:
        headers, csrf = await sign_in(c, me)
        writes = {**headers, "X-CSRF-Token": csrf}
        reset = f"/admoon/owners/{linked.id}/reset-password"
        assert (await c.post(reset, headers=writes)).status_code == 428
        assert (await c.post(reset, headers=writes, json={"code": wrong_code(await two_step_key(me))})).status_code == 400
        res = await c.post(reset, headers=writes, json={"code": await fresh_code(me)})
        assert res.status_code == 200 and res.json()["workspace_logins_updated"] == 1
        assert (await audit(me, "owner_password_reset"))[-1]["confirmed_with"] == "app"
        # An owner with no platform admin: as before, no code.
        assert (await c.post(f"/admoon/owners/{other.id}/reset-password", headers=writes)).status_code == 200
        # Moving a workspace away from, or into, an admin's owner account.
        async with AsyncSessionLocal() as db:
            ws = await db.scalar(text("SELECT id FROM tenants WHERE owner_account_id = :o"), {"o": other.id})
        move = f"/admoon/owners/{linked.id}/workspaces"
        assert (await c.post(move, headers=writes, json={"tenant_id": str(ws)})).status_code == 428
        assert (await c.post(move, headers=writes, json={"tenant_id": str(ws), "code": await fresh_code(me)})).status_code == 200
        assert (await audit(me, "workspace_owner_changed"))[-1]["confirmed_with"] == "app"
        # Merging it.
        merge = f"/admoon/owners/{linked.id}/merge"
        assert (await c.post(merge, headers=writes, json={"into": str(other.id)})).status_code == 428
        assert (await c.post(merge, headers=writes, json={"into": str(other.id), "code": await fresh_code(me)})).status_code == 200
        assert (await audit(me, "owners_merged"))[-1]["confirmed_with"] == "app"
        # Deleting it waits until the admin's access is removed.
        async with AsyncSessionLocal() as db:
            await db.execute(text("UPDATE tenants SET owner_account_id = NULL WHERE owner_account_id = :o"), {"o": other.id})
            await db.commit()
        assert (await c.delete(f"/admoon/owners/{other.id}", headers=writes)).status_code == 409


async def test_an_acting_admin_without_an_app_confirms_with_an_emailed_code(inbox):
    me, them = await person(staff=True), await person(staff=True)
    await staff_address(me)
    linked = await owner_of(them)
    async with client() as c:
        _, step = await password(c, me)
        signed = await emailed(c, step, code_in(inbox[-1]))
        writes = {"Cookie": set_cookie(signed, admin_session.COOKIE).split(";")[0], "Origin": PANEL,
                  "X-CSRF-Token": signed.json()["csrf_token"]}
        reset = f"/admoon/owners/{linked.id}/reset-password"
        assert (await c.post(reset, headers=writes)).status_code == 428
        res = await c.post("/auth/email-code", headers=writes, json={"purpose": "confirm"})
        assert res.status_code == 200 and inbox[-1]["to"] == f"{me.username}@staff.example"
        assert (await c.post(reset, headers=writes, json={"code": "000000" if code_in(inbox[-1]) != "000000" else "111111"})).status_code == 400
        res = await c.post(reset, headers=writes, json={"code": code_in(inbox[-1])})
        assert res.status_code == 200, res.text
        assert (await audit(me, "owner_password_reset"))[-1]["confirmed_with"] == "email"
        assert (await c.post(reset, headers=writes, json={"code": code_in(inbox[-1])})).status_code == 400  # used
    await forget_failures(me)


async def test_giving_access_takes_the_acting_admins_code():
    me, newcomer = await person(staff=True), await person(staff=False)
    async with client() as c:
        headers, csrf = await sign_in(c, me)
        writes = {**headers, "X-CSRF-Token": csrf}
        assert (await c.post("/admoon/team", headers=writes, json={"user_id": str(newcomer.id)})).status_code == 428
        bad = await c.post("/admoon/team", headers=writes, json={"user_id": str(newcomer.id), "code": wrong_code(await two_step_key(me))})
        assert bad.status_code == 400
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            assert await db.scalar(text("SELECT is_superadmin FROM users WHERE id = :u"), {"u": newcomer.id}) is False
        res = await c.post("/admoon/team", headers=writes, json={"user_id": str(newcomer.id), "code": await fresh_code(me)})
        assert res.status_code == 200
        assert (await audit(me, "platform_access_granted"))[-1]["confirmed_with"] == "app"
    await forget_failures(me)
