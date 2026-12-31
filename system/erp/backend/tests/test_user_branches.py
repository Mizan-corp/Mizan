"""A new cashier can sell (#171): creating a user gives them branches, a shop with one branch gives it
by itself, existing users without one are handled, and a screen can say whom to ask.

Each test names what failed on the old code: POST /users took no branch, nothing assigned one, and
the till's branch list didn't say which branches were the user's.
"""
import os
import uuid

import pytest
from sqlalchemy import text

from app.db.base import AsyncSessionLocal
from app.db.migrations import MIGRATIONS
from app.platform.tenancy.context import current_tenant_id
from tests.conftest import give_roles
from tests.test_accounting_ledger import _env
from tests.test_reporting import _auth, _client, _scenario, _sql

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


async def _room(env: dict) -> dict:
    """On a plan with room for more users and branches."""
    async with AsyncSessionLocal() as s:
        await give_roles(s)
        await s.execute(text("UPDATE tenants SET plan = 'enterprise' WHERE id = :t"), {"t": env["tenant_id"]})
        await s.commit()
    return env


async def _one_branch() -> dict:
    return await _room(await _env())


async def _two_branches() -> dict:
    return await _room(await _scenario())


def _new(role: str = "cashier", **extra) -> dict:
    return {"username": f"n_{uuid.uuid4().hex[:10]}", "full_name": "سارة أحمد", "role": role,
            "password": "Pass12345!", **extra}


async def _create(c, env: dict, **kw) -> dict:
    r = await c.post("/users", json=_new(**kw), headers=_auth(env["cashier_id"], env["tenant_id"]))
    assert r.status_code == 200, r.text
    return r.json()


async def _row(c, env: dict, user_id: str) -> dict:
    rows = (await c.get("/users", headers=_auth(env["cashier_id"], env["tenant_id"]))).json()
    return next(r for r in rows if r["id"] == user_id)


async def test_a_new_cashier_in_a_one_branch_shop_sells_without_any_setup():
    """Fails on the old code at the first request: no branch, so the till's products were a 403."""
    env = await _one_branch()
    wh = str(env["warehouse_id"])
    async with _client() as c:
        user = await _create(c, env)
        h = _auth(user["id"], env["tenant_id"])
        branches = (await c.get("/stock/warehouses", headers=h)).json()
        assert [(b["id"], b["mine"]) for b in branches] == [(wh, True)]
        assert (await c.get("/products", params={"warehouse_id": wh}, headers=h)).status_code == 200
        shift = await c.post("/shifts/open", json={"warehouse_id": wh, "initial_amount": "0"}, headers=h)
        assert shift.status_code == 200, shift.text
        sale = await c.post("/sales", headers=h, json={
            "warehouse_id": wh, "shift_id": shift.json()["id"], "payment_method": "cash", "paid_amount": "100",
            "items": [{"product_id": str(env["product_id"]), "qty": "1", "unit_price": "100"}]})
        assert sale.status_code in (200, 201), sale.text
        row = await _row(c, env, user["id"])
        assert [b["id"] for b in row["branches"]] == [wh] and row["needs_branch"] is False and row["all_branches"] is False


async def test_with_several_branches_the_owner_chooses_and_the_others_stay_closed():
    env, other = await _two_branches(), await _two_branches()
    a, b = str(env["warehouse_id"]), str(env["warehouse2_id"])
    admin = _auth(env["cashier_id"], env["tenant_id"])
    async with _client() as c:
        user = await _create(c, env, warehouse_ids=[b])
        h = _auth(user["id"], env["tenant_id"])
        assert {x["id"]: x["mine"] for x in (await c.get("/stock/warehouses", headers=h)).json()} == {a: False, b: True}
        assert (await c.get("/products", params={"warehouse_id": b}, headers=h)).status_code == 200
        assert (await c.post("/shifts/open", json={"warehouse_id": b, "initial_amount": "0"}, headers=h)).status_code == 200
        for r in (await c.get("/products", params={"warehouse_id": a}, headers=h),
                  await c.get("/shifts/current", params={"warehouse_id": a}, headers=h),
                  await c.post("/shifts/open", json={"warehouse_id": a, "initial_amount": "0"}, headers=h)):
            assert r.status_code == 403, r.text
        # Another workspace's branch is refused, and no half-made user is left behind.
        payload = _new(warehouse_ids=[str(other["warehouse_id"])])
        assert (await c.post("/users", json=payload, headers=admin)).status_code == 404
        assert not await _sql(env, "SELECT 1 FROM users WHERE username = :u", u=payload["username"])
        # Changed later from Users, and written in the audit log.
        assert (await c.put(f"/users/{user['id']}/warehouses", json={"warehouse_ids": [a, b]}, headers=admin)).status_code == 200
        assert {x["id"] for x in (await _row(c, env, user["id"]))["branches"]} == {a, b}
        logged = await _sql(env, "SELECT 1 FROM audit_log WHERE entity_id = :u AND action_type = 'set_branches'",
                            u=uuid.UUID(user["id"]))
        assert len(logged) == 1


