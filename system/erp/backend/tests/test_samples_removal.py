"""Removing the sample data from a shop that has been working (framework/samples.py): the plan the
owner reads is what goes, what they used stays, and their cash and stock are kept to the unit."""
import asyncio
import os
import re
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.activities.general.modules.contacts.models.party import Customer
from app.activities.general.modules.inventory.samples import replay
from app.activities.general.modules.inventory.services.stock import IN_TYPES
from app.activities.general.modules.inventory.storefront import simple
from app.db.base import AsyncSessionLocal
from app.framework import demo, samples
from app.models.registry import load_all_models
from app.platform.tenancy import clock
from app.platform.tenancy.context import bind_tenant, current_tenant_id, install_tenancy_events
from app.framework.activation import set_active_modules
from main import app
from tests.test_empty_start import _new, _rows, made  # noqa: F401  (the fixture cleans up)

load_all_models()
install_tenancy_events()

# ── The arithmetic, with no database ─────────────────────────────────────────────────────────

A, B = "main", "second"


def _mv(kind, qty, w=A, ref=None, sale=None, at=1):
    return NS(kind=kind, qty=D(qty), warehouse_id=w, ref_id=ref, sale_id=sale, created_at=at)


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
    assert replay(moves, opening, {"demo"}, {"r1": "s1", "r9": "demo"}) == {w: D(q) for w, q in own.items()}, name


@pytest.mark.parametrize("name,opening,moves,counted,own", [
    ("the count found what the screen said", {A: 100}, [], {A: 5}, {A: 100}),
    ("it found more", {A: 100}, [_mv("adjustment_in", 5, at=5)], {A: 5}, {A: 105}),
    ("it found less", {A: 100}, [_mv("adjustment_out", 95, at=5)], {A: 5}, {A: 5}),
    ("sold before it and after it", {A: 100}, [_mv("sale", 10, ref="s1", at=2), _mv("sale", 4, ref="s2", at=7)], {A: 5}, {A: 86}),
    ("what was sold before it came back after it", {A: 100}, [_mv("sale", 10, ref="s1", at=2), _mv("return_in", 3, ref="r1", at=7)], {A: 5}, {A: 93}),
    ("one branch counted, the other not", {A: 100, B: 50}, [], {B: 5}, {A: 0, B: 50}),
    ("sample goods moved in after it", {A: 100, B: 50},
     [_mv("transfer_out", 10, ref="t", at=7), _mv("transfer_in", 10, B, ref="t", at=7)], {B: 5}, {A: 0, B: 50}),
    ("a sample sale cancelled after it", {A: 100}, [_mv("return_in", 3, ref="demo", sale="demo", at=7)], {A: 5}, {A: 100}),
])
def test_what_he_counted_is_his(name, opening, moves, counted, own):
    assert replay(moves, opening, {"demo"}, {"r1": "s1"}, counted) == {w: D(q) for w, q in own.items()}, name


# ── A shop that worked for a while ───────────────────────────────────────────────────────────

pg = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
FLAGGED = [*(t.name for t in samples.tables().values() if t.flagged), *(f for s in samples.modules().values() for f in s.flagged)]


@pytest.fixture(autouse=True)
def _the_same_samples():
    """One generator serves the whole process, so what a shop is given would depend on the tests before."""
    demo.rng.seed(20260131)


CONSENT = {"consent_version": simple.CONSENT_VERSION, "wording": simple.WORDING}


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


async def _add_modules(tid, *extra):
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as db:
        await bind_tenant(db, tid)
        active = (await db.execute(text("SELECT active_modules FROM tenants WHERE id = :t"), {"t": tid})).scalar_one()
        await set_active_modules(db, [*active, *(m for m in extra if m not in active)])
        await db.commit()


async def _stock(tid):
    return {(p, w): q for p, w, q in await _exec(tid, "SELECT product_id, warehouse_id, qty FROM stock_balances WHERE tenant_id = :t")}


async def _tenant_tables():
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as db:
        return list((await db.execute(text("""SELECT DISTINCT i.table_name::text FROM information_schema.columns i
            JOIN pg_class k ON k.oid = to_regclass('public.' || quote_ident(i.table_name)) AND k.relkind = 'r'
            WHERE i.table_schema = 'public' AND i.column_name = 'tenant_id' ORDER BY 1"""))).scalars())


async def _everything(tid):
    """Every row of the workspace, table by table, as one hash each."""
    return {t: await _rows(tid, f"SELECT count(*), md5(string_agg(x::text, '|' ORDER BY x::text)) FROM \"{t}\" x WHERE tenant_id = :t")
            for t in await _tenant_tables()}


async def _count(tid, table):
    return await _one(tid, f"SELECT count(*) FROM {table} WHERE tenant_id = :t")


async def _remove(c, h):
    """The two steps of the screen: read the plan, confirm that plan."""
    plan = await _ok(c.get("/platform/samples/plan", headers=h))
    return plan, await _ok(c.post("/platform/wipe-demo", headers=h, json={"token": plan["token"]}))


async def _balance_is_the_movements(tid):
    assert not await _exec(tid, """
        SELECT b.product_id FROM stock_balances b LEFT JOIN stock_movements m USING (product_id, warehouse_id) WHERE b.tenant_id = :t
        GROUP BY b.product_id, b.warehouse_id, b.qty
        HAVING b.qty <> COALESCE(SUM(CASE WHEN m.movement_type::text = ANY(:ins) THEN m.qty ELSE -m.qty END), 0)""", ins=list(IN_TYPES))


