"""A button that writes money or stock writes once, against the database.

A double click sends the same request twice within a tenth of a second, before the screen has drawn its button
disabled; and after a cut connection the person presses again, though the first one was saved. Each of these
writes now takes the attempt's id (`client_id`, or the Idempotency-Key header): the same id again gets the first
answer and writes nothing. Without an id (a page opened before the release) they write as they always did.

Every case is measured the same way: what two requests at the same instant changed, in every balance and every
count, is what one alone changes.
"""
import asyncio
import uuid
from decimal import Decimal

import pytest

from tests.test_import_undo import cleanup_db_connections  # noqa: F401
from tests.test_ready_finance import _client, _sql, _ws, pytestmark  # noqa: F401

SUMS = ("safes.balance", "payment_wallets.balance", "customers.balance", "suppliers.balance", "stock_balances.qty", "drawer_transactions.amount",
        "supplier_transactions.amount", "hr_advances.amount", "acc_lines.debit", "sale_payments.amount")
COUNTS = ("products", "sales", "stock_movements", "stock_transfers", "purchase_receipts", "purchase_returns", "safe_deposits", "acc_entries", "audit_log")


async def _world(env) -> dict[str, Decimal]:
    """Every balance and every count a write could move."""
    parts = [f"SELECT '{s}' AS what, COALESCE(SUM({s.split('.')[1]}), 0)::numeric AS n FROM {s.split('.')[0]} WHERE tenant_id = :t" for s in SUMS]
    parts += [f"SELECT '{c}', count(*)::numeric FROM {c} WHERE tenant_id = :t" for c in COUNTS]
    return {r.what: r.n for r in await _sql(env, " UNION ALL ".join(parts), t=env["tenant_id"])}


def _changed(before: dict, after: dict) -> dict:
    return {k: after[k] - before[k] for k in after if after[k] != before[k]}


async def _ok(call) -> dict:
    r = await call
    assert r.status_code < 300, r.text
    return r.json()


async def _shift(c, env) -> str:
    return (await _ok(c.post("/shifts/open", json={"warehouse_id": str(env["warehouse_id"]), "initial_amount": "500"}, headers=env["h"]["admin"])))["id"]


async def _order(c, env, *, received: bool) -> str:
    h = env["h"]["admin"]
    supplier = await _ok(c.post("/suppliers", json={"name": "مورد"}, headers=h))
    order = await _ok(c.post("/purchases", headers=h, json={"warehouse_id": str(env["warehouse_id"]), "supplier_id": supplier["id"],
                                                            "items": [{"product_id": str(env["product_id"]), "qty": "20", "unit_cost": "10"}]}))
    if received:
        await _ok(c.post(f"/purchases/{order['id']}/receive", json={}, headers=h))
    return order["id"]


# Each: the path, what is sent, and another of the same kind.

async def supplier_payment(c, env):
    supplier = await _ok(c.post("/suppliers", json={"name": "مورد"}, headers=env["h"]["admin"]))
    body = {"type": "credit", "amount": "50", "method": "cash", "safe_id": str(env["safe_id"])}
    return f"/suppliers/{supplier['id']}/transactions", body, body | {"amount": "60"}


async def advance(c, env):
    await _sql(env, "UPDATE tenants SET active_modules = active_modules - 'hr' || CAST(:hr AS jsonb) WHERE id = :t", hr='["hr"]', t=env["tenant_id"])
    person = await _ok(c.post("/hr/employees", json={"name": "موظف", "monthly_salary": "5000"}, headers=env["h"]["admin"]))
    body = {"employee_id": str(person["id"]), "amount": "50", "safe_id": str(env["safe_id"])}
    return "/hr/advances", body, body | {"amount": "60"}


async def drawer_expense(c, env):
    body = {"type": "expense", "amount": "20", "note": "شاي"}
    return f"/shifts/{await _shift(c, env)}/transactions", body, body | {"amount": "25"}