async def test_several_branches_and_none_chosen_is_flagged_and_says_whom_to_ask():
    """No branch is guessed: the list marks the user, and the till can name who sets it."""
    env = await _two_branches()
    async with _client() as c:
        user = await _create(c, env)
        h = _auth(user["id"], env["tenant_id"])
        row = await _row(c, env, user["id"])
        assert row["branches"] == [] and row["needs_branch"] is True
        assert [x["mine"] for x in (await c.get("/stock/warehouses", headers=h)).json()] == [False, False]
        owner = (await _sql(env, "SELECT full_name FROM users WHERE id = :u", u=env["cashier_id"]))[0][0]
        assert (await c.get("/users/branch-setters", headers=h)).json() == [owner]
        # A supervisor starts in branches like anybody. With «كل الفروع» they reach every one and are never marked; a doctor needs none.
        assert (await _row(c, env, (await _create(c, env, role="manager"))["id"]))["needs_branch"] is True
        boss, doctor = await _create(c, env, role="manager", all_branches=True), await _create(c, env, role="doctor")
        row = await _row(c, env, boss["id"])
        assert row["all_branches"] is True and row["needs_branch"] is False
        assert all(x["mine"] for x in (await c.get("/stock/warehouses", headers=_auth(boss["id"], env["tenant_id"]))).json())
        assert (await _row(c, env, doctor["id"]))["needs_branch"] is False


async def test_the_first_branch_goes_to_the_people_added_before_it_and_the_second_to_nobody():
    env = await _one_branch()
    admin = _auth(env["cashier_id"], env["tenant_id"])
    await _sql(env, "UPDATE warehouses SET is_active = false WHERE tenant_id = :t", t=env["tenant_id"])
    async with _client() as c:
        user = await _create(c, env)
        assert (await _row(c, env, user["id"]))["needs_branch"] is True
        first = await c.post("/stock/warehouses", json={"code": "N1", "name": "الفرع الأول"}, headers=admin)
        second = await c.post("/stock/warehouses", json={"code": "N2", "name": "الفرع الثاني"}, headers=admin)
        assert first.status_code == second.status_code == 200, first.text + second.text
        assert [b["id"] for b in (await _row(c, env, user["id"]))["branches"]] == [first.json()["id"]]


async def test_the_migration_gives_the_only_branch_to_existing_users_and_guesses_nothing_else():
    one, two = await _one_branch(), await _two_branches()
    async with _client() as c:
        lost = await _create(c, one, warehouse_ids=[])
        unsure = await _create(c, two)
    kept = two["users"]["cashier"]
    sql = dict(MIGRATIONS)["v180_only_branch"]
    async with AsyncSessionLocal() as s:
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        await s.execute(text(sql))
        await s.execute(text(sql))  # a second run changes nothing
        await s.commit()
    rows = "SELECT warehouse_id FROM user_warehouses WHERE user_id = :u"
    assert [r[0] for r in await _sql(one, rows, u=uuid.UUID(lost["id"]))] == [one["warehouse_id"]]
    assert await _sql(two, rows, u=uuid.UUID(unsure["id"])) == []
    assert [r[0] for r in await _sql(two, rows, u=kept)] == [two["warehouse_id"]]