@pg
@pytest.mark.parametrize("ledger", [False, True], ids=["no ledger", "ledger opened on the samples"])
async def test_a_working_shop_keeps_everything_of_its_own(made, ledger):  # noqa: F811
    tid, h = await _new(made, plan="pro", scale="medium", demo_data=True)
    other, _ = await _new(made, plan="pro", scale="medium", demo_data=True)
    await _add_modules(tid, "repairs", "storefront", "purchases", *(["accounting"] if ledger else []))
    main, second, third = [r[0] for r in await _exec(tid, "SELECT id FROM warehouses WHERE tenant_id = :t ORDER BY code")]
    p = [r[0] for r in await _exec(tid, """SELECT p.id FROM products p JOIN stock_balances b ON b.product_id = p.id AND b.warehouse_id = :w
        WHERE p.tenant_id = :t AND b.qty >= 20 ORDER BY p.code LIMIT 7""", w=main)]
    sold, bought, moved, edited, ordered, counted, on_draft = p
    async with _client() as c:
        async def owed_on_both_screens():
            on_sales = D(str((await _ok(c.get("/sales/summary", headers=h)))["outstanding"]))
            on_customers = D(str((await _ok(c.get("/customers/summary", headers=h)))["total_due"]))
            assert on_sales == on_customers == await _one(tid, "SELECT SUM(balance) FROM customers WHERE tenant_id = :t")
            return on_sales

        async def books_agree():
            if ledger:
                rec = await _ok(c.get("/accounting/reconciliation", headers=h))
                assert not rec["differences"] and not rec["parties"], rec
                trial = await _ok(c.get("/accounting/trial-balance", headers=h))
                assert trial["balanced"], trial

        assert await owed_on_both_screens() > 0
        if ledger:
            await _ok(c.post("/accounting/opening", headers=h, json={}), 201)
            await books_agree()

        shift = await _ok(c.post("/shifts/open", headers=h, json={"warehouse_id": str(main), "initial_amount": "50"}))

        async def sell(items, **kw):
            return await _ok(c.post("/sales", headers=h, json={
                "warehouse_id": str(main), "sale_mode": "retail", "payment_method": "cash", **kw,
                "items": [{"product_id": str(i), "qty": str(q), "unit_price": str(await _one(tid, "SELECT retail_price FROM products WHERE id = :p AND tenant_id = :t", p=i))}
                          for i, q in items]}))

        # His own product: 6 in, 1 sold, 2 moved.
        mine = (await _ok(c.post("/products", headers=h, json={"name": "صنف المحل", "retail_price": "10", "cost_price": "6"})))["id"]
        await _ok(c.post("/stock/movements", headers=h, json={"product_id": mine, "warehouse_id": str(main), "movement_type": "opening_stock", "qty": "6"}))
        # Two of a sample product sold with it, one returned.
        s1 = await sell([(sold, 2), (mine, 1)])
        await _ok(c.post(f"/sales/{s1['id']}/partial-return", headers=h, json={"items": [{"product_id": str(sold), "qty": 1}]}))
        # A sample product bought from a sample supplier (10), sold (3), sent back (2).
        supplier = await _one(tid, "SELECT id FROM suppliers WHERE tenant_id = :t ORDER BY name LIMIT 1")
        po = (await _ok(c.post("/purchases", headers=h, json={"warehouse_id": str(main), "supplier_id": str(supplier),
                                                               "items": [{"product_id": str(bought), "qty": 10, "unit_cost": 7}]})))["id"]
        await _ok(c.post(f"/purchases/{po}/receive", headers=h, json={}))
        await sell([(bought, 3)])
        await _ok(c.post(f"/purchases/{po}/returns", headers=h, json={"items": [{"product_id": str(bought), "qty": 2}]}), 201)
        # Moved between branches: bought goods, sample goods, his own.
        for pid, qty in ((bought, 4), (moved, 5), (mine, 2)):
            await _ok(c.post("/stock/transfer", headers=h, json={"product_id": str(pid), "from_warehouse_id": str(main),
                                                                 "to_warehouse_id": str(second), "qty": str(qty)}))
        # Edited, counted on the shelf (5 left), and on a draft.
        await _ok(c.put(f"/products/{edited}", headers=h, json={"name": "اسم من صاحب المحل"}))
        on_hand = (await _stock(tid))[(counted, main)]
        await _ok(c.post("/stock/movements", headers=h, json={"product_id": str(counted), "warehouse_id": str(main),
                                                              "movement_type": "adjustment_out", "qty": str(on_hand - 5)}))
        await _ok(c.post("/sales/draft", headers=h, json={"warehouse_id": str(main), "sale_mode": "retail",
                                                          "items": [{"product_id": str(on_draft), "qty": "1", "unit_price": str(await _one(
                                                              tid, "SELECT retail_price FROM products WHERE id = :p AND tenant_id = :t", p=on_draft))}]}))
        # Money taken on a sample credit invoice; a sample sale cancelled, another returned.
        collected, buyer, amount = (await _exec(tid, """SELECT id, customer_id, net_total FROM sales WHERE tenant_id = :t AND is_demo AND is_credit
            AND status::text = 'confirmed' AND warehouse_id = :w ORDER BY invoice_number LIMIT 1""", w=main))[0]
        await _ok(c.post(f"/customers/{buyer}/payments", headers=h, json={"amount": "5", "sale_id": str(collected), "warehouse_id": str(main)}))
        cancelled, returned = [r[0] for r in await _exec(tid, """SELECT id FROM sales WHERE tenant_id = :t AND is_demo AND NOT is_credit
            AND status::text = 'confirmed' AND warehouse_id = :w ORDER BY invoice_number LIMIT 2""", w=main)]
        on_credit = await _one(tid, """SELECT id FROM sales WHERE tenant_id = :t AND is_demo AND is_credit AND status::text = 'confirmed'
            AND id <> :c ORDER BY (customer_id = :b) DESC, invoice_number LIMIT 1""", c=collected, b=buyer)
        untouched = await _one(tid, """SELECT id FROM products WHERE tenant_id = :t AND is_demo AND NOT id = ANY(:p) AND id NOT IN (
            SELECT product_id FROM sale_items WHERE sale_id = ANY(:s)) ORDER BY code LIMIT 1""", p=p, s=[collected, returned])
        await _ok(c.put(f"/sales/{cancelled}/cancel", headers=h))
        await _ok(c.put(f"/sales/{on_credit}/cancel", headers=h))
        await _ok(c.post(f"/sales/{returned}/return", headers=h))
        # A website order for two of a sample product, completed, one of them returned; a repair booked for a sample customer's phone.
        order = uuid.uuid4()
        await _exec(tid, """INSERT INTO storefront_orders (id, tenant_id, order_number, customer_name, customer_phone, delivery_type, subtotal,
                delivery_fee, total_amount, status, payment_method) VALUES (:o, :t, 'ORD-1', 'منى', '01000000000', 'pickup', 20, 0, 20, 'pending', 'cash')""", o=order)
        await _exec(tid, """INSERT INTO storefront_order_items (id, tenant_id, order_id, product_id, product_name, unit_price, quantity, total_price)
                VALUES (gen_random_uuid(), :t, :o, :p, 'صنف', 10, 2, 20)""", o=order, p=ordered)
        await _ok(c.post("/site/orders/stock-warehouse", headers=h, json={"warehouse_id": str(main)}))
        for step in ("confirmed", "completed"):
            await _ok(c.post(f"/site/orders/{order}/status", headers=h, json={"status": step}))
        on_site = await _one(tid, "SELECT id FROM sales WHERE tenant_id = :t AND order_id = :o", o=order)
        await _ok(c.post(f"/sales/{on_site}/partial-return", headers=h, json={"items": [{"product_id": str(ordered), "qty": 1}]}))
        await _ok(c.post("/repairs/tickets", headers=h, json={"customer_name": "منى", "customer_phone": "01000000000", "device_label": "لابتوب",
                                                              "fault": "شاشة"}))
        # Cash into the safe, and the shift closed.
        safe, before_cash = (await _exec(tid, "SELECT id, balance FROM safes WHERE tenant_id = :t"))[0]
        assert before_cash == 25000
        await _ok(c.post(f"/safes/{safe}/deposit", headers=h, json={"amount": "120"}))
        closed = await _ok(c.post(f"/shifts/{shift['id']}/close", headers=h, json={"closing_balance": "80", "next_day_drawer": "80"}))
        assert closed["status"] == "closed"
        cash_moved = await _one(tid, "SELECT SUM(CASE tx_type WHEN 'deposit' THEN amount ELSE -amount END) FROM safe_transactions WHERE tenant_id = :t")
        owed_before = await owed_on_both_screens()
        await books_agree()  # the two sample sales he cancelled were in the opening entry only, and each has left it
        if ledger:
            old_entries = await _exec(tid, "SELECT e.number, l.account_id, l.debit, l.credit FROM acc_entries e JOIN acc_lines l ON l.entry_id = e.id WHERE e.tenant_id = :t ORDER BY e.number, l.id")

        # What must come through without a scratch.
        own = {"sales": "SELECT * FROM sales WHERE tenant_id = :t AND NOT is_demo ORDER BY id",
               "lines": "SELECT i.* FROM sale_items i JOIN sales s ON s.id = i.sale_id WHERE s.tenant_id = :t AND NOT s.is_demo ORDER BY i.id",
               **{t: f"SELECT * FROM {t} WHERE tenant_id = :t ORDER BY id" for t in (
                   "shifts", "drawer_transactions", "purchase_orders", "purchase_order_items", "purchase_receipts", "purchase_returns",
                   "supplier_transactions", "storefront_orders", "storefront_order_items", "repair_tickets", "customer_payments")}}
        ids = {k: [r.id for r in await _exec(tid, q)] for k, q in own.items()}
        table = {"lines": "sale_items"}
        was = {k: await _exec(tid, f"SELECT * FROM {table.get(k, k)} x WHERE x.id = ANY(:i) AND CAST(:t AS uuid) IS NOT NULL ORDER BY id", i=ids[k]) for k in own}
        neighbour = await _everything(other)

        # Looking changes nothing, and says what will go.
        bar = await _ok(c.get("/platform/samples", headers=h))
        assert bar["any"] and bar["can_remove"] and bar["counts"]["products"] == 60 and "suppliers" not in bar["counts"]
        shop = await _everything(tid)
        plan = await _ok(c.get("/platform/samples/plan", headers=h))
        assert plan == await _ok(c.get("/platform/samples/plan", headers=h)) and plan["blocked"] is None
        assert plan["notes"] == {"sales": {"sales": 3, "products": 3}, "finance": {"cash": str(cash_moved)}}  # sold, bought, ordered
        assert "safes" not in plan["keep"] and not plan["empty"]
        stale = await c.post("/platform/wipe-demo", headers=h, json={"token": "old"})
        assert stale.status_code == 409 and await _ok(c.get("/platform/samples/plan", headers=h)) == plan
        assert await _everything(tid) == shop
        counted_before = {t: await _count(tid, t) for t in plan["remove"]}

        done = await _ok(c.post("/platform/wipe-demo", headers=h, json={"token": plan["token"]}))

        # The plan is what went, table by table, and nothing is a sample any more.
        assert done == {"removed": plan["remove"], "kept": plan["keep"]}
        for t, n in plan["remove"].items():
            assert counted_before[t] - await _count(tid, t) == n, t
        for t in FLAGGED:
            assert await _one(tid, f"SELECT count(*) FROM {t} WHERE tenant_id = :t AND is_demo") == 0, t
        assert await _count(tid, "sample_records") == 0
        assert await _everything(other) == neighbour

        # What he used is there; what he didn't is gone.
        left = {r[0]: r[1] for r in await _exec(tid, "SELECT id, name FROM products WHERE tenant_id = :t")}
        returned_products = {r[0] for r in await _exec(tid, "SELECT DISTINCT product_id FROM sale_items i JOIN sales s ON s.id = i.sale_id WHERE s.tenant_id = :t AND s.id = ANY(:i)", i=[collected, returned])}
        assert set(left) == {sold, bought, moved, edited, ordered, counted, on_draft, uuid.UUID(mine)} | returned_products and untouched not in left
        assert left[edited] == "اسم من صاحب المحل"
        for k in own:
            assert await _exec(tid, f"SELECT * FROM {table.get(k, k)} x WHERE x.id = ANY(:i) AND CAST(:t AS uuid) IS NOT NULL ORDER BY id", i=ids[k]) == was[k], k
        assert {r[0] for r in await _exec(tid, "SELECT id FROM sales WHERE tenant_id = :t")} == set(ids["sales"]) | {collected, returned}
        assert await _exec(tid, "SELECT id FROM warehouses WHERE tenant_id = :t ORDER BY code") == [(main,), (second,)]
        assert await _exec(tid, "SELECT id FROM suppliers WHERE tenant_id = :t") == [(supplier,)]
        assert buyer in {r[0] for r in await _exec(tid, "SELECT id FROM customers WHERE tenant_id = :t")}

        # Stock: his own to the unit, and the balance is the sum of the movements again.
        stock = {k: q for k, q in (await _stock(tid)).items() if q}
        assert stock == {(uuid.UUID(mine), main): 3, (uuid.UUID(mine), second): 2, (bought, main): 1, (bought, second): 4, (counted, main): 5}
        await _balance_is_the_movements(tid)
        assert await _one(tid, "SELECT avg_cost FROM products WHERE tenant_id = :t AND id = :p", p=bought) == 7

        # Cash: the safe holds what he put in it, and its statement ends on that figure.
        assert await _exec(tid, "SELECT id, balance FROM safes WHERE tenant_id = :t") == [(safe, cash_moved)]
        assert await _one(tid, "SELECT balance_after FROM safe_transactions WHERE tenant_id = :t ORDER BY created_at DESC, id LIMIT 1") == cash_moved

        # Both screens agree on what's owed: the invoice he collected on, less what he took.
        assert await owed_on_both_screens() == amount - 5 < owed_before
        await books_agree()
        if ledger:
            # No old entry was touched; one new entry took the sample balances out.
            now = await _exec(tid, "SELECT e.number, l.account_id, l.debit, l.credit FROM acc_entries e JOIN acc_lines l ON l.entry_id = e.id WHERE e.tenant_id = :t ORDER BY e.number, l.id")
            assert now[:len(old_entries)] == old_entries and len({r.number for r in now[len(old_entries):]}) == 1

        # Again: nothing left to do, nothing changes, and the shop goes on selling.
        after = await _everything(tid)
        assert not (await _ok(c.get("/platform/samples", headers=h)))["any"]
        assert await _ok(c.post("/platform/wipe-demo", headers=h, json={"token": plan["token"]})) == {"removed": {}, "kept": {}}
        assert await _everything(tid) == after
        await _ok(c.post("/shifts/open", headers=h, json={"warehouse_id": str(main), "initial_amount": "0"}))
        await sell([(bought, 1)])
        assert (await _stock(tid))[(bought, main)] == 0
        await books_agree()
        if ledger:  # the opening entry still opens, though most of the customers in it are gone
            first = await _one(tid, "SELECT id FROM acc_entries WHERE tenant_id = :t AND source_type = 'opening'")
            await _ok(c.get(f"/accounting/entries/{first}", headers=h))


