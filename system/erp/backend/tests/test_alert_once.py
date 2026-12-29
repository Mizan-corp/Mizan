"""An alert is written once, however many people open the ERP at the same moment (#556).

The bell runs the system scan each time it opens. The scan looked for an alert of the type in the
last 20 hours and wrote one when there was none, with nothing holding the workspace in between: two
scans at once both saw none and both wrote (7 of 8 tries). The check after a sale has the same shape,
and failed with MultipleResultsFound once two alerts existed. `claim_alert` now answers one of them.
"""
import asyncio
import os
import uuid

import pytest

from app.activities.general.modules.inventory.models.product import Product
from app.activities.general.modules.inventory.services.stock import check_low_stock_and_notify
from app.db.base import AsyncSessionLocal
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from tests.test_c_stock_pur import _client, _env, _exec, _rows, cleanup_db_connections  # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


async def _low_shop() -> dict:
    env = await _env()
    await _exec(env, "UPDATE products SET reorder_point = 50 WHERE id = :p", p=env["product"])
    return env


async def _alerts(env, kind="low_stock") -> int:
    """How many the manager reads: each of the people an alert is for has their own."""
    return (await _rows(env, "SELECT COUNT(*) AS n FROM notifications WHERE type = :k AND (user_id IS NULL OR user_id = :u)",
                        k=kind, u=env["users"]["manager"]))[0].n


async def _scan(c, env):
    r = await c.post("/notifications/generate-system-alerts", headers=env["h"]["manager"])
    assert r.status_code == 200, r.text
    return r.json()["generated_count"]


async def _after_sale(env, product="product"):
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        await check_low_stock_and_notify(s, env["tenant_id"], [env[product]], env["a"])


async def test_scans_at_the_same_moment_write_one_alert():
    async with _client() as c:
        for _ in range(6):
            env = await _low_shop()
            await c.get("/auth/me", headers=env["h"]["manager"])  # connections warm, as in an open ERP
            generated = await asyncio.gather(*[_scan(c, env) for _ in range(4)])
            assert await _alerts(env) == 1
            assert sorted(generated) == [0, 0, 0, 1]


async def test_each_kind_of_alert_is_written_once():
    async with _client() as c:
        for _ in range(3):
            env = await _low_shop()
            await _exec(env, "UPDATE tenants SET plan = 'trial', trial_ends_at = now() + interval '2 days' WHERE id = :t")
            await c.get("/auth/me", headers=env["h"]["manager"])
            generated = await asyncio.gather(*[_scan(c, env) for _ in range(3)])
            assert (await _alerts(env), await _alerts(env, "billing_alert")) == (1, 1)
            assert sum(generated) == 2


async def test_a_sale_and_a_scan_at_the_same_moment_write_one_alert():
    async with _client() as c:
        for _ in range(4):
            env = await _low_shop()
            await c.get("/auth/me", headers=env["h"]["manager"])
            await asyncio.gather(_scan(c, env), asyncio.create_task(_after_sale(env)), asyncio.create_task(_after_sale(env)))
            assert await _alerts(env) == 1


async def _older(env, hours: int) -> None:
    """Every alert so far was written this many hours earlier."""
    await _exec(env, "UPDATE notifications SET created_at = created_at - make_interval(hours => :h) WHERE tenant_id = :t", h=hours)


async def test_the_scan_and_the_sales_tell_of_a_product_once_a_day():
    env = await _low_shop()
    await _exec(env, "UPDATE products SET stock_status = 'untracked' WHERE id = :p", p=env["other"])
    async with AsyncSessionLocal() as s:  # four that ran out come first: the scan counts five and names three of them
        await bind_tenant(s, env["tenant_id"])
        s.add_all([Product(id=uuid.uuid4(), tenant_id=env["tenant_id"], name=f"نفد {n}", code=f"OUT-{uuid.uuid4().hex[:8]}",
                           retail_price=1, cost_price=1, stock_status="tracked", is_active=True) for n in range(4)])
        await s.commit()
    async with _client() as c:
        assert await _scan(c, env) == 1
    [scan] = await _rows(env, "SELECT body, data_json FROM notifications WHERE user_id = :u", u=env["users"]["manager"])
    assert scan.data_json["count"] == 5 and "صنف مخزن" not in scan.body
    await _older(env, 5)  # past the four hours between two alerts after a sale
    await _after_sale(env)
    assert await _alerts(env) == 1  # it was 2, about the same product
    await _exec(env, "UPDATE products SET stock_status = 'tracked' WHERE id = :p", p=env["other"])
    await _after_sale(env, "other")
    assert await _alerts(env) == 2  # another product is news
    await _older(env, 21)
    await _after_sale(env)
    assert await _alerts(env) == 3  # and the next day the first one is again


async def test_an_alert_removed_from_the_bell_isnt_written_again():
    env = await _low_shop()
    manager = env["h"]["manager"]

    async def listed(c):
        return [n["id"] for n in (await c.get("/notifications", headers=manager)).json()["items"] if n["type"] == "low_stock"]

    async with _client() as c:
        assert await _scan(c, env) == 1
        await _exec(env, "DELETE FROM notifications WHERE tenant_id = :t AND user_id <> :u", u=env["users"]["manager"])  # a shop of one
        assert (await c.delete(f"/notifications/{(await listed(c))[0]}", headers=manager)).status_code == 200
        assert await _scan(c, env) == 0
        assert await listed(c) == []


async def test_the_check_after_a_sale_lives_with_two_old_alerts():
    env = await _low_shop()
    for _ in range(2):
        await _exec(env, "INSERT INTO notifications (id, tenant_id, type, severity, title, body, is_read)"
                         " VALUES (:i, :t, 'low_stock', 'warning', 'x', 'x', false)", i=uuid.uuid4())
    await _after_sale(env)  # MultipleResultsFound before
    assert await _alerts(env) == 2


async def test_two_shops_each_get_theirs_and_an_old_alert_doesnt_hold_a_new_one():
    one, two = await _low_shop(), await _low_shop()
    await _exec(one, "INSERT INTO notifications (id, tenant_id, type, severity, title, body, is_read, created_at)"
                     " VALUES (:i, :t, 'low_stock', 'warning', 'x', 'x', false, now() - interval '21 hours')", i=uuid.uuid4())
    async with _client() as c:
        assert await asyncio.gather(_scan(c, one), _scan(c, two)) == [1, 1]
    assert (await _alerts(one), await _alerts(two)) == (2, 1)
    current_tenant_id.set(None)
