"""Platform staff are people of their own (ADR-022, v174): in no workspace, with their own password.

One person may hold a staff account, an owner account and a workspace login. Nothing done to one of
them reaches another: not a password, not a reset, not the workspace being deleted."""
import os
import uuid

import pytest
from sqlalchemy import text

from admin_api.routers import session as session_routes
from app.db.base import AsyncSessionLocal, engine
from app.db.migrations import MIGRATIONS
from app.platform.auth.models.staff import PlatformStaff
from app.platform.auth.security import hash_password, verify_password
from app.platform.auth.services import platform_staff
from main import app
from tests.sessions import admin_session_headers, two_step_key
from tests.test_admin_session import PASSWORD, client, person
from tests.test_admin_two_step import login, writes_of

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
NEW = "A-password-of-my-own"


@pytest.fixture(autouse=True)
async def fresh_engine():
    await engine.dispose()
    app.dependency_overrides[session_routes.login_limiter] = lambda: None
    yield
    app.dependency_overrides.pop(session_routes.login_limiter, None)
    await engine.dispose()


async def _sql(statement: str, **params):
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        result = await db.execute(text(statement), params)
        value = result.scalar() if result.returns_rows else None
        await db.commit()
        return value


async def _staff(staff_id) -> PlatformStaff:
    async with AsyncSessionLocal() as db:
        return await db.get(PlatformStaff, uuid.UUID(str(staff_id)))


async def _both():
    """One person as v174 leaves them: a staff account made from their workspace login, and that login, still flagged."""
    old = await person(staff=False)
    await _sql("UPDATE users SET is_superadmin = true, role = 'superadmin' WHERE id = :u", u=old.id)
    async with AsyncSessionLocal() as db:
        db.add(PlatformStaff(id=old.id, username=old.username, full_name="Same person", password_hash=old.password_hash))
        await db.commit()
    return old, await _staff(old.id)


async def test_the_migration_keeps_everyone_as_they_were():
    """On the tables as the release before left them, in a transaction that is rolled back."""
    v174 = dict(MIGRATIONS)["v174_platform_staff"]
    flagged, by_role, twin, gone, clinic_admin = (uuid.uuid4() for _ in range(5))
    tag = uuid.uuid4().hex[:8]
    async with engine.connect() as conn:
        raw = await conn.get_raw_connection()
        run, fetch = raw.driver_connection.execute, raw.driver_connection.fetch
        await run("BEGIN")
        try:
            await run("SELECT set_config('app.bypass', 'on', true)")
            await run("DELETE FROM admin_two_step; DROP TABLE platform_staff CASCADE;"
                      "ALTER TABLE admin_two_step ADD CONSTRAINT admin_two_step_user_id_fkey"
                      " FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE")
            for n, (uid, name, role, is_super, active) in enumerate([
                    (flagged, f"ammar-{tag}", "admin", True, True), (by_role, f"nour-{tag}", "superadmin", False, True),
                    (twin, f"Ammar-{tag}", "admin", True, False), (gone, f"gone-{tag}", "admin", False, True),
                    (clinic_admin, f"clinic-{tag}", "admin", False, True)]):
                home = uuid.uuid4()
                await run("INSERT INTO tenants (id, name, slug, status) VALUES ($1, 'Home', $2, 'active')", home, f"v174-{tag}-{n}")
                await run("INSERT INTO users (id, tenant_id, username, full_name, role, is_superadmin, is_active, password_hash,"
                          " created_at) VALUES ($1, $2, $3, 'Person', $4, $5, $6, $7, now() + $8 * interval '1 second')",
                          uid, home, name, role, is_super, active, f"hash-{n}", n)
            for uid in (flagged, gone):  # one still staff, one whose access was removed
                await run("INSERT INTO admin_two_step (user_id, secret, enabled_at, recovery_codes)"
                          " VALUES ($1, 'sealed', now(), '[\"r1\"]')", uid)
            for _ in range(2):  # a second run changes nothing
                await run(v174)
            staff = {r["id"]: r for r in await fetch("SELECT * FROM platform_staff")}
            assert {flagged, by_role, twin} <= set(staff) and not {gone, clinic_admin} & set(staff)
            assert (staff[flagged]["username"], staff[flagged]["password_hash"], staff[flagged]["is_active"]) == (f"ammar-{tag}", "hash-0", True)
            assert staff[twin]["username"] == f"Ammar-{tag}-2" and staff[twin]["is_active"] is False
            steps = await fetch("SELECT * FROM admin_two_step")
            assert [(r["user_id"], r["secret"], r["recovery_codes"]) for r in steps] == [(flagged, "sealed", ["r1"])]
            assert steps[0]["enabled_at"] is not None
            # Their old workspace goes, with its users: the staff account and its two-step sign-in stay.
            await run("DELETE FROM tenants WHERE id = (SELECT tenant_id FROM users WHERE id = $1)", flagged)
            assert not await fetch("SELECT 1 FROM users WHERE id = $1", flagged)
            assert await fetch("SELECT 1 FROM platform_staff JOIN admin_two_step ON user_id = id WHERE id = $1", flagged)
        finally:
            await run("ROLLBACK")