@pg
async def test_a_closed_month_or_a_journal_entry_by_hand(made):  # noqa: F811
    """With the books open: a journal entry the owner wrote on a sample customer keeps them, and in a closed
    month nothing is removed, with a reason, until it is opened."""
    tid, h = await _new(made, demo_data=True)
    await _add_modules(tid, "accounting")
    who = await _one(tid, "SELECT id FROM customers WHERE tenant_id = :t ORDER BY balance DESC LIMIT 1")
    async with _client() as c:
        await _ok(c.post("/accounting/opening", headers=h, json={}), 201)
        accounts = {r.role: r.id for r in await _exec(tid, "SELECT role, id FROM acc_accounts WHERE tenant_id = :t AND role IS NOT NULL")}
        day = await _one(tid, "SELECT (now() AT TIME ZONE 'Africa/Cairo')::date FROM tenants WHERE id = :t")
        draft = await _ok(c.post("/accounting/drafts", headers=h, json={"date": day.isoformat(), "memo": "تسوية", "lines": [
            {"account_id": str(accounts["receivables"]), "debit": 30, "credit": 0, "party_type": "customer", "party_id": str(who)},
            {"account_id": str(accounts["other_income"]), "debit": 0, "credit": 30}]}), 201)
        await _ok(c.post(f"/accounting/drafts/{draft['id']}/post", headers=h))
        await _exec(tid, "INSERT INTO accounting_periods (id, tenant_id, month, status) VALUES (gen_random_uuid(), :t, :m, 'closed')", m=day.strftime("%Y-%m"))
        shop = await _everything(tid)
        plan = await _ok(c.get("/platform/samples/plan", headers=h))
        assert plan["blocked"] and plan["blocked_en"]
        assert (await c.post("/platform/wipe-demo", headers=h, json={"token": plan["token"]})).status_code == 409
        assert await _everything(tid) == shop
        await _exec(tid, "DELETE FROM accounting_periods WHERE tenant_id = :t")
        await _remove(c, h)
        rec = await _ok(c.get("/accounting/reconciliation", headers=h))
        assert rec["ok"] and not rec["parties"], rec
    assert await _exec(tid, "SELECT id, balance FROM customers WHERE tenant_id = :t") == [(who, 30)]


