"""Goods bought without a supplier are paid in full, or a supplier is chosen: nothing is owed to nobody."""
import os
import uuid
from decimal import Decimal as D

import pytest
from sqlalchemy import text

from app.activities.general.modules.purchases import no_supplier
from app.db.base import AsyncSessionLocal
from app.platform.tenancy.clock import today
from app.platform.tenancy.context import bind_tenant
from app.platform.tenancy.models import Tenant
from tests.test_own_money import _get, _post
from tests.test_ready_finance import _client, _one, _sql, _ws, cleanup_db_connections  # noqa: F401
from tests.test_ready_sales_pos import _grant

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


async def _order(env: dict, qty: str = "5", cost: str = "16.75", **more) -> str:
    return (await _post(env, "/purchases", warehouse_id=str(env["warehouse_id"]), **more,
                        items=[{"product_id": str(env["product_id"]), "qty": qty, "unit_cost": cost}]))["id"]


async def _refused(env: dict, path: str, status: int = 400, who: str = "admin", **body) -> str:
    async with _client() as c:
        r = await c.post(path, json=body, headers=env["h"][who])
    assert r.status_code == status, r.text
    return r.json()["detail"]


async def _supplier(env: dict) -> str:
    return (await _post(env, "/suppliers", name=f"مورد {uuid.uuid4().hex[:4]}"))["id"]


async def _owed(env: dict, supplier: str) -> tuple[D, D]:
    """What we owe them on their account, and in the ledger."""
    return (await _one(env, "SELECT balance FROM suppliers WHERE id = :s", s=supplier),
            await _one(env, "SELECT COALESCE(SUM(l.credit - l.debit), 0) FROM acc_lines l JOIN acc_accounts a ON a.id = l.account_id "
                            "WHERE a.role = 'payables' AND l.party_id = :s", s=supplier))


async def _owed_to_nobody(env: dict) -> D:
    return await _one(env, "SELECT COALESCE(SUM(l.credit - l.debit), 0) FROM acc_lines l JOIN acc_accounts a ON a.id = l.account_id "
                           "WHERE a.role = 'payables' AND l.party_id IS NULL")


async def _received_before(env: dict, monkeypatch, **body) -> str:
    """An order received the way it could be before: 83.75 of goods, 10.50 paid, and no supplier."""
    order = await _order(env)
    with monkeypatch.context() as m:
        m.setattr(no_supplier, "someone_is_owed", lambda *_: None)
        await _post(env, f"/purchases/{order}/receive", amount_paid="10.50", safe_id=str(env["safe_id"]), **body)
    return order


async def test_part_of_the_price_is_refused_and_nothing_moves():
    env = await _ws(True)
    order, safe = await _order(env), str(env["safe_id"])
    held = "SELECT (SELECT SUM(balance) FROM safes), (SELECT COUNT(*) FROM stock_movements), (SELECT COUNT(*) FROM acc_entries)"
    before = await _sql(env, held)
    said = await _refused(env, f"/purchases/{order}/receive", amount_paid="10.50", safe_id=safe)
    assert "73.25" in said and "83.75" in said
    await _refused(env, f"/purchases/{order}/receive")
    assert await _sql(env, held) == before
    assert (await _get(env, f"/purchases/{order}"))["status"] == "draft"

    await _post(env, f"/purchases/{order}/receive", amount_paid="83.75", safe_id=safe)
    got = await _get(env, f"/purchases/{order}")
    assert (got["status"], D(got["owed_to_nobody"]), await _owed_to_nobody(env)) == ("received", D(0), D(0))


async def test_paying_all_of_it_pays_its_vat_too():
    env = await _ws(True)
    await _sql(env, "UPDATE products SET tax_code = 'standard' WHERE id = :p", p=env["product_id"])
    await _sql(env, "INSERT INTO store_settings (tenant_id, key, value) VALUES (:t, 'vat_registered', 'true'), (:t, 'prices_include_vat', 'false')",
               t=env["tenant_id"])
    order = await _order(env, qty="1", cost="100")
    await _post(env, f"/purchases/{order}/receive", pay_all=True, safe_id=str(env["safe_id"]))
    (got,) = (await _get(env, f"/purchases/{order}"))["receipts"]
    assert (D(got["total"]), D(got["amount_paid"])) == (D("114.00"), D("114.00"))


