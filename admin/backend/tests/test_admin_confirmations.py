"""What an admin's session alone must not do (E1-12): changing who can sign in to the panel. It takes the
acting admin's own proof: a code from their app while their two-step sign-in is on, their password while it
is off."""
import os
import uuid

import pytest

from admin_api.routers import session as session_routes
from main import app
from tests.sessions import fresh_code, two_step_key
from tests.test_admin_session import PANEL, PASSWORD, client, person, sign_in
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


async def test_adding_a_teammate(acting):
    name = f"Mona.{uuid.uuid4().hex[:6]}"
    async with client() as c:
        writes = await acting.start(c)

        async def add(proof):
            res = await c.post("/admoon/team", headers=writes, json={"username": name, "full_name": "Mona", **proof})
            if res.status_code == 201:
                made.update(res.json())
                res.status_code = 200
            return res

        made: dict = {}
        await _takes_proof(acting, add)
        assert made["username"] == name.lower()
        assert (await c.post("/auth/login", json={"username": name, "password": made["password"]}, headers={"origin": PANEL})).json()["two_step"] is False
    assert (await audit(acting.user, "platform_access_granted"))[-1]["confirmed_with"] == acting.named
    await forget_failures(acting.user)


async def test_giving_a_teammate_a_new_password(acting):
    them = await person(staff=True)
    async with client() as c:
        writes = await acting.start(c)
        assert (await c.post(f"/admoon/team/{acting.user.id}/password/reset", headers=writes, json=await acting.right())).status_code == 409
        await _takes_proof(acting, lambda proof: c.post(f"/admoon/team/{them.id}/password/reset", headers=writes, json=proof))
        assert (await login(c, them)).status_code == 401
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