@pg
async def test_sample_goods_on_the_way_are_received_or_taken_back_first(made):  # noqa: F811
    """They would join a shelf as real goods after the samples are gone."""
    tid, h = await _new(made, plan="pro", scale="medium", demo_data=True)
    pid, source = (await _exec(tid, "SELECT product_id, warehouse_id FROM stock_balances WHERE tenant_id = :t AND qty >= 5 LIMIT 1"))[0]
    async with _client() as c:
        there = (await _ok(c.post("/stock/warehouses", headers=h, json={"code": "B2", "name": "فرع تاني", "warehouse_type": "showroom"})))["id"]
        sent = await _ok(c.post("/inventory/transfers", headers=h, json={"from_warehouse_id": str(source), "to_warehouse_id": there,
                                                                         "items": [{"product_id": str(pid), "qty": "5"}]}), 201)
        plan = await _ok(c.get("/platform/samples/plan", headers=h))
        assert sent["number"] in plan["blocked"] and sent["number"] in plan["blocked_en"]
        assert (await c.post("/platform/wipe-demo", headers=h, json={"token": plan["token"]})).status_code == 409
        await _ok(c.post(f"/inventory/transfers/{sent['id']}/take-back", headers=h, json={"version": sent["version"]}))
        await _remove(c, h)
    assert not await _exec(tid, "SELECT 1 FROM stock_balances WHERE tenant_id = :t AND qty <> 0")
    await _balance_is_the_movements(tid)


@pg
async def test_a_changed_record_stays_however_small_the_change(made):  # noqa: F811
    tid, h = await _new(made, plan="pro", scale="medium", demo_data=True)
    await _add_modules(tid, "storefront")

    async def first(table, n=1, where="true"):
        return [r[0] for r in await _exec(tid, f"SELECT id FROM {table} WHERE tenant_id = :t AND is_demo AND {where} ORDER BY id LIMIT {n}")]

    phone, limit, same = await first("customers", 3)
    supplier, wallet = (await first("suppliers"))[0], (await first("payment_wallets"))[0]
    on_site, in_offer, priced = await first("products", 3)
    branch = (await first("warehouses", 1, "code = 'WH3'"))[0]
    category = (await first("categories", 1, "NOT EXISTS (SELECT 1 FROM products p WHERE p.category_id = categories.id AND p.id = ANY(ARRAY[" +
                            ",".join(f"'{i}'::uuid" for i in (on_site, in_offer, priced)) + "]))"))[0]
    async with _client() as c:
        await _ok(c.put(f"/customers/{phone}", headers=h, json={"phone": "01099999999"}))
        await _ok(c.put(f"/customers/{limit}", headers=h, json={"credit_limit": "900"}))
        name = await _one(tid, "SELECT name FROM customers WHERE id = :i AND tenant_id = :t", i=same)
        await _ok(c.put(f"/customers/{same}", headers=h, json={"name": name}))  # saved with nothing changed
        supplier_name = await _one(tid, "SELECT name FROM suppliers WHERE id = :i AND tenant_id = :t", i=supplier)
        await _ok(c.put(f"/suppliers/{supplier}", headers=h, json={"name": supplier_name, "notes": "بيورد كل تلات"}))
        await _ok(c.put(f"/wallets/{wallet}", headers=h, json={"phone": "01012345678"}))
        await _ok(c.put(f"/categories/{category}", headers=h, json={"name": "قسم المحل"}))
        await _ok(c.put(f"/products/{priced}", headers=h, json={"retail_price": "77.5"}))
        await _ok(c.put("/site/module-settings/inventory/simple/products", headers=h, json={**CONSENT, "changes": [{"product_id": str(on_site), "on_site": True}]}))
        await _ok(c.post("/collections", headers=h, json={"name": "عرض", "retail_price": "50", "items": [{"product_id": str(in_offer), "qty": 1}]}), 201)
        clerk = uuid.uuid4()  # a cashier who works in the sample branch
        await _exec(tid, "INSERT INTO users (id, tenant_id, username, full_name, role, is_active, password_hash) VALUES (:i, :t, :n, 'كاشير', 'cashier', true, 'x')",
                    i=clerk, n=f"clerk_{clerk.hex[:8]}")
        await _exec(tid, "INSERT INTO user_warehouses (user_id, warehouse_id) SELECT :u, id FROM warehouses WHERE tenant_id = :t AND id = :w", u=clerk, w=branch)
        await _remove(c, h)

    async def left(table):
        return {r[0] for r in await _exec(tid, f"SELECT id FROM {table} WHERE tenant_id = :t")}
    assert await left("customers") == {phone, limit}
    assert await left("suppliers") == {supplier} and await left("payment_wallets") == {wallet}
    assert await left("products") == {on_site, in_offer, priced}
    assert category in await left("categories")
    assert branch in await left("warehouses")
    assert await _one(tid, "SELECT count(*) FROM user_warehouses uw JOIN warehouses w ON w.id = uw.warehouse_id WHERE w.tenant_id = :t") == 1
    assert not await _exec(tid, "SELECT 1 FROM stock_balances WHERE tenant_id = :t AND qty <> 0")
    assert await _one(tid, "SELECT SUM(balance) FROM customers WHERE tenant_id = :t") == 0


@pg
async def test_a_pharmacy_keeps_its_own_batches(made):  # noqa: F811
    """Sales take the batch that expires first, which is a sample one: after the samples go, his batch holds
    what is really on the shelf."""
    tid, h = await _new(made, demo_data=True, sector="pharmacy")
    main = await _one(tid, "SELECT id FROM warehouses WHERE tenant_id = :t")
    pid, price = (await _exec(tid, """SELECT p.id, p.retail_price FROM products p JOIN batches_lots l ON l.product_id = p.id
        WHERE p.tenant_id = :t AND l.expiry_date > :today AND NOT COALESCE((p.extra ->> 'requires_prescription')::boolean, false)
        GROUP BY p.id HAVING SUM(l.qty) > 10 ORDER BY p.code LIMIT 1""", today=clock.today()))[0]
    async with _client() as c:
        await _ok(c.post("/shifts/open", headers=h, json={"warehouse_id": str(main), "initial_amount": "0"}))
        await _ok(c.post("/stock/movements", headers=h, json={"product_id": str(pid), "warehouse_id": str(main), "movement_type": "opening_stock", "qty": "10",
                                                              "batch_number": "MINE-1", "expiry_date": "2099-01-01"}))
        await _ok(c.post("/sales", headers=h, json={"warehouse_id": str(main), "sale_mode": "retail", "payment_method": "cash",
                                                    "items": [{"product_id": str(pid), "qty": "3", "unit_price": str(price)}]}))
        plan, done = await _remove(c, h)
        assert done == {"removed": plan["remove"], "kept": plan["keep"]}
        assert await _one(tid, "SELECT qty FROM batches_lots WHERE tenant_id = :t AND batch_number = 'MINE-1'") == 7
        assert await _one(tid, "SELECT SUM(qty) FROM batches_lots WHERE tenant_id = :t") == 7 == (await _stock(tid))[(pid, main)]
        assert await _one(tid, "SELECT count(*) FROM products WHERE tenant_id = :t") == 1
        await _balance_is_the_movements(tid)
        await _ok(c.post("/sales", headers=h, json={"warehouse_id": str(main), "sale_mode": "retail", "payment_method": "cash",
                                                    "items": [{"product_id": str(pid), "qty": "7", "unit_price": str(price)}]}))