async def test_a_supplier_chosen_while_receiving_is_owed_the_rest():
    env = await _ws(True)
    order, supplier = await _order(env), await _supplier(env)
    await _post(env, f"/purchases/{order}/receive", amount_paid="10.50", safe_id=str(env["safe_id"]), supplier_id=supplier)
    assert (await _get(env, f"/purchases/{order}"))["supplier_id"] == supplier
    assert await _owed(env, supplier) == (D("73.25"), D("73.25"))
    another = await _supplier(env)
    order = await _order(env, supplier_id=supplier)
    await _refused(env, f"/purchases/{order}/receive", 409, supplier_id=another)
    await _refused(env, f"/purchases/{await _order(env)}/receive", 404, supplier_id=str(uuid.uuid4()))


async def test_who_may_not_pay_chooses_a_supplier():
    env = await _ws(False)
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        await _grant(s, env["users"]["cashier"], env["tenant_id"], "storekeeper")
        await s.execute(text("INSERT INTO user_warehouses (user_id, warehouse_id) VALUES (:u, :w)"),
                        {"u": env["users"]["cashier"], "w": env["warehouse_id"]})
        await s.commit()
    order, supplier = await _order(env), await _supplier(env)
    await _refused(env, f"/purchases/{order}/receive", 403, who="cashier", pay_all=True, safe_id=str(env["safe_id"]))
    await _refused(env, f"/purchases/{order}/receive", who="cashier")
    await _post(env, f"/purchases/{order}/receive", who="cashier", supplier_id=supplier)
    assert (await _owed(env, supplier))[0] == D("83.75")


async def test_what_was_left_owed_to_nobody_goes_on_a_suppliers_account_once(monkeypatch):
    env = await _ws(True)
    order, supplier = await _received_before(env, monkeypatch), await _supplier(env)
    assert D((await _get(env, f"/purchases/{order}"))["owed_to_nobody"]) == D("73.25") == await _owed_to_nobody(env)
    flow = f"/reports/cash-flow?from_date={today()}&to_date={today()}"
    paid = {x["key"]: x["out"] for x in (await _get(env, flow))["lines"]}
    assert paid == {"purchase_no_supplier": "10.50"}

    done = await _post(env, f"/purchases/{order}/supplier", supplier_id=supplier)
    assert (done["supplier_id"], D(done["added"])) == (supplier, D("73.25"))
    assert await _owed(env, supplier) == (D("73.25"), D("73.25"))
    got = await _get(env, f"/purchases/{order}")
    assert (got["supplier_id"], D(got["owed_to_nobody"]), await _owed_to_nobody(env)) == (supplier, D(0), D(0))
    assert [(p["type"], D(p["amount"])) for p in got["payments"]] == [("debit", D("73.25"))]
    assert {x["key"]: x["out"] for x in (await _get(env, flow))["lines"]} == paid  # what was paid then stays what it was
    await _refused(env, f"/purchases/{order}/supplier", 409, supplier_id=supplier)
    assert (await _owed(env, supplier))[0] == D("73.25")


async def test_the_next_receipt_brings_the_supplier_and_what_was_left(monkeypatch):
    env = await _ws(True)
    order = await _received_before(env, monkeypatch, items=[{"product_id": str(env["product_id"]), "qty_received": "3"}])  # 50.25
    supplier = await _supplier(env)
    await _post(env, f"/purchases/{order}/receive", supplier_id=supplier)
    assert await _owed(env, supplier) == (D("73.25"), D("73.25"))
    assert await _owed_to_nobody(env) == D(0)


async def test_an_order_received_before_the_books_began(monkeypatch):
    """Its goods were in the opening entry and its debt wasn't, since it was owed to nobody."""
    env = await _ws(False)
    order = await _received_before(env, monkeypatch)
    async with AsyncSessionLocal() as s:
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        shop = await s.get(Tenant, env["tenant_id"])
        shop.active_modules = [*shop.active_modules, "accounting"]
        await s.commit()
    supplier = await _supplier(env)
    await _post(env, f"/purchases/{order}/supplier", supplier_id=supplier)
    assert await _owed(env, supplier) == (D("73.25"), D("73.25"))
    assert await _owed_to_nobody(env) == D(0)


async def test_only_an_order_of_theirs_that_arrived_takes_a_supplier(monkeypatch):
    env = await _ws(False)
    draft, supplier = await _order(env), await _supplier(env)
    await _refused(env, f"/purchases/{draft}/supplier", supplier_id=supplier)
    order = await _received_before(env, monkeypatch)
    await _refused(env, f"/purchases/{order}/supplier", 404, supplier_id=str(uuid.uuid4()))
    await _refused(env, f"/purchases/{order}/supplier", 403, who="cashier", supplier_id=supplier)
    assert await _one(env, "SELECT supplier_id FROM purchase_orders WHERE id = :o", o=order) is None
