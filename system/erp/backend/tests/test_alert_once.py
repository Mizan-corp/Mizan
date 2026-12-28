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


async def _after_sale(env):
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        await check_low_stock_and_notify(s, env["tenant_id"], [env["product"]], env["a"])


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