@pg
@pytest.mark.parametrize("sector", ["retail", "pharmacy"])
async def test_what_the_owner_counted_stays_and_the_rest_is_not_counted_yet(made, sector):  # noqa: F811
    """He counts three sample products (as many as the screen says, more, fewer) and sells a fourth without
    counting it. The three keep what he found, and can be sold; the fourth is «not counted yet», not zero."""
    tid, h = await _new(made, demo_data=True, sector=sector)
    main = await _one(tid, "SELECT id FROM warehouses WHERE tenant_id = :t ORDER BY code LIMIT 1")
    same, more, fewer, sold = await _exec(tid, """SELECT p.id, p.retail_price, b.qty::int AS qty FROM products p JOIN stock_balances b ON b.product_id = p.id
        WHERE p.tenant_id = :t AND b.warehouse_id = :w AND b.qty > 20 AND NOT COALESCE((p.extra ->> 'requires_prescription')::boolean, false)
          AND NOT EXISTS (SELECT 1 FROM sale_items i JOIN sales s ON s.id = i.sale_id WHERE i.product_id = p.id AND NOT s.is_demo)
        ORDER BY p.code LIMIT 4""", w=main)
    lot = {"batch_number": "MINE-1", "expiry_date": "2099-01-01"} if sector == "pharmacy" else {}

    def sale(pid, price, qty):
        return {"warehouse_id": str(main), "sale_mode": "retail", "payment_method": "cash", "items": [{"product_id": str(pid), "qty": str(qty), "unit_price": str(price)}]}
    async with _client() as c:
        await _ok(c.post("/shifts/open", headers=h, json={"warehouse_id": str(main), "initial_amount": "0"}))
        lines = [{"product_id": str(same.id), "qty": str(same.qty)}, {"product_id": str(more.id), "qty": str(more.qty + 7), **lot},
                 {"product_id": str(fewer.id), "qty": str(fewer.qty - 5)}]
        counted = await _ok(c.post("/inventory/stock/counts", headers=h, json={"warehouse_id": str(main), "items": lines}))
        assert [i["status"] for i in counted["items"]] == ["saved"] * 3
        await _ok(c.post("/sales", headers=h, json=sale(sold.id, sold.retail_price, 2)))
        plan, done = await _remove(c, h)
        assert done == {"removed": plan["remove"], "kept": plan["keep"]} and plan["keep"]["products"] == 4
        stock = await _stock(tid)
        assert [stock[p.id, main] for p in (same, more, fewer, sold)] == [same.qty, more.qty + 7, fewer.qty - 5, 0]
        await _balance_is_the_movements(tid)
        known = {r[0] for r in await _exec(tid, "SELECT product_id FROM warehouse_product_status WHERE tenant_id = :t AND warehouse_id = :w AND status = 'tracked'", w=main)}
        assert known == {same.id, more.id, fewer.id}
        assert [i["product_id"] for i in (await _ok(c.get("/inventory/stock/uncounted", headers=h, params={"warehouse_id": str(main)})))["items"]] == [str(sold.id)]
        if sector == "pharmacy":
            lots = await _exec(tid, "SELECT product_id, SUM(qty) FROM batches_lots WHERE tenant_id = :t GROUP BY 1")
            assert {k: q for k, q in lots if q} == {p.id: stock[p.id, main] for p in (same, more, fewer)}
        for p in (same, more, fewer):  # all of it can be sold
            await _ok(c.post("/sales", headers=h, json=sale(p.id, p.retail_price, int(stock[p.id, main]))))


@pg
async def test_cancelling_a_sample_sale_is_not_using_its_products(made):  # noqa: F811
    """The stock comes back on a line without a batch, which only says what the cancelled sale's movement says:
    both go. A line the owner then sets aside is theirs, and so is its product."""
    tid, h = await _new(made, demo_data=True, sector="pharmacy")
    async with _client() as c:
        for sale, in await _exec(tid, "SELECT id FROM sales WHERE tenant_id = :t AND status = 'confirmed' ORDER BY id LIMIT 6"):
            await _ok(c.put(f"/sales/{sale}/cancel", headers=h))
        lots = await _exec(tid, "SELECT id, product_id FROM batches_lots WHERE tenant_id = :t AND batch_number = '—' ORDER BY id")
        assert len(lots) > 1
        await _ok(c.post(f"/modules/batches/{lots[0].id}/status", headers=h, json={"status": "quarantined"}))
        plan, done = await _remove(c, h)
        assert done["kept"]["products"] == 1 and "sales" not in done["kept"]
    assert await _exec(tid, "SELECT id FROM products WHERE tenant_id = :t") == [(lots[0].product_id,)]
    assert await _exec(tid, "SELECT id, qty FROM batches_lots WHERE tenant_id = :t AND batch_number = '—'") == [(lots[0].id, 0)]
    await _balance_is_the_movements(tid)


# Every activity whose seed writes rows of its own (the others only name products), and the plain shop.
SEEDED = sorted({"retail", *(p.parent.name for p in (Path(samples.__file__).parents[1] / "activities").glob("*/seed.py")
                             if "async def seed(" in p.read_text(encoding="utf-8"))})


@pg
@pytest.mark.parametrize("sector", SEEDED)
async def test_every_seeder_marks_its_rows_and_they_all_go(made, sector):  # noqa: F811
    """A seeder that writes a row without `is_demo` or samples.mark fails here: such a row would be taken
    for the owner's and never removed. Afterwards the shop is what an empty one is."""
    tid, h = await _new(made, plan="pro", scale="medium", demo_data=True, sector=sector)
    empty, _ = await _new(made, plan="pro", scale="medium", sector=sector)
    tables = [t for t in await _tenant_tables() if t not in ("audit_log", "sample_records")]
    parts = {part: (t.name, by) for t in samples.tables().values() if not t.flagged for part, by in t.parts}  # marked with their record
    for t in tables:
        rows = (await _rows(tid, f'SELECT count(*) FROM "{t}" x WHERE tenant_id = :t' + (
            " AND NOT is_demo" if t in FLAGGED else
            f" AND NOT EXISTS (SELECT 1 FROM sample_records r WHERE r.tenant_id = :t AND r.table_name = '{t}' AND r.record_id = x.id::text)"
            if t in samples.tables() else
            f" AND NOT EXISTS (SELECT 1 FROM sample_records r WHERE r.tenant_id = :t AND r.table_name = '{parts[t][0]}' AND r.record_id = x.{parts[t][1]}::text)"
            if t in parts else
            " AND NOT EXISTS (SELECT 1 FROM products p WHERE p.id = x.product_id AND p.is_demo)" if t == "warehouse_product_status" else "")))[0][0]
        fresh = (await _rows(empty, f'SELECT count(*) FROM "{t}" WHERE tenant_id = :t'))[0][0]
        # The sample safe stands in for the one an empty shop is given.
        assert rows == (0 if t == "safes" else fresh), f"{sector}: {t} has rows no seeder marked"
    async with _client() as c:
        plan, done = await _remove(c, h)
    assert plan["keep"] == {} and done["removed"] == plan["remove"], sector
    for t in tables:
        sql = f'SELECT count(*) FROM "{t}" WHERE tenant_id = :t'
        assert await _rows(tid, sql) == await _rows(empty, sql), (sector, t)
    safe = "SELECT name, balance FROM safes WHERE tenant_id = :t"
    assert await _rows(tid, safe) == await _rows(empty, safe)


