"""Removing the sample data from a shop that has been working (framework/samples.py): the plan the
owner reads is what goes, what they used stays, and their cash and stock are kept to the unit."""
import os
import uuid
from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.db.base import AsyncSessionLocal
from app.framework import samples
from app.models.registry import load_all_models
from app.platform.tenancy.context import bind_tenant, current_tenant_id, install_tenancy_events
from main import app
from tests.test_empty_start import _new, _rows, made  # noqa: F401  (the fixture cleans up)

load_all_models()
install_tenancy_events()

# ── The arithmetic, with no database ─────────────────────────────────────────────────────────

A, B = "main", "second"


def _mv(kind, qty, w=A, ref=None, sale=None):
    return NS(kind=kind, qty=D(qty), warehouse_id=w, ref_id=ref, sale_id=sale)


@pytest.mark.parametrize("name,opening,moves,own", [
    ("nothing happened", {A: 100}, [], {A: 0}),
    ("sold sample goods", {A: 100}, [_mv("sale", 2, ref="s1")], {A: 0}),
    ("sold two, one came back", {A: 100}, [_mv("sale", 2, ref="s1"), _mv("return_in", 1, ref="r1")], {A: 0}),
    ("bought ten, sold three, one came back", {A: 100},
     [_mv("purchase", 10, ref="p"), _mv("sale", 3, ref="s1"), _mv("return_in", 1, ref="r1")], {A: 8}),
    ("sold past what was bought", {A: 100}, [_mv("purchase", 5, ref="p"), _mv("sale", 7, ref="s1")], {A: 0}),
    ("sold past it, then everything came back", {A: 100},
     [_mv("purchase", 5, ref="p"), _mv("sale", 7, ref="s1"), _mv("return_in", 7, ref="r1")], {A: 5}),
    ("moved sample goods", {A: 100, B: 0}, [_mv("transfer_out", 10, ref="t"), _mv("transfer_in", 10, B, ref="t")], {A: 0, B: 0}),
    ("moved bought goods", {A: 100, B: 7},
     [_mv("purchase", 10, ref="p"), _mv("transfer_out", 4, ref="t"), _mv("transfer_in", 4, B, ref="t")], {A: 6, B: 4}),
    ("sent back to the supplier", {A: 100}, [_mv("purchase", 10, ref="p"), _mv("return_out", 4, ref="pr")], {A: 6}),
    ("counted less on the shelf", {A: 100}, [_mv("adjustment_out", 95)], {A: 5}),
    ("found more on the shelf", {A: 100}, [_mv("adjustment_in", 5)], {A: 5}),
    ("damaged", {A: 100}, [_mv("purchase", 10, ref="p"), _mv("damage", 3)], {A: 7}),
    ("cancelled a sample sale", {A: 100}, [_mv("return_in", 3, ref="demo", sale="demo")], {A: 0}),
    ("returned from a sample sale", {A: 100}, [_mv("return_in", 3, ref="r9", sale="r9")], {A: 0}),
    ("a website order taken, then cancelled", {A: 100},
     [_mv("purchase", 1, ref="p"), _mv("sale", 2, ref="o"), _mv("return_in", 2, ref="o")], {A: 1}),
    ("below zero, where the shop allows it", {A: 3}, [_mv("purchase", 2, ref="p"), _mv("sale", 9, ref="s1")], {A: -4}),
])
def test_own_stock(name, opening, moves, own):
    assert samples.replay(moves, opening, {"demo"}, {"r1": "s1", "r9": "demo"}) == {w: D(q) for w, q in own.items()}, name


# ── A shop that worked for a while ───────────────────────────────────────────────────────────

pg = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
SAMPLE_TABLES = ("sales", "sale_items", "sale_payments", "products", "categories", "subcategories", "customers", "suppliers",
                 "warehouses", "payment_wallets", "safes", "stock_balances")


async def _exec(tid, sql, **p):
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as db:
        await bind_tenant(db, tid)
        rows = await db.execute(text(sql), {"t": tid, **p})
        out = rows.all() if rows.returns_rows else None
        await db.commit()
        return out


