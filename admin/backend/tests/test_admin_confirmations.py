"""What an admin's session alone must not do (E1-12): changing who can sign in to the panel, or the owner
account linked to a platform admin. It takes the acting admin's own proof: a code from their app while
their two-step sign-in is on, their password while it is off."""
import os
import uuid

import pytest
from sqlalchemy import text

from admin_api.routers import session as session_routes
from app.db.base import AsyncSessionLocal
from app.platform.auth.models.owner import OwnerAccount
from app.platform.auth.models.user import User
from app.platform.auth.security import hash_password
from app.platform.tenancy.models import Tenant
from main import app
from tests.sessions import fresh_code, two_step_key
from tests.test_admin_session import PASSWORD, client, person, sign_in
from tests.test_admin_two_step import audit, forget_failures, login, row_of, writes_of, wrong_code

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture(autouse=True)
async def fresh_engine():
    from app.db.base import engine

    await engine.dispose()
    app.dependency_overrides[session_routes.login_limiter] = lambda: None
    yield
    app.dependency_overrides.pop(session_routes.login_limiter, None)
    await engine.dispose()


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


class Acting:
    """The acting admin, signed in, with two-step sign-in on or off."""

    def __init__(self, on: bool):
        self.on, self.named = on, "app" if on else "password"

    async def start(self, c) -> dict:
        self.user = await person(staff=True)
        if not self.on:
            return writes_of(await login(c, self.user))
        headers, csrf = await sign_in(c, self.user)
        return {**headers, "X-CSRF-Token": csrf}

    async def right(self) -> dict:
        return {"code": await fresh_code(self.user)} if self.on else {"password": PASSWORD}

    async def wrong(self) -> dict:
        return {"code": wrong_code(await two_step_key(self.user))} if self.on else {"password": "not-it"}

    async def other_kind(self) -> dict:
        """The proof the other setting would take: with two-step on, the password is not enough."""
        return {"password": PASSWORD} if self.on else {"code": "123456"}


@pytest.fixture(params=[False, True], ids=["two-step off", "two-step on"])
def acting(request) -> Acting:
    return Acting(request.param)


async def _takes_proof(acting: Acting, send) -> None:
    """`send(proof)` is refused without the right one, and works with it."""
    assert (await send({})).status_code == 428
    assert (await send(await acting.other_kind())).status_code == 428
    assert (await send(await acting.wrong())).status_code == 400
    done = await send(await acting.right())
    assert done.status_code == 200, done.text


async def test_giving_someone_access(acting):
    newcomer = await person(staff=False)
    async with client() as c:
        writes = await acting.start(c)
        await _takes_proof(acting, lambda proof: c.post("/admoon/team", headers=writes, json={"user_id": str(newcomer.id), **proof}))
        # They sign in with the password they have: nothing to set up first.
        assert (await login(c, newcomer)).json()["two_step"] is False
    assert (await audit(acting.user, "platform_access_granted"))[-1]["confirmed_with"] == acting.named
    await forget_failures(acting.user)


async def test_turning_a_teammates_two_step_off(acting):
    them = await person(staff=True)
    await two_step_key(them)
    async with client() as c:
        writes = await acting.start(c)
        team = {p["id"]: p for p in (await c.get("/admoon/team", headers=writes)).json()["items"]}
        assert team[str(them.id)]["two_step"] is True and team[str(acting.user.id)]["two_step"] is acting.on
        mine = await c.post(f"/admoon/team/{acting.user.id}/two-step/reset", headers=writes, json=await acting.right())
        assert mine.status_code == 409  # your own takes both the password and a code, on the Account page
        await _takes_proof(acting, lambda proof: c.post(f"/admoon/team/{them.id}/two-step/reset", headers=writes, json=proof))
        assert (await login(c, them)).json()["two_step"] is False and (await row_of(them))["secret"] is None
    assert (await audit(acting.user, "platform_two_step_reset"))[-1]["confirmed_with"] == acting.named
    await forget_failures(acting.user)


async def test_an_owner_account_linked_to_a_platform_admin(acting):
    them = await person(staff=True)
    linked, other = await owner_of(them), await owner_of()
    async with client() as c:
        writes = await acting.start(c)
        # An owner with no platform admin: no proof asked.
        assert (await c.post(f"/admoon/owners/{other.id}/reset-password", headers=writes)).status_code == 200
        await _takes_proof(acting, lambda proof: c.post(f"/admoon/owners/{linked.id}/reset-password", headers=writes, json=proof))
        async with AsyncSessionLocal() as db:
            ws = await db.scalar(text("SELECT id FROM tenants WHERE owner_account_id = :o"), {"o": other.id})
        await _takes_proof(acting, lambda proof: c.post(f"/admoon/owners/{linked.id}/workspaces", headers=writes, json={"tenant_id": str(ws), **proof}))
        await forget_failures(acting.user)
        await _takes_proof(acting, lambda proof: c.post(f"/admoon/owners/{linked.id}/merge", headers=writes, json={"into": str(other.id), **proof}))
        # Deleting it waits until the admin's access is removed.
        async with AsyncSessionLocal() as db:
            await db.execute(text("UPDATE tenants SET owner_account_id = NULL WHERE owner_account_id = :o"), {"o": other.id})
            await db.commit()
        assert (await c.delete(f"/admoon/owners/{other.id}", headers=writes)).status_code == 409
    for action in ("owner_password_reset", "workspace_owner_changed", "owners_merged"):
        assert (await audit(acting.user, action))[-1]["confirmed_with"] == acting.named, action
    await forget_failures(acting.user)