@pg
async def test_a_repair_shop_keeps_the_tickets_it_worked_on(made):  # noqa: F811
    """Moving, pricing, answering or billing a sample ticket makes it the shop's, with the invoice it made."""
    tid, h = await _new(made, demo_data=True, sector="electronics")
    of = {stage: str(i) for i, stage in await _exec(tid, "SELECT id, stage FROM repair_tickets WHERE tenant_id = :t")}
    async with _client() as c:
        bar = await _ok(c.get("/platform/samples", headers=h))
        assert bar["counts"]["repair_tickets"] == 6 and set(bar["records"]["repair_tickets"]) == set(of.values())
        await _ok(c.post(f"/repairs/tickets/{of['received']}/stage", headers=h, json={"stage": "diagnosis"}))
        await _ok(c.post(f"/repairs/tickets/{of['diagnosis']}/price", headers=h, json={"amount": "400"}))
        branch, = (await _exec(tid, "SELECT id FROM warehouses WHERE tenant_id = :t AND NOT is_demo"))[0]
        await _ok(c.post("/shifts/open", headers=h, json={"warehouse_id": str(branch), "initial_amount": "0"}))
        price = (await _ok(c.get(f"/repairs/tickets/{of['ready']}", headers=h)))["item"]["price"]["id"]
        sold = await _ok(c.post(f"/repairs/tickets/{of['ready']}/invoice", headers=h, json={
            "request_id": str(uuid.uuid4()), "price_id": price, "warehouse_id": str(branch), "payments": [{"method": "cash"}]}))
        plan, done = await _remove(c, h)
    assert done["kept"]["repair_tickets"] == 3 and done["removed"]["repair_tickets"] == 3
    assert {str(i) for i, in await _exec(tid, "SELECT id FROM repair_tickets WHERE tenant_id = :t")} == {of["received"], of["diagnosis"], of["ready"]}
    assert [str(i) for i, in await _exec(tid, "SELECT id FROM sales WHERE tenant_id = :t")] == [sold["bill"]["invoice"]["id"]]


@pg
async def test_nobody_is_written_to_from_a_sample(made):  # noqa: F811
    """A sample's number may be somebody's: its message can be read, there is no chat to open, and moving it queues
    nothing. The same for a sample invoice, and for a real one made out to a sample customer."""
    tid, h = await _new(made, demo_data=True, sector="electronics")
    of = {stage: str(i) for i, stage in await _exec(tid, "SELECT id, stage FROM repair_tickets WHERE tenant_id = :t")}
    async with _client() as c:
        async def says(path):
            m = await _ok(c.get(path, headers=h))
            assert m["items"] and all(i["text"] and i["text_en"] for i in m["items"]), path
            return m["whatsapp"], m["sample"]

        assert await says(f"/repairs/tickets/{of['ready']}/messages") == (None, True)
        await _ok(c.post(f"/repairs/tickets/{of['repairing']}/stage", headers=h, json={"stage": "ready"}))
        assert (await _ok(c.get("/customer-messages/waiting", headers=h)))["items"] == []
        assert not (await _ok(c.get(f"/repairs/tickets/{of['repairing']}", headers=h)))["message_waiting"]
        real = (await _ok(c.post("/repairs/tickets", headers=h, json={
            "customer_name": "منى", "customer_phone": "01000000001", "device_label": "لابتوب", "fault": "مش بيفتح"})))["item"]
        assert await says(f"/repairs/tickets/{real['id']}/messages") == ("201000000001", False)

        sample_sale, = (await _exec(tid, "SELECT id FROM sales WHERE tenant_id = :t AND is_demo LIMIT 1"))[0]
        assert await says(f"/invoices/{sample_sale}/messages") == (None, True)
        sample_customer, = (await _exec(tid, "SELECT id FROM customers WHERE tenant_id = :t AND is_demo AND phone IS NOT NULL LIMIT 1"))[0]
        await _exec(tid, "UPDATE sales SET is_demo = FALSE, customer_id = :c WHERE tenant_id = :t AND id = :i", c=sample_customer, i=sample_sale)
        assert await says(f"/invoices/{sample_sale}/messages") == (None, True)
        await _exec(tid, "UPDATE customers SET is_demo = FALSE WHERE tenant_id = :t AND id = :i", i=sample_customer)
        assert not (await says(f"/invoices/{sample_sale}/messages"))[1]


@pg
async def test_a_clinic_keeps_the_patient_it_treated(made):  # noqa: F811
    from app.activities.healthcare.modules.clinic.seed import seed_clinic_records

    tid, h = await _new(made, sector="healthcare")
    assert not (await _rows(tid, "SELECT 1 FROM sample_records WHERE tenant_id = :t"))
    real = str(uuid.uuid4())
    async with _client() as c:
        # The clinic's own «sample records» button marks them too.
        await _ok(c.post("/clinic/seed", headers=h))
        bar = await _ok(c.get("/platform/samples", headers=h))
        assert bar["any"] and bar["counts"] == {"clinic_patients": 4} and len(bar["records"]["clinic_appointments"]) == 3
        seen, booked = [r[0] for r in await _exec(tid, "SELECT id FROM clinic_patients WHERE tenant_id = :t ORDER BY patient_mrn LIMIT 2")]
        # One sample patient's allergies corrected, another given a real appointment.
        await _exec(tid, "UPDATE clinic_patients SET allergies = 'لا يوجد' WHERE tenant_id = :t AND id = :i", i=seen)
        await _exec(tid, """INSERT INTO clinic_appointments (id, tenant_id, appointment_ref, patient_id, patient_name, doctor_name, department, appointment_date, time_slot,
                queue_number, status, consultation_fee, chief_complaint, cancellation_reason, rescheduled_from, reschedule_count)
                VALUES (:i, :t, 'APT-9', :p, 'عمر', 'د. سامي', 'الباطنة', '2030-01-01', '10:00', 1, 'scheduled', 100, '', '', '', 0)""",
                    i=real, p=booked)
        plan, _ = await _remove(c, h)
    assert plan["remove"] == {"clinic_patients": 2, "clinic_appointments": 3, "clinic_inpatient_beds": 3, "clinic_invoices": 1, "clinic_insurance_claims": 1}
    assert {r[0] for r in await _exec(tid, "SELECT id FROM clinic_patients WHERE tenant_id = :t")} == {seen, booked}
    assert await _exec(tid, "SELECT id FROM clinic_appointments WHERE tenant_id = :t") == [(real,)]
    # An older install's clinic samples have no mark: they are real, whatever they look like.
    async with AsyncSessionLocal() as db:
        await bind_tenant(db, tid)
        await db.execute(text("DELETE FROM clinic_patients WHERE tenant_id = :t"), {"t": tid})
        assert await seed_clinic_records(db, tid)
        await db.execute(text("DELETE FROM sample_records WHERE tenant_id = :t"), {"t": tid})
        await db.commit()
    await _migrate_again(tid)
    async with _client() as c:
        assert not (await _ok(c.get("/platform/samples", headers=h)))["any"]
        assert (await _remove(c, h))[1] == {"removed": {}, "kept": {}}
    assert await _count(tid, "clinic_patients") == 4


SAMPLE_CATEGORY = "inventory/20261228_02_sample_products_category.sql"


def _as_the_form_saves(p, **changes):
    """What the product form sends of the filing: an empty box takes it off."""
    body = {"name": p["name"], "retail_price": p["retail_price"], "category_id": p["category_id"], "subcategory_id": p["subcategory_id"], **changes}
    return body | {f"clear_{k}": True for k in ("category", "subcategory") if not p[f"{k}_id"]}