async def _one(tid, sql, **p):
    return (await _exec(tid, sql, **p))[0][0]


def _client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _ok(call, code=200):
    r = await call
    assert r.status_code == code, r.text
    return r.json() if r.content else None


async def _stock(tid):
    return {(p, w): q for p, w, q in await _exec(tid, "SELECT product_id, warehouse_id, qty FROM stock_balances WHERE tenant_id = :t")}


@pg
async def test_a_working_shop_keeps_everything_of_its_own(made):  # noqa: F811
    tid, h = await _new(made, plan="pro", scale="medium", demo_data=True)
    main, second, third = [r[0] for r in await _exec(tid, "SELECT id FROM warehouses WHERE tenant_id = :t ORDER BY code")]
    p = [r[0] for r in await _exec(tid, """SELECT p.id FROM products p JOIN stock_balances b ON b.product_id = p.id AND b.warehouse_id = :w
        WHERE p.tenant_id = :t AND b.qty >= 20 AND p.unit = 'عدد' ORDER BY p.code LIMIT 8""", w=main)]
    sold, bought, moved, edited, ordered, counted, on_draft, untouched = p
    # The customers screen and the sales screen agree on what the samples owe.
    async with _client() as c:
        owed = (await _ok(c.get("/sales/summary", headers=h)))["outstanding"]
        assert D(str(owed)) > 0 and D(str(owed)) == await _one(tid, "SELECT SUM(balance) FROM customers WHERE tenant_id = :t")

        shift = await _ok(c.post("/shifts/open", headers=h, json={"warehouse_id": str(main), "initial_amount": "50"}))

        async def sell(items, **kw):
            return await _ok(c.post("/sales", headers=h, json={
                "warehouse_id": str(main), "sale_mode": "retail", "payment_method": "cash", **kw,
                "items": [{"product_id": str(i), "qty": str(q), "unit_price": str(await _one(tid, "SELECT retail_price FROM products WHERE id = :p AND tenant_id = :t", p=i))}
                          for i, q in items]}))

        # His own product: 6 in, 1 sold, 2 moved.
        mine = (await _ok(c.post("/products", headers=h, json={"name": "صنف المحل", "retail_price": "10", "cost_price": "6"})))["id"]
        await _ok(c.post("/stock/movements", headers=h, json={"product_id": mine, "warehouse_id": str(main), "movement_type": "opening_stock", "qty": "6"}))
        # Sample products sold, one piece returned.
        s1 = await sell([(sold, 2), (mine, 1)])
        line = next(i["id"] for i in s1["items"] if i["product_id"] == str(sold))
        await _ok(c.post(f"/sales/{s1['id']}/partial-return", headers=h, json={"items": [{"sale_item_id": line, "qty": 1}]}))
        # A sample product bought from a sample supplier (10), sold (3), sent back (2).
        supplier = await _one(tid, "SELECT id FROM suppliers WHERE tenant_id = :t ORDER BY name LIMIT 1")
        po = (await _ok(c.post("/purchases", headers=h, json={"warehouse_id": str(main), "supplier_id": str(supplier),
                                                               "items": [{"product_id": str(bought), "qty": 10, "unit_cost": 7}]})))["id"]
        await _ok(c.post(f"/purchases/{po}/receive", headers=h, json={}))
        await sell([(bought, 3)])
        await _ok(c.post(f"/purchases/{po}/returns", headers=h, json={"items": [{"product_id": str(bought), "qty": 2}]}), 201)
        # Moved between branches: bought goods and sample goods.
        for pid, qty in ((bought, 4), (moved, 5), (mine, 2)):
            await _ok(c.post("/stock/transfer", headers=h, json={"product_id": str(pid), "from_warehouse_id": str(main),
                                                                 "to_warehouse_id": str(second), "qty": str(qty)}))
        # Edited, counted on the shelf, and on a draft.
        await _ok(c.put(f"/products/{edited}", headers=h, json={"name": "اسم من صاحب المحل"}))
        on_hand = (await _stock(tid))[(counted, main)]
        await _ok(c.post("/stock/movements", headers=h, json={"product_id": str(counted), "warehouse_id": str(main),
                                                              "movement_type": "adjustment_out", "qty": str(on_hand - 5)}))
        await _ok(c.post("/sales/draft", headers=h, json={"warehouse_id": str(main), "sale_mode": "retail",
                                                          "items": [{"product_id": str(on_draft), "qty": "1", "unit_price": "10"}]}))
        # On credit to a sample customer, and money taken on a sample invoice.
        credit_sale, buyer, amount = (await _exec(tid, """SELECT id, customer_id, net_total FROM sales WHERE tenant_id = :t AND is_demo AND is_credit
            AND status::text = 'confirmed' ORDER BY invoice_number LIMIT 1"""))[0]
        await _ok(c.post(f"/customers/{buyer}/payments", headers=h, json={"amount": "5", "sale_id": str(credit_sale)}))
        # A sample sale cancelled, another returned.
        cancelled, returned = [r[0] for r in await _exec(tid, """SELECT id FROM sales WHERE tenant_id = :t AND is_demo AND NOT is_credit
            AND status::text = 'confirmed' AND warehouse_id = :w ORDER BY invoice_number LIMIT 2""", w=main)]
        assert (await c.put(f"/sales/{cancelled}/cancel", headers=h)).status_code in (200, 404, 405)
        await _ok(c.post(f"/sales/{returned}/return", headers=h))
        # A website order for a sample product, taken on.
        order = uuid.uuid4()
        await _exec(tid, """INSERT INTO storefront_orders (id, tenant_id, order_number, customer_name, customer_phone, delivery_type, subtotal,
                delivery_fee, total_amount, status) VALUES (:o, :t, 'ORD-1', 'منى', '01000000000', 'pickup', 10, 0, 10, 'pending')""", o=order)
        await _exec(tid, """INSERT INTO storefront_order_items (id, tenant_id, order_id, product_id, product_name, unit_price, quantity, total_price)
                VALUES (gen_random_uuid(), :t, :o, :p, 'صنف', 10, 1, 10)""", o=order, p=ordered)
        await _ok(c.post(f"/modules/storefront/orders/{order}/status", headers=h, json={"status": "confirmed", "warehouse_id": str(main)}))
        # Cash into the safe, and the shift closed.
        safe, before_cash = (await _exec(tid, "SELECT id, balance FROM safes WHERE tenant_id = :t"))[0]
        assert before_cash == 25000
        await _ok(c.post(f"/safes/{safe}/deposit", headers=h, json={"amount": "120"}))
        closed = await _ok(c.post(f"/shifts/{shift['id']}/close", headers=h, json={"closing_balance": "80", "next_day_drawer": "80"}))
        shift_before = await _exec(tid, "SELECT * FROM shifts WHERE tenant_id = :t")
        cash_moved = await _one(tid, "SELECT SUM(CASE tx_type WHEN 'deposit' THEN amount ELSE -amount END) FROM safe_transactions WHERE tenant_id = :t")
        own_sales = await _exec(tid, "SELECT id, net_total, status::text FROM sales WHERE tenant_id = :t AND NOT is_demo ORDER BY id")
        assert closed["status"] == "closed"

        # Looking changes nothing, and says what will go.
        bar = await _ok(c.get("/platform/samples", headers=h))
        assert bar["any"] and bar["can_remove"] and bar["products"] == 60
        plan = await _ok(c.get("/platform/samples/plan", headers=h))
        assert plan == await _ok(c.get("/platform/samples/plan", headers=h)) and plan["blocked"] is None
        counted_before = {t: await _one(tid, f"SELECT count(*) FROM {t} WHERE tenant_id = :t") for t in SAMPLE_TABLES}

        stale = await c.post("/platform/wipe-demo", headers=h, json={"token": "old"})
        assert stale.status_code == 409 and stale.json()["detail"]["plan"] == plan
        assert counted_before == {t: await _one(tid, f"SELECT count(*) FROM {t} WHERE tenant_id = :t") for t in SAMPLE_TABLES}

        done = await _ok(c.post("/platform/wipe-demo", headers=h, json={"token": plan["token"]}))

        # The plan is what went, table by table.
        assert done == {"removed": plan["remove"], "kept": plan["keep"]}
        for t, n in plan["remove"].items():
            assert counted_before[t] - await _one(tid, f"SELECT count(*) FROM {t} WHERE tenant_id = :t") == n, t
        for t in SAMPLE_TABLES:
            assert await _one(tid, f"SELECT count(*) FROM {t} WHERE tenant_id = :t AND is_demo") == 0, t

        # What he used is there, under his names; what he didn't is gone.
        left = {r[0]: r[1] for r in await _exec(tid, "SELECT id, name FROM products WHERE tenant_id = :t")}
        assert {sold, bought, moved, edited, ordered, counted, on_draft, uuid.UUID(mine)} <= set(left) and untouched not in left
        assert left[edited] == "اسم من صاحب المحل"
        sales = {r[0] for r in await _exec(tid, "SELECT id FROM sales WHERE tenant_id = :t")}
        assert {credit_sale, returned} <= sales and {r[0] for r in own_sales} <= sales
        assert own_sales == await _exec(tid, "SELECT id, net_total, status::text FROM sales WHERE tenant_id = :t AND id = ANY(:i) ORDER BY id",
                                        i=[r[0] for r in own_sales])
        assert await _exec(tid, "SELECT id FROM warehouses WHERE tenant_id = :t ORDER BY code") == [(main,), (second,)]
        assert await _one(tid, "SELECT count(*) FROM suppliers WHERE tenant_id = :t") == 1

        # Stock: his own to the unit; the balance is the sum of the movements again.
        stock = await _stock(tid)
        assert {k: stock.get(k, D(0)) for k in [(uuid.UUID(mine), main), (uuid.UUID(mine), second), (bought, main), (bought, second),
                                                (sold, main), (moved, main), (moved, second), (counted, main), (ordered, main)]} == {
            (uuid.UUID(mine), main): 3, (uuid.UUID(mine), second): 2, (bought, main): 1, (bought, second): 4,
            (sold, main): 0, (moved, main): 0, (moved, second): 0, (counted, main): 5, (ordered, main): 0}
        assert not await _exec(tid, """SELECT b.product_id, b.qty, SUM(CASE WHEN m.movement_type::text = ANY(:ins) THEN m.qty ELSE -m.qty END)
            FROM stock_balances b LEFT JOIN stock_movements m USING (product_id, warehouse_id) WHERE b.tenant_id = :t
            GROUP BY b.product_id, b.warehouse_id, b.qty
            HAVING b.qty <> COALESCE(SUM(CASE WHEN m.movement_type::text = ANY(:ins) THEN m.qty ELSE -m.qty END), 0)""", ins=list(samples.IN_TYPES))
        assert await _one(tid, "SELECT avg_cost FROM products WHERE tenant_id = :t AND id = :p", p=bought) == 7

        # Cash: the safe holds what he put in it, and its statement ends on that figure. The shift is untouched.
        assert await _exec(tid, "SELECT id, balance FROM safes WHERE tenant_id = :t") == [(safe, cash_moved)]
        assert await _one(tid, "SELECT balance_after FROM safe_transactions WHERE tenant_id = :t ORDER BY created_at DESC, id LIMIT 1") == cash_moved
        assert D(plan["own_cash"]) == cash_moved
        assert await _exec(tid, "SELECT * FROM shifts WHERE tenant_id = :t") == shift_before

        # The screens still agree on what's owed: the invoice he collected on, less what he took.
        owed = D(str((await _ok(c.get("/sales/summary", headers=h)))["outstanding"]))
        assert owed == amount - 5 == await _one(tid, "SELECT SUM(balance) FROM customers WHERE tenant_id = :t")

        # Again: nothing left to do, nothing changes, and the shop goes on selling.
        assert not (await _ok(c.get("/platform/samples", headers=h)))["any"]
        assert await _ok(c.post("/platform/wipe-demo", headers=h, json={"token": plan["token"]})) == {"removed": {}, "kept": {}}
        assert await _stock(tid) == stock
        await _ok(c.post("/shifts/open", headers=h, json={"warehouse_id": str(main), "initial_amount": "0"}))
        await sell([(bought, 1)])
        assert (await _stock(tid))[(bought, main)] == 0


