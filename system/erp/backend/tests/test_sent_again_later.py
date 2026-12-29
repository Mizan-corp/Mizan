"""What a till made without a connection reaches the server, its answer is lost, and the shop closes for ten days: the till
sends it again. The keys that stop a repeat are gone by then (framework/idempotency.py keeps them 7 days), so what was
made remembers which one it is itself: one invoice, its money and its goods once, one shift."""
import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.db.base import AsyncSessionLocal
from app.framework.idempotency import purge_old
from tests.test_offline_sold_at import cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_plan_end import _ends
from tests.test_ready_sales_pos import _body, _client, _env, _sql

DAYS = 10
AWAY = timedelta(days=DAYS)


async def _ten_days_pass(env) -> None:
    for table, times in (("sales", ("created_at", "received_at")), ("idempotency_keys", ("created_at",))):
        await _sql(env, f"UPDATE {table} SET " + ", ".join(f"{t} = {t} - interval '{DAYS} days'" for t in times) + " WHERE tenant_id = :t", t=env["tid"])
    async with AsyncSessionLocal() as s:
        await purge_old(s)
    assert await _sql(env, "SELECT 1 FROM idempotency_keys WHERE tenant_id = :t", t=env["tid"]) == []


async def _books(env) -> dict:
    """Every row a sale makes, and what it leaves in the drawer's, the wallet's, the customer's and the shelf's numbers."""
    rows = {table: (await _sql(env, f"SELECT count(*) FROM {table} WHERE tenant_id = :t", t=env["tid"]))[0][0]
            for table in ("sales", "sale_payments", "drawer_transactions", "wallet_transactions", "stock_movements")}
    for name, sql, one in (("wallet", "SELECT balance FROM payment_wallets WHERE id = :i", "wallet"), ("customer", "SELECT balance FROM customers WHERE id = :i", "customer"),
                           ("shelf", "SELECT sum(qty) FROM stock_balances WHERE product_id = :i", "product")):
        rows[name] = (await _sql(env, sql, i=env[one]))[0][0]
    return rows


async def _sent_once(c, env) -> tuple[dict, dict]:
    """A sale paid in three ways, recorded; the till never heard the answer."""
    paid = [{"method": "cash", "amount": "50"}, {"method": "wallet", "amount": "30", "wallet_id": str(env["wallet"])}, {"method": "credit", "amount": "20"}]
    body = _body(env, local_id=str(uuid.uuid4()), shift_id=str(env["shift"]), customer_id=str(env["customer"]), payments=paid,
                 created_at=datetime.now(UTC).isoformat(), saved_seconds_ago=30)
    first = await c.post("/sales", json=body, headers=env["h"]["cashier"])
    assert first.status_code == 200 and first.json()["already_recorded"] is False, first.text
    return {**body, "saved_seconds_ago": int(AWAY.total_seconds())}, first.json()


async def _again(c, env, body, first) -> None:
    r = await c.post("/sales", json=body, headers=env["h"]["cashier"])
    assert r.status_code == 200, r.text
    assert (r.json()["id"], r.json()["already_recorded"]) == (first["id"], True)


async def test_a_sale_sent_again_ten_days_later_is_the_first_one():
    env = await _env()
    async with _client() as c:
        body, first = await _sent_once(c, env)
        before = await _books(env)
        await _ten_days_pass(env)
        await _again(c, env, body, first)
        # And by a till whose cashier has since closed that shift.
        assert (await c.post(f"/shifts/{env['shift']}/close", json={"closing_balance": "1050"}, headers=env["h"]["cashier"])).status_code == 200
        closed = await _books(env)
        await _again(c, env, body, first)
        assert await _books(env) == closed
    assert {k: v for k, v in closed.items() if k != "drawer_transactions"} == {k: v for k, v in before.items() if k != "drawer_transactions"}


@pytest.mark.parametrize("since", ["the plan ended", "the cashier moved to another branch", "the till was turned off", "the month was closed"])
async def test_a_recorded_sale_is_never_refused_for_what_changed_since(since):
    """Refused, it stays on the till as a sale that was never recorded, and someone writes it again by hand."""
    env = await _env()
    async with _client() as c:
        body, first = await _sent_once(c, env)
        before = await _books(env)
        await _ten_days_pass(env)
        if since == "the plan ended":
            await _ends(env, AWAY - timedelta(days=1))
        elif since == "the cashier moved to another branch":
            await _sql(env, "DELETE FROM user_warehouses WHERE user_id = :u AND warehouse_id = :w", u=env["cashier"], w=env["wh"])
        elif since == "the till was turned off":
            await _sql(env, "UPDATE tenants SET active_modules = active_modules - 'pos' WHERE id = :t", t=env["tid"])
        else:
            await _sql(env, "INSERT INTO accounting_periods (id, tenant_id, month, status) SELECT gen_random_uuid(), :t, m, 'closed' "
                            "FROM (SELECT DISTINCT unnest(ARRAY[to_char(now(), 'YYYY-MM'), to_char(now() AT TIME ZONE 'Africa/Cairo', 'YYYY-MM')]) AS m) months "
                            "ON CONFLICT (tenant_id, month) DO UPDATE SET status = 'closed'", t=env["tid"])
        await _again(c, env, body, first)
        assert await _books(env) == before


async def test_a_shift_sent_again_after_it_was_closed_opens_no_second_one():
    """Opened on the till, its answer lost. A manager closed it from the office, and the till sends it when it is back."""
    env = await _env()
    opened = {"local_id": str(uuid.uuid4()), "warehouse_id": str(env["wh2"]), "initial_amount": "500", "opened_at": (datetime.now(UTC) - timedelta(hours=2)).isoformat()}
    async with _client() as c:
        h = env["h"]["cashier"]
        first, copy = await asyncio.gather(*[c.post("/shifts/open", json=opened, headers=h) for _ in range(2)])  # at the same moment
        assert (first.status_code, copy.status_code) == (200, 200) and first.json()["id"] == copy.json()["id"], (first.text, copy.text)
        assert (await c.post(f"/shifts/{first.json()['id']}/close", json={"closing_balance": "500"}, headers=h)).status_code == 200
        await _ends(env, AWAY)  # nor is it refused for what changed since
        again = await c.post("/shifts/open", json=opened, headers=h)
        assert again.status_code == 200 and (again.json()["id"], again.json()["status"]) == (first.json()["id"], "closed"), again.text
        # The device's id is one shift's. Another shop's device may have the same.
        other = await _env()
        there = await c.post("/shifts/open", json={**opened, "warehouse_id": str(other["wh2"])}, headers=other["h"]["cashier"])
        assert there.status_code == 200 and there.json()["id"] != first.json()["id"], there.text
    shifts = await _sql(env, "SELECT id, status, initial_amount FROM shifts WHERE cashier_id = :u AND warehouse_id = :w", u=env["cashier"], w=env["wh2"])
    assert len(shifts) == 1, (again.status_code, again.text, shifts)