@pg
async def test_a_sample_product_keeps_its_category_when_edited(made):  # noqa: F811
    tid, h = await _new(made, plan="pro", scale="medium", demo_data=True)
    filed = "SELECT p.id, s.category_id, s.id FROM products p JOIN subcategories s ON s.id = p.subcategory_id WHERE p.tenant_id = :t AND p.category_id = s.category_id ORDER BY p.id"
    as_made = await _exec(tid, filed)
    assert len(as_made) == await _count(tid, "products") > 3
    async with _client() as c:
        first = await _ok(c.get(f"/products/{as_made[0][0]}", headers=h))
        await _ok(c.put(f"/products/{first['id']}", headers=h, json=_as_the_form_saves(first, retail_price="77.5")))
        assert await _exec(tid, filed) == as_made

        # A shop from before: no category on its samples, nor in the record of how they were made.
        await _exec(tid, "UPDATE products SET category_id = NULL WHERE tenant_id = :t")
        await _exec(tid, """UPDATE sample_records SET state = jsonb_set(state, '{category_id}', 'null') WHERE tenant_id = :t AND table_name = 'products'""")
        for (pid, *_), price in zip(as_made[:2], ("88.5", None), strict=True):  # one with a new price, one saved as it was
            p = await _ok(c.get(f"/products/{pid}", headers=h))
            await _ok(c.put(f"/products/{pid}", headers=h, json=_as_the_form_saves(p, **({"retail_price": price} if price else {}))))
        assert await _one(tid, "SELECT count(*) FROM products WHERE tenant_id = :t AND subcategory_id IS NULL") == 2
        for _ in range(2):
            await _migrate_again(tid, SAMPLE_CATEGORY)
            assert await _exec(tid, filed) == as_made
        await _remove(c, h)
    assert await _exec(tid, "SELECT id FROM products WHERE tenant_id = :t") == [(as_made[0][0],)]  # the one he priced


async def _migrate_again(tid, migration="v185_sample_records"):
    """A migration's data steps, on this workspace alone (row-level security limits them to it)."""
    from app.db.migrations import MIGRATIONS, split_statements
    from app.framework.migrations import module_migrations

    sql = dict([*MIGRATIONS, *module_migrations()])[migration]
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tid)})
        await db.execute(text("SET LOCAL ROLE mizan_app"))
        conn = await db.connection()
        for statement in split_statements(sql):
            if re.sub(r"^(\s*--.*\n)+", "", statement).strip().startswith(("UPDATE", "INSERT")):
                await conn.exec_driver_sql(statement)
        await db.commit()


@pg
async def test_a_shop_from_before_owes_the_same_on_both_screens(made):  # noqa: F811
    """Its sample customers owed nothing (5,712 on one screen, 0 on the other), and nothing was recorded about
    how its samples were made. Whatever he collected, returned or cancelled since is counted once."""
    tid, h = await _new(made, plan="pro", scale="medium", demo_data=True)
    # As the release before left it: nothing of the samples in the balances, no sample_records.
    await _exec(tid, "UPDATE customers SET balance = 0 WHERE tenant_id = :t")
    await _exec(tid, "DELETE FROM sample_records WHERE tenant_id = :t")
    credit = await _exec(tid, """SELECT id, customer_id, net_total FROM sales WHERE tenant_id = :t AND is_demo AND is_credit AND status::text = 'confirmed'
        ORDER BY invoice_number LIMIT 3""")
    safe = await _one(tid, "SELECT id FROM safes WHERE tenant_id = :t")
    renamed = await _one(tid, "SELECT id FROM suppliers WHERE tenant_id = :t ORDER BY id LIMIT 1")
    async with _client() as c:
        await _ok(c.post(f"/customers/{credit[0].customer_id}/payments", headers=h, json={"amount": "5", "sale_id": str(credit[0].id), "safe_id": str(safe)}))
        await _ok(c.put(f"/sales/{credit[1].id}/cancel", headers=h))
        await _ok(c.post(f"/sales/{credit[2].id}/return", headers=h))
        await _ok(c.put(f"/suppliers/{renamed}", headers=h, json={"name": "مورد المحل"}))

        await _migrate_again(tid)
        on_sales = D(str((await _ok(c.get("/sales/summary", headers=h)))["outstanding"]))
        assert on_sales > 0 and on_sales == await _one(tid, "SELECT SUM(balance) FROM customers WHERE tenant_id = :t")
        for cid in {r.customer_id for r in credit}:  # and each customer's own statement
            account = await _ok(c.get(f"/customers/{cid}/account", headers=h))
            assert account["balance_due"] == account["balance"]
        await _remove(c, h)
        assert D(str((await _ok(c.get("/sales/summary", headers=h)))["outstanding"])) == credit[0].net_total - 5
    assert await _one(tid, "SELECT SUM(balance) FROM customers WHERE tenant_id = :t") == credit[0].net_total - 5
    assert await _exec(tid, "SELECT id FROM suppliers WHERE tenant_id = :t") == [(renamed,)]
    assert await _one(tid, "SELECT balance FROM safes WHERE tenant_id = :t") == 5


@pg
async def test_a_shop_on_1_0_3_keeps_the_samples_it_made_its_own(made):  # noqa: F811
    """On a shop's own computer that version recorded nothing about how its samples were made, so the ones the
    shop had edited would be removed with the rest."""
    tid, h = await _new(made, plan="pro", scale="medium", demo_data=True)

    async def listed():
        return {(t, i): state for t, i, state in await _exec(tid, "SELECT table_name, record_id, state FROM sample_records WHERE tenant_id = :t")}

    # As that version made them: its sample categories had no English name.
    for table in ("categories", "subcategories"):
        await _exec(tid, f"UPDATE {table} SET name_en = NULL WHERE tenant_id = :t AND is_demo")
        await _exec(tid, f"UPDATE sample_records SET state = state || '{{\"name_en\": null}}'::jsonb WHERE tenant_id = :t AND table_name = '{table}'")
    as_made = await listed()
    await _exec(tid, "DELETE FROM sample_records WHERE tenant_id = :t")
    mine = {table: str(await _one(tid, f"SELECT id FROM {table} WHERE tenant_id = :t AND is_demo ORDER BY id LIMIT 1"))
            for table in ("products", "customers", "suppliers", "payment_wallets")}
    async with _client() as c:
        await _ok(c.put(f"/products/{mine['products']}", headers=h, json={"retail_price": "77.5"}))
        await _ok(c.put(f"/customers/{mine['customers']}", headers=h, json={"credit_limit": "900"}))
        await _ok(c.put(f"/suppliers/{mine['suppliers']}", headers=h, json={"name": "مورد المحل"}))
        await _ok(c.put(f"/wallets/{mine['payment_wallets']}", headers=h, json={"phone": "01012345678"}))
        for module in ("inventory", "contacts", "finance"):
            await _migrate_again(tid, f"{module}/20261229_01_samples_never_listed.sql")
        now, edited = await listed(), set(mine.items())
        assert {k for k, state in now.items() if state is None} == edited
        assert {k: s for k, s in now.items() if k not in edited} == {k: s for k, s in as_made.items() if k not in edited}
        await _remove(c, h)
    for table, kept in mine.items():
        assert [str(r[0]) for r in await _exec(tid, f"SELECT id FROM {table} WHERE tenant_id = :t")] == [kept], table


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
        before = await _everything(tid)

        async def boom(*_, **__):
            raise RuntimeError("the last step fails")
        with monkeypatch.context() as m:
            m.setattr(safes, "_post", boom)
            with pytest.raises(RuntimeError):
                await c.post("/platform/wipe-demo", headers=h, json={"token": plan["token"]})
        assert await _everything(tid) == before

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
    # One branch is left, and the cashier who had none works there (auth/services/branches.py).
    assert await _exec(tid, "SELECT uw.warehouse_id FROM user_warehouses uw WHERE uw.user_id = :c AND CAST(:t AS uuid) IS NOT NULL", c=clerk) == \
        await _exec(tid, "SELECT id FROM warehouses WHERE tenant_id = :t")