@pg
@pytest.mark.parametrize("sector", ["retail", "pharmacy", "plumbing", "electrical", "tiles", "paint"])
async def test_an_untouched_shop_ends_as_an_empty_one(made, sector):  # noqa: F811
    tid, h = await _new(made, plan="pro", scale="medium", demo_data=True, sector=sector)
    async with _client() as c:
        plan = await _ok(c.get("/platform/samples/plan", headers=h))
        assert plan["keep"] == {"safes": 1} and plan["remove"]["products"] == 60 and plan["remove"]["warehouses"] == 2
        await _ok(c.post("/platform/wipe-demo", headers=h, json={"token": plan["token"]}))
    empty, _ = await _new(made, sector=sector)
    tables = [r[0] for r in await _rows(tid, """SELECT DISTINCT table_name FROM information_schema.columns i JOIN pg_class k
        ON k.oid = to_regclass('public.' || quote_ident(table_name)) AND k.relkind = 'r' WHERE table_schema = 'public' AND column_name = 'tenant_id'""")]
    for table in sorted(set(tables) - {"audit_log"}):
        sql = f'SELECT count(*) FROM "{table}" WHERE tenant_id = :t'
        assert await _rows(tid, sql) == await _rows(empty, sql), table
    assert await _rows(tid, "SELECT name, balance FROM safes WHERE tenant_id = :t") == await _rows(empty, "SELECT name, balance FROM safes WHERE tenant_id = :t")