async def test_the_workspace_of_an_old_staff_login_can_be_deleted_while_they_are_signed_in():
    old, staff = await _both()
    slug = await _sql("SELECT slug FROM tenants WHERE id = :t", t=old.tenant_id)
    async with client() as c:
        writes = writes_of(await login(c, staff))
        gone = await c.delete(f"/admoon/tenants/{old.tenant_id}", headers=writes, params={"confirm": slug})
        assert gone.status_code == 200, gone.text
        assert await _sql("SELECT count(*) FROM users WHERE id = :u", u=old.id) == 0
        assert (await c.get("/admoon/overview", headers=writes)).status_code == 200  # the same session goes on
        assert (await login(c, staff)).status_code == 200
        logged = (await c.get("/admoon/activity", headers=writes)).json()["items"][:3]
        assert any(i["action"] == "tenant_deleted" and "Same person" in str(i) for i in logged), logged


async def test_a_workspace_login_never_opens_the_panel_whatever_its_flags():
    user = await person(staff=False)
    await _sql("UPDATE users SET is_superadmin = true, role = 'superadmin' WHERE id = :u", u=user.id)
    async with client() as c:
        assert (await login(c, user)).status_code == 401
        assert (await c.get("/admoon/overview", headers=admin_session_headers(user))).status_code == 401


async def test_the_panels_password_and_a_workspace_logins_are_two_passwords():
    old, staff = await _both()
    async with client() as c:
        writes = writes_of(await login(c, staff))
        assert (await c.post("/auth/password", headers=writes, json={"current": PASSWORD, "new": NEW})).status_code == 200
        assert verify_password(PASSWORD, await _sql("SELECT password_hash FROM users WHERE id = :u", u=old.id))
        # Whoever runs the workspace resets that login and turns it off: the panel doesn't notice.
        await _sql("UPDATE users SET password_hash = :h, is_active = false, tokens_valid_after = now() WHERE id = :u",
                   h=hash_password("Taken-over-9!"), u=old.id)
        assert (await login(c, staff, "Taken-over-9!")).status_code == 401
        assert (await login(c, staff, NEW)).status_code == 200


async def test_removing_a_teammate_ends_their_access_and_adding_them_again_keeps_one_account():
    me, them = await person(staff=True), await person(staff=True)
    await two_step_key(them)
    async with client() as c:
        writes = writes_of(await login(c, me))
        theirs = admin_session_headers(them)
        assert (await c.get("/auth/me", headers=theirs)).status_code == 200
        assert (await c.delete(f"/admoon/team/{me.id}", headers=writes)).status_code == 409
        assert (await c.delete(f"/admoon/team/{them.id}", headers=writes)).status_code == 200
        assert (await c.get("/auth/me", headers=theirs)).status_code == 401 and (await login(c, them)).status_code == 401
        team = {p["username"] for p in (await c.get("/admoon/team", headers=writes)).json()["items"]}
        assert me.username in team and them.username not in team
        body = {"username": them.username.upper(), "full_name": "Back again", "password": PASSWORD}
        back = await c.post("/admoon/team", headers=writes, json=body)
        assert back.status_code == 201 and back.json()["id"] == str(them.id)
        assert (await login(c, them, back.json()["password"])).json()["two_step"] is False
        assert (await c.post("/admoon/team", headers=writes, json=body)).status_code == 409
        assert (await c.post("/admoon/team", headers=writes, json={**body, "username": "a b"})).status_code == 422


async def test_an_activitys_layouts_are_the_admin_panels():
    me = await person(staff=True)
    async with client() as c:
        assert (await c.get("/admoon/layouts/activities")).status_code == 401
        writes = writes_of(await login(c, me))
        assert any(a["id"] == "retail" for a in (await c.get("/admoon/layouts/activities", headers=writes)).json())
        assert (await c.get("/admoon/layouts/activities/retail/layout", params={"role": "admin"}, headers=writes)).status_code == 200


async def test_the_operators_command_gives_a_lone_admin_a_password(capsys):
    me = await person(staff=True)
    assert await platform_staff._recover(me.username.upper()) == 0
    given = capsys.readouterr().out.split("\n")[0].split(": ")[1]
    async with client() as c:
        assert (await login(c, me)).status_code == 401 and (await login(c, me, given)).status_code == 200
    assert await platform_staff._recover("nobody-here") == 1