@pg
async def test_a_sale_made_while_it_runs_waits_or_is_seen(made):  # noqa: F811
    """The till sells a sample product as the owner confirms: either the sale is in, and the plan he read is
    refused, or the samples are gone and the sale is refused. Never a sale whose product was deleted."""
    tid, h = await _new(made, demo_data=True)
    main = await _one(tid, "SELECT id FROM warehouses WHERE tenant_id = :t")
    pid, price = (await _exec(tid, "SELECT p.id, p.retail_price FROM products p JOIN stock_balances b ON b.product_id = p.id WHERE p.tenant_id = :t AND b.qty > 5 LIMIT 1"))[0]
    async with _client() as c:
        await _ok(c.post("/shifts/open", headers=h, json={"warehouse_id": str(main), "initial_amount": "0"}))
        plan = await _ok(c.get("/platform/samples/plan", headers=h))
        body = {"warehouse_id": str(main), "sale_mode": "retail", "payment_method": "cash", "items": [{"product_id": str(pid), "qty": "1", "unit_price": str(price)}]}
        sale, wipe = await asyncio.gather(c.post("/sales", headers=h, json=body), c.post("/platform/wipe-demo", headers=h, json={"token": plan["token"]}))
        assert (sale.status_code, wipe.status_code) == (200, 409) or (400 <= sale.status_code < 500 and wipe.status_code == 200), (sale.text, wipe.text)
        await _remove(c, h)
    assert await _one(tid, "SELECT count(*) FROM products WHERE tenant_id = :t") == await _one(tid, "SELECT count(*) FROM sales WHERE tenant_id = :t")
    await _balance_is_the_movements(tid)


@pg
async def test_a_till_halfway_through_a_sale_is_never_stopped(made, monkeypatch):  # noqa: F811
    """A sale holds the shelf it sells from before it writes anything, and the removal holds the workspace: were
    each to wait for the other, the database would stop one of them. The removal lets go and waits its turn."""
    tid, h = await _new(made, demo_data=True)
    async with _client() as c:
        plan = await _ok(c.get("/platform/samples/plan", headers=h))
        current_tenant_id.set(None)
        async with AsyncSessionLocal() as till:
            await bind_tenant(till, tid)
            await till.execute(text("SELECT qty FROM stock_balances WHERE tenant_id = :t FOR UPDATE"), {"t": tid})
            wipe = asyncio.create_task(c.post("/platform/wipe-demo", headers=h, json={"token": plan["token"]}))
            await asyncio.sleep(1.5)
            assert not wipe.done()
            with monkeypatch.context() as m:  # it doesn't wait for ever either: refused, with nothing changed
                m.setattr(samples, "_TRIES", 2)
                rows = await _everything(tid)
                assert (await c.post("/platform/wipe-demo", headers=h, json={"token": plan["token"]})).status_code == 423
                assert await _everything(tid) == rows
            till.add(Customer(tenant_id=tid, name="عميل المحل"))
            await till.commit()
        assert (await wipe).status_code == 200, (await wipe).text
    assert await _exec(tid, "SELECT name FROM customers WHERE tenant_id = :t") == [("عميل المحل",)]


@pg
async def test_samples_are_not_the_shops_numbers(made):  # noqa: F811
    """The plan's counts, the nightly digest and the low-stock alerts are about the shop's own records. A sample branch counts from
    the day the shop works in it, since from then on it stays."""
    from app.activities.general.modules.inventory.services.stock import count_low_stock
    from app.activities.general.modules.reporting.service import workspace_day_sales
    from app.platform.billing.services.plan_gating import get_tenant_limits_and_usage
    from app.platform.tenancy.clock import local_date

    tid, h = await _new(made, plan="pro", scale="medium", demo_data=True)

    async def usage():
        current_tenant_id.set(None)
        async with AsyncSessionLocal() as db:  # as the owner panel and the nightly job read them: no workspace bound
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            used = (await get_tenant_limits_and_usage(db, tid))["usage"]
            today = local_date(datetime.now(UTC))
            days = [await workspace_day_sales(db, tid, today - timedelta(days=d)) for d in range(15)]
            return {**used, "invoices": sum(d["invoice_count"] for d in days),
                    "low": await count_low_stock(db, tid, samples=False), "low_shown": await count_low_stock(db, tid)}

    await _exec(tid, "UPDATE products SET reorder_point = 100000 WHERE tenant_id = :t AND code = 'P0001'")
    before = await usage()
    assert (before["current_branches"], before["current_monthly_sales"], before["storage_mb"]) == (1, 0, 50)
    assert (before["invoices"], before["low"]) == (0, 0)
    async with _client() as c:
        await _ok(c.post("/notifications/generate-system-alerts", headers=h))
        assert before["low_shown"] > 0 and await _exec(tid, "SELECT body FROM notifications WHERE tenant_id = :t AND type = 'low_stock'") == []
        second = await _one(tid, "SELECT id FROM warehouses WHERE tenant_id = :t AND code = 'WH2'")
        await _ok(c.post("/shifts/open", headers=h, json={"warehouse_id": str(second), "initial_amount": "0"}))
        mine = (await _ok(c.post("/products", headers=h, json={"name": "صنف المحل", "retail_price": "10", "cost_price": "6", "reorder_point": 9})))["id"]
        await _ok(c.post("/stock/movements", headers=h, json={"product_id": mine, "warehouse_id": str(second), "movement_type": "opening_stock", "qty": "6"}))
        await _ok(c.post("/sales", headers=h, json={"warehouse_id": str(second), "sale_mode": "retail", "payment_method": "cash",
                                                    "items": [{"product_id": mine, "qty": "1", "unit_price": "10"}]}))
        await _ok(c.post("/notifications/generate-system-alerts", headers=h))
    alerts = await _exec(tid, "SELECT body FROM notifications WHERE tenant_id = :t AND type = 'low_stock'")
    assert len(alerts) == 1 and "صنف المحل" in alerts[0][0], alerts
    after = await usage()
    assert (after["current_branches"], after["current_monthly_sales"], after["storage_mb"]) == (2, 1, 50.5)
    assert (after["invoices"], after["low"]) == (1, 1) and after["low_shown"] == before["low_shown"] + 1


@pg
async def test_every_reference_to_a_sample_record_is_looked_at():
    """A new table that points at products, customers… counts as use unless a module says otherwise, and
    records go before what they point at."""
    async with AsyncSessionLocal() as db:
        refs = await samples.references(db)
        declared = {name for t in samples.tables().values() for name in (t.name, *(part for part, _ in t.parts))}
        declared |= {name for s in samples.modules().values() for name in (*s.flagged, *s.passive, *(p[0] for p in s.pointers))}
        missing = declared - set((await db.execute(text("SELECT tablename::text FROM pg_tables WHERE schemaname = 'public'"))).scalars())
    assert not missing, "a module's samples.py names a table that is not in the database"
    found = {table: {name for name, *_ in columns} for table, columns in refs.items()}
    order = samples.in_order(refs)
    for later, earlier in (("clinic_patients", "clinic_invoices"), ("clinic_invoices", "clinic_insurance_claims"), ("products", "sales"),
                           ("products", "batches_lots"), ("categories", "subcategories"), ("subcategories", "products"), ("warehouses", "sales")):
        assert order.index(earlier) < order.index(later), order
    assert {"sale_items", "purchase_order_items", "storefront_order_items", "collection_items"} <= found["products"]
    assert {"user_warehouses", "users", "shifts"} <= found["warehouses"]