@pg
async def test_it_is_all_or_nothing_and_needs_the_settings_permission(made, monkeypatch):  # noqa: F811
    from app.activities.general.modules.finance.services import safes
    from app.platform.auth.security import create_access_token

    tid, h = await _new(made, demo_data=True)
    safe = await _one(tid, "SELECT id FROM safes WHERE tenant_id = :t")
    async with _client() as c:
        # Spent out of money that was never there: the shortfall is written as a deposit, never as a debt.
        await _ok(c.post(f"/safes/{safe}/withdraw", headers=h, json={"amount": "40"}))
        plan = await _ok(c.get("/platform/samples/plan", headers=h))
        before = {t: await _one(tid, f"SELECT count(*) FROM {t} WHERE tenant_id = :t") for t in SAMPLE_TABLES}

        async def boom(*_, **__):
            raise RuntimeError("the last step fails")
        with monkeypatch.context() as m:
            m.setattr(safes, "_post", boom)
            with pytest.raises(RuntimeError):
                await c.post("/platform/wipe-demo", headers=h, json={"token": plan["token"]})
        assert before == {t: await _one(tid, f"SELECT count(*) FROM {t} WHERE tenant_id = :t") for t in SAMPLE_TABLES}

        clerk = uuid.uuid4()
        await _exec(tid, "INSERT INTO users (id, tenant_id, username, full_name, role, is_active, password_hash) VALUES (:i, :t, :n, 'كاشير', 'cashier', true, 'x')",
                    i=clerk, n=f"clerk_{clerk.hex[:8]}")
        ch = {"Authorization": "Bearer " + create_access_token({"sub": str(clerk), "role": "cashier", "username": "x", "tid": str(tid)})}
        bar = await _ok(c.get("/platform/samples", headers=ch))
        assert bar["any"] and not bar["can_remove"]
        assert (await c.get("/platform/samples/plan", headers=ch)).status_code == 403
        assert (await c.post("/platform/wipe-demo", headers=ch, json={"token": plan["token"]})).status_code == 403

        await _ok(c.post("/platform/wipe-demo", headers=h, json={"token": plan["token"]}))
        assert await _one(tid, "SELECT balance FROM safes WHERE tenant_id = :t") == 0


@pg
async def test_every_reference_to_a_sample_record_is_looked_at():
    """A new table that points at products, customers… must count as use, or be named as a part."""
    async with AsyncSessionLocal() as db:
        for table, column in samples._COLUMN.items():
            found = {t for t, *_ in await samples._references(db, table)}
            assert not found & samples._PARTS[table]
            assert "sale_items" in found if table == "products" else True
            assert found, (table, column)