async def drawer_to_safe(c, env):
    body = {"amount": "50", "safe_id": str(env["safe_id"]), "manager_id": str(env["users"]["admin"]), "manager_password": "Pass12345!"}
    return f"/shifts/{await _shift(c, env)}/revenue-delivery", body, body | {"amount": "60"}


async def stock_by_hand(c, env):
    body = {"product_id": str(env["product_id"]), "warehouse_id": str(env["warehouse_id"]), "movement_type": "damage", "qty": "2", "note": "كسر"}
    return "/stock/movements", body, body | {"qty": "3"}


async def old_transfer(c, env):
    body = {"product_id": str(env["product_id"]), "from_warehouse_id": str(env["warehouse_id"]), "to_warehouse_id": str(env["warehouse2_id"]), "qty": "2"}
    return "/stock/transfer", body, body | {"qty": "3"}


async def product_with_a_quantity(c, env):
    body = {"name": "صنف جديد", "retail_price": "30", "cost_price": "20", "opening_qty": "5", "opening_warehouse_id": str(env["warehouse_id"])}
    return "/products", body, body | {"opening_qty": "6"}


async def part_of_an_order_received(c, env):
    line = {"product_id": str(env["product_id"]), "qty_received": "3"}
    body = {"items": [line], "amount_paid": "10", "safe_id": str(env["safe_id"])}
    return f"/purchases/{await _order(c, env, received=False)}/receive", body, body | {"items": [line | {"qty_received": "4"}]}


async def part_returned_to_the_supplier(c, env):
    line = {"product_id": str(env["product_id"]), "qty": "3"}
    body = {"items": [line], "refund_amount": "10", "safe_id": str(env["safe_id"])}
    return f"/purchases/{await _order(c, env, received=True)}/returns", body, body | {"items": [line | {"qty": "4"}]}


async def part_of_a_sale_returned(c, env):
    product, shift = str(env["product_id"]), await _shift(c, env)
    sale = await _ok(c.post("/sales", headers=env["h"]["admin"], json={
        "warehouse_id": str(env["warehouse_id"]), "shift_id": shift, "payment_method": "cash", "items": [{"product_id": product, "qty": "10", "unit_price": "100"}]}))
    line = {"product_id": product, "qty": "1"}
    return f"/sales/{sale['id']}/partial-return", {"items": [line], "shift_id": shift}, {"items": [line | {"qty": "2"}], "shift_id": shift}


WRITES = (supplier_payment, advance, drawer_expense, drawer_to_safe, stock_by_hand, old_transfer, product_with_a_quantity,
          part_of_an_order_received, part_returned_to_the_supplier, part_of_a_sale_returned)


@pytest.mark.parametrize("write", WRITES, ids=lambda w: w.__name__)
async def test_sent_twice_at_the_same_instant_it_is_written_once(write):
    env = await _ws(accounting=True)
    async with _client() as c:
        path, body, other = await write(c, env)

        async def send(what=body, key=None, header=None):
            return await c.post(path, json=what | ({"client_id": key} if key else {}),
                                headers=env["h"]["admin"] | ({"Idempotency-Key": header} if header else {}))

        key, before = str(uuid.uuid4()), await _world(env)
        first, second = await asyncio.gather(send(key=key), send(key=key))
        assert (first.status_code < 300, second.status_code < 300) == (True, True), (first.text, second.text)
        assert second.json() == first.json()
        both = await _world(env)
        # Again after the answer was lost, in the body or in the header: still the first one's.
        assert (await send(key=key)).json() == (await send(header=key)).json() == first.json()
        assert await _world(env) == both
        # The id is this request's: with another amount it isn't answered with the first one's result.
        refused = await send(other, key=key)
        assert refused.status_code == 422, refused.text
        assert await _world(env) == both

        # What the two changed is what one changes: one more, meant this time, and one from an old page.
        once = _changed(before, both)
        assert once, "the test measures nothing"
        assert (await send(key=str(uuid.uuid4()))).status_code < 300
        meant = await _world(env)
        assert _changed(both, meant) == once
        assert (await send()).status_code < 300
        assert _changed(meant, await _world(env)) == once
