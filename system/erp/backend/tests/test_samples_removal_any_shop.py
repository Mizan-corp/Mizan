"""Removing the sample data from shops nobody arranged: each seed is another activity, other sample data and
another stretch of work through the API, on sample and own records alike. Only what must hold for every
shop is checked, from the rows themselves and not with the removal's own rules:
- no row the shop made is gone or changed, and none names a record that is gone;
- stock is the sum of its movements, the safe the sum of its statement, and a customer's account differs
  from their open invoices by what it did before (money taken without naming an invoice), and no more;
- the books balance and agree with the screens;
- nothing is a sample any more, and the workspace next door is untouched.
SAMPLE_SEEDS=1-40 runs more of them."""
import collections
import json
import os
import random
import re
import uuid
from decimal import Decimal as D

import pytest
from sqlalchemy import text

from app.db.base import AsyncSessionLocal
from app.framework import demo
from app.platform.tenancy.context import current_tenant_id
from tests.test_empty_start import _new, made  # noqa: F401  (the fixture cleans up)
from tests.test_samples_removal import _add_modules, _client, _everything, _exec, _ok, _one, _tenant_tables

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
_LO, _, _HI = os.environ.get("SAMPLE_SEEDS", "1-3").partition("-")
SEEDS = range(int(_LO), int(_HI or _LO) + 1)
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
DONE: dict = collections.defaultdict(collections.Counter)  # what was tried -> the answers

# What the removal may write on a row that stays: the figures the sample goods and money were part of.
SETTLED = {"stock_balances": {"qty", "updated_at"}, "safe_transactions": {"balance_after"}, "batches_lots": {"qty", "updated_at"},
           "safes": {"balance", "updated_at"}, "customers": {"balance", "updated_at"}, "products": {"avg_cost", "updated_at", "stock_status"},
           "warehouse_product_status": {"status", "known_since"},  # counted there only if the shop did it
           "doc_counters": {"last_value", "updated_at"}}  # the number of the ledger's one new entry
# Rows it may add: the shortfalls, the counted goods of a sample batch and the ledger's entry, for the owner to see.
ADDED = {"stock_movements", "stock_balances", "batches_lots", "safe_transactions", "acc_entries", "acc_lines", "audit_log"}
SHELVES = ("stock_balances", "warehouse_product_status", "batches_lots")
# Rows that only repeat or log records, and may name one that is gone.
LOGS = {"audit_log", "acc_entries", "acc_lines", "notifications", "sample_records"}


async def _snapshot(tid) -> dict[str, dict[str, dict]]:
    """Every row of the workspace, by table."""
    out = {}
    current_tenant_id.set(None)
    tables = await _tenant_tables()
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        for t in tables:
            rows = [r for r in (await db.execute(text(f'SELECT to_jsonb(x) FROM "{t}" x WHERE tenant_id = :t'), {"t": tid})).scalars()]
            if rows:
                out[t] = {str(r.get("id") or json.dumps(r, sort_keys=True)) if t not in ("stock_balances", "warehouse_product_status") else f"{r['product_id']}/{r['warehouse_id']}": r for r in rows}
        out["user_warehouses"] = {json.dumps(r, sort_keys=True): r for r in (await db.execute(text(
            "SELECT to_jsonb(x) FROM user_warehouses x JOIN users u ON u.id = x.user_id WHERE u.tenant_id = :t"), {"t": tid})).scalars()}
    return out


async def _work(c, h, tid, rnd, steps):
    """The shop at work: `steps` things people do, picked at random, on sample and own records alike. Some
    are refused, as they would be on the screen (no stock left, already returned): that is fine too."""
    async def ids(sql, **p):
        return [r[0] for r in await _exec(tid, sql, **p)]

    branches = await ids("SELECT id FROM warehouses WHERE tenant_id = :t ORDER BY code")
    safe = await _one(tid, "SELECT id FROM safes WHERE tenant_id = :t")
    main = str(branches[0])
    await _ok(c.post("/shifts/open", headers=h, json={"warehouse_id": main, "initial_amount": "50"}))

    async def product():
        """Mostly a few of them, so that several things happen to one."""
        rows = await _exec(tid, "SELECT id, retail_price FROM products WHERE tenant_id = :t AND is_active ORDER BY code NULLS LAST, id")
        r = rows[min(int(rnd.expovariate(0.25)), len(rows) - 1)]
        return str(r.id), str(r.retail_price)

    async def any_of(table, where="true"):
        found = await ids(f"SELECT id FROM {table} WHERE tenant_id = :t AND {where} ORDER BY id")
        return str(rnd.choice(found)) if found else str(uuid.uuid4())

    async def new_product():
        p = await c.post("/products", headers=h, json={"name": f"صنف المحل {rnd.random():.6f}", "retail_price": "10", "cost_price": "6"})
        await c.post("/stock/movements", headers=h, json={"product_id": p.json()["id"], "warehouse_id": main, "movement_type": "opening_stock", "qty": str(rnd.randint(1, 30))})
        return p

    async def sell():
        lines = {}
        for _ in range(rnd.randint(1, 3)):
            pid, price = await product()
            lines[pid] = {"product_id": pid, "qty": str(rnd.randint(1, 12)), "unit_price": price}
        how = rnd.choice(("cash", "cash", "credit", "wallet"))
        body = {"warehouse_id": main, "sale_mode": "retail", "payment_method": how, "items": list(lines.values())}
        if how == "credit" or rnd.random() < 0.3:
            body["customer_id"] = await any_of("customers", "is_active")
        if how == "credit":
            body["is_credit"] = True
        if how == "wallet":
            body["wallet_id"] = await any_of("payment_wallets", "is_active")
        return await c.post("/sales", headers=h, json=body)

    async def buy():
        pid, _ = await product()
        po = await c.post("/purchases", headers=h, json={"warehouse_id": main, "supplier_id": await any_of("suppliers", "is_active"),
                                                         "items": [{"product_id": pid, "qty": rnd.randint(1, 20), "unit_cost": rnd.randint(2, 40)}]})
        if po.status_code == 200 and rnd.random() < 0.85:
            await c.post(f"/purchases/{po.json()['id']}/receive", headers=h, json={})
        return po

    async def send_back():
        rows = await _exec(tid, "SELECT o.id, i.product_id FROM purchase_orders o JOIN purchase_order_items i ON i.po_id = o.id WHERE o.tenant_id = :t ORDER BY o.id")
        if not rows:
            return None
        r = rnd.choice(rows)
        return await c.post(f"/purchases/{r.id}/returns", headers=h, json={"items": [{"product_id": str(r.product_id), "qty": 1}]})

    async def return_part():
        rows = await _exec(tid, "SELECT s.id, i.product_id FROM sales s JOIN sale_items i ON i.sale_id = s.id WHERE s.tenant_id = :t AND s.return_of IS NULL AND NOT s.is_demo ORDER BY s.id")
        if not rows:
            return None
        r = rnd.choice(rows)
        return await c.post(f"/sales/{r.id}/partial-return", headers=h, json={"items": [{"product_id": str(r.product_id), "qty": 1}]})

    async def transfer():
        a, b = rnd.sample(branches, 2) if len(branches) > 1 else (branches[0], branches[0])
        return await c.post("/inventory/transfers", headers=h, json={"from_warehouse_id": str(a), "to_warehouse_id": str(b), "arrived": True,
                                                                         "items": [{"product_id": (await product())[0], "qty": str(rnd.randint(1, 15))}]})

    async def adjust():
        return await c.post("/stock/movements", headers=h, json={"product_id": (await product())[0], "warehouse_id": str(rnd.choice(branches)),
                                                                 "movement_type": rnd.choice(("adjustment_in", "adjustment_out")), "qty": str(rnd.randint(1, 40))})

    async def count():
        """What is really on the shelf, whatever the screen says: often the very same number."""
        pid, w = (await product())[0], rnd.choice(branches)
        said = await _one(tid, "SELECT qty FROM stock_balances WHERE tenant_id = :t AND product_id = :p AND warehouse_id = :w", p=uuid.UUID(pid), w=w) or 0
        return await c.post("/inventory/stock/counts", headers=h, json={"warehouse_id": str(w), "items": [
            {"product_id": pid, "qty": str(max(0, int(said) + rnd.choice((0, 0, -4, 3, 60))))}]})

    async def draft():
        pid, price = await product()
        return await c.post("/sales/draft", headers=h, json={"warehouse_id": main, "sale_mode": "retail", "items": [{"product_id": pid, "qty": "1", "unit_price": price}]})

    async def site_order():
        pid, price = await product()
        order, qty = str(uuid.uuid4()), rnd.randint(1, 3)
        total = str(D(price) * qty)
        await _exec(tid, """INSERT INTO storefront_orders (id, tenant_id, order_number, customer_name, customer_phone, delivery_type, subtotal,
            delivery_fee, total_amount, status, payment_method) VALUES (:o, :t, :n, 'منى', '01000000000', 'pickup', :a, 0, :a, 'pending', 'cash')""",
                    o=uuid.UUID(order), n="ORD-" + order[:6], a=D(total))
        await _exec(tid, """INSERT INTO storefront_order_items (id, tenant_id, order_id, product_id, product_name, unit_price, quantity, total_price)
            VALUES (gen_random_uuid(), :t, :o, :p, 'صنف', :u, :q, :a)""", o=uuid.UUID(order), p=uuid.UUID(pid), u=D(price), q=qty, a=D(total))
        await c.post("/site/orders/stock-warehouse", headers=h, json={"warehouse_id": main})
        for step in rnd.choice((["confirmed"], ["confirmed", "completed"], ["confirmed", "completed"], ["confirmed", "cancelled"])):
            r = await c.post(f"/site/orders/{order}/status", headers=h, json={"status": step, "note": "تجربة"})
        return r

    async def pay_supplier():
        return await c.post(f"/suppliers/{await any_of('suppliers', 'is_active')}/transactions", headers=h,
                            json={"amount": str(rnd.randint(1, 60)), "type": rnd.choice(("credit", "debit")), "method": "cash", "safe_id": str(safe)})

    async def collect():
        """For an invoice, or on the account without naming one."""
        rows = await _exec(tid, "SELECT id, customer_id FROM sales WHERE tenant_id = :t AND is_credit AND status = 'confirmed' AND net_total - COALESCE(returns_total, 0) > COALESCE(paid_amount, 0) ORDER BY id")
        body = {"amount": str(rnd.randint(1, 20)), "safe_id": str(safe)}
        if rows and rnd.random() < 0.6:
            r = rnd.choice(rows)
            return await c.post(f"/customers/{r.customer_id}/payments", headers=h, json={**body, "sale_id": str(r.id)})
        return await c.post(f"/customers/{await any_of('customers', 'balance > 0')}/payments", headers=h, json=body)

    async def expense():
        e = await c.post("/expenses", headers=h, json={"amount": str(rnd.randint(5, 80)), "description": "كهرباء", "warehouse_id": str(rnd.choice(branches)),
                                                       "payment_method": "cash", "safe_id": str(safe)})
        assert e.status_code != 422, e.text
        if e.status_code == 201:
            return await c.post(f"/expenses/{e.json()['id']}/approve", headers=h, json={})
        return e

    async def edit():
        kind, body = rnd.choice((("products", {"retail_price": "77.5"}), ("products", {"name": "اسم من صاحب المحل"}), ("customers", {"phone": "01099999999"}),
                                 ("customers", {"credit_limit": "900"}), ("categories", {"name": "قسم المحل"}), ("subcategories", {"name": "قسم فرعي"})))
        return await c.put(f"/{kind}/{await any_of(kind)}", headers=h, json=body)

    doing = {
        "new product": (3, new_product), "sell": (16, sell), "buy": (6, buy), "send back": (2, send_back), "return part": (5, return_part),
        "transfer": (5, transfer), "adjust": (4, adjust), "count": (5, count), "draft": (1, draft), "website order": (4, site_order), "pay supplier": (2, pay_supplier),
        "collect": (3, collect), "expense": (2, expense), "edit": (3, edit),
        "return a whole sale": (3, lambda: _later(c.post, "/sales/{}/return", any_of("sales", "return_of IS NULL AND status::text = 'confirmed'"), h)),
        "cancel a sale": (2, lambda: _later(c.put, "/sales/{}/cancel", any_of("sales", "return_of IS NULL AND status::text = 'confirmed'"), h)),
        "deposit": (2, lambda: c.post(f"/safes/{safe}/deposit", headers=h, json={"amount": str(rnd.randint(1, 500))})),
        "withdraw": (2, lambda: c.post(f"/safes/{safe}/withdraw", headers=h, json={"amount": str(rnd.randint(1, 300))})),
        "new customer": (1, lambda: c.post("/customers", headers=h, json={"name": f"عميل المحل {rnd.random():.6f}", "phone": f"010{rnd.randint(10**7, 10**8 - 1)}"})),
        "repair": (1, lambda: c.post("/repairs/tickets", headers=h, json={"customer_name": "منى", "customer_phone": "01000000000", "device_label": "لابتوب", "fault": "شاشة"})),
        "stop a product": (1, lambda: _later(c.delete, "/products/{}", any_of("products", "is_active"), h)),
    }
    names, weights = list(doing), [w for w, _ in doing.values()]
    for name in rnd.choices(names, weights, k=steps):
        answer = await doing[name][1]()
        if answer is not None:
            DONE[name][answer.status_code] += 1
            assert answer.status_code < 500, (name, answer.text)
    if rnd.random() < 0.5:
        shift = (await _ok(c.get("/shifts/current", headers=h, params={"warehouse_id": main})))["id"]
        await _ok(c.post(f"/shifts/{shift}/close", headers=h, json={"closing_balance": "10", "next_day_drawer": "10"}))


def _on_account(rows) -> dict[str, D]:
    """customer id -> what their account says beyond what their credit invoices still owe."""
    out = {k: D(str(r["balance"])) for k, r in rows.get("customers", {}).items()}
    for s in rows.get("sales", {}).values():
        if s["status"] == "confirmed" and s["is_credit"] and s["customer_id"]:
            out[s["customer_id"]] -= max(D(str(s["net_total"] or 0)) - D(str(s["returns_total"] or 0)) - D(str(s["paid_amount"] or 0)), D(0))
    return out


async def _later(method, path, rid, h):
    return await method(path.format(await rid), headers=h)


@pytest.mark.parametrize("seed", SEEDS)
async def test_any_shop_keeps_its_own(made, seed):  # noqa: F811
    rnd = random.Random(seed)
    demo.rng.seed(seed)
    sector = rnd.choice(("retail", "retail", "pharmacy", "electronics", "fashion", "dental", "healthcare"))
    kw = {"plan": "pro", "scale": rnd.choice(("small", "medium")), "demo_data": True}
    tid, h = await _new(made, sector=sector, **kw)
    other, _ = await _new(made, **{**kw, "scale": "small"})
    await _add_modules(tid, "repairs", "storefront", "purchases", *(["accounting"] if (ledger := rnd.random() < 0.6) else []))
    async with _client() as c:
        if ledger:
            await _ok(c.post("/accounting/opening", headers=h, json={}), 201)
        await _work(c, h, tid, rnd, rnd.randint(5, 45))
        before, next_door = await _snapshot(tid), await _everything(other)
        plan = await _ok(c.get("/platform/samples/plan", headers=h))
        done = await _ok(c.post("/platform/wipe-demo", headers=h, json={"token": plan["token"]}))
        after = await _snapshot(tid)

        # ── What was a sample, by what the seeders wrote on it ──
        listed = {(r["table_name"], r["record_id"]) for r in before["sample_records"].values()}
        samples = {(t, k) for t, rows in before.items() for k, r in rows.items() if r.get("is_demo") or (t, k) in listed}
        gone = {(t, k) for t, rows in before.items() for k in rows if k not in after.get(t, {})} - {("sample_records", k) for k in before["sample_records"]}
        gone_ids = {k for _, k in gone}
        gone_sales, gone_things = {k for t, k in gone if t == "sales"}, {k for t, k in gone if t in ("products", "warehouses")}

        # ── Nothing the shop made is touched ──
        for t, k in gone - samples:
            r = before[t][k]  # only the stock a cancelled sample sale put back, with its line in the batches, and the empty shelf of a sample product or branch
            r = before["stock_movements"][r["movement_id"]] if t == "batches_lot_movements" else r
            assert r.get("sale_id") in gone_sales or (t in SHELVES and {r["product_id"], r["warehouse_id"]} & gone_things), (t, before[t][k])
        for t, rows in before.items():
            for k, r in rows.items():
                if k in after.get(t, {}):
                    now = after[t][k]
                    changed = {c for c in r if r[c] != now[c]} - {"is_demo"}
                    assert not changed or ((t, k) in samples or r.get("product_id") in {i for s, i in samples if s == "products"} or t == "safe_transactions" or r.get("doc_type") == "JE") \
                        and changed <= SETTLED.get(t, set()), (t, changed, r, now)
        assert {t for t, rows in after.items() if rows.keys() - before.get(t, {}).keys()} <= ADDED | {"user_warehouses"}
        # ── and nothing that is left names a record that is gone (searched as text, whatever the column) ──
        for t, rows in after.items():
            if t not in LOGS:
                for r in rows.values():
                    assert not (dangling := set(UUID.findall(json.dumps(r))) & gone_ids), (t, dangling, r)
        # ── A sample stays only for a reason: something that is left names it, or it was changed ──
        made = {(r["table_name"], r["record_id"]): r["state"] for r in before["sample_records"].values()}
        counted = {(r["product_id"], r["warehouse_id"]): r["counted_at"] for r in before["warehouse_product_status"].values() if r["counted_at"]}
        named = {i for t, rows in after.items() if t not in LOGS and t not in SHELVES for k, r in rows.items() for i in UUID.findall(json.dumps(r)) if i != k}
        for t, k in samples - gone:
            r = before[t][k]
            if t in ("products", "customers", "suppliers", "payment_wallets", "categories", "subcategories"):
                assert k in named or k in {p for p, _ in counted} or any(r[c] != v for c, v in made[t, k].items() if c in r and c not in SETTLED.get(t, ())), (t, r)
        # ── The owner was told exactly this ──
        assert done == {"removed": plan["remove"], "kept": plan["keep"]}
        assert plan["remove"] == {t: n for t in {t for t, _ in samples} - {"sale_items", "sale_payments", "stock_balances"} if (n := sum(1 for x, _ in gone & samples if x == t))}

        # ── Balances are their movements ──
        moved: dict = collections.Counter()
        for m in after.get("stock_movements", {}).values():
            moved[f"{m['product_id']}/{m['warehouse_id']}"] += D(str(m["qty"])) * (1 if m["movement_type"] in ("opening_stock", "purchase", "return_in", "adjustment_in", "transfer_in") else -1)
        held = {k: D(str(r["qty"])) for k, r in after.get("stock_balances", {}).items()}
        assert {k: q for k, q in held.items() if q} == {k: q for k, q in moved.items() if q}
        for k, q in held.items():  # never more than was on the shelf, never less than nothing where there was something
            was = D(str(before["stock_balances"][k]["qty"])) if k in before["stock_balances"] else D(0)
            assert min(was, D(0)) <= q <= max(was, D(0)), (k, was, q)
        for (p, w), at in counted.items():  # what the shop counted, and nothing moved since, stays to the unit
            if not any(m["product_id"] == p and m["warehouse_id"] == w and m["created_at"] > at for m in before["stock_movements"].values()):
                assert held.get(f"{p}/{w}", D(0)) == D(str(before["stock_balances"].get(f"{p}/{w}", {"qty": 0})["qty"])), (p, w, at)
        for lot_key in {f"{r['product_id']}/{r['warehouse_id']}" for r in after.get("batches_lots", {}).values()}:
            assert sum(D(str(r["qty"])) for r in after["batches_lots"].values() if f"{r['product_id']}/{r['warehouse_id']}" == lot_key) <= max(held.get(lot_key, D(0)), D(0)), lot_key
        statement = after.get("safe_transactions", {}).values()
        for k, r in after["safes"].items():
            assert D(str(r["balance"])) == sum((D(str(x["amount"])) * (1 if x["tx_type"] == "deposit" else -1) for x in statement if x["safe_id"] == k), D(0)) >= 0
        # An account is its invoices less the money taken without naming one, and that money is still there.
        assert _on_account(after) == {k: v for k, v in _on_account(before).items() if k in after.get("customers", {})}
        assert all(D(str(before["customers"][k]["balance"])) == 0 or before["customers"][k]["is_demo"] for t, k in gone if t == "customers")
        due = sum((max(D(str(r["balance"])), D(0)) for r in after.get("customers", {}).values()), D(0))
        assert D(str((await _ok(c.get("/customers/summary", headers=h)))["total_due"])) == due
        if not any(_on_account(after).values()):
            assert D(str((await _ok(c.get("/sales/summary", headers=h)))["outstanding"])) == due

        # ── The books ──
        if ledger:
            assert (await _ok(c.get("/accounting/trial-balance", headers=h)))["balanced"]
            rec = await _ok(c.get("/accounting/reconciliation", headers=h))
            assert rec["ok"], rec["differences"]

        # ── Nothing is a sample any more ──
        assert not [(t, k) for t, rows in after.items() for k, r in rows.items() if r.get("is_demo")] and "sample_records" not in after
        assert not (await _ok(c.get("/platform/samples", headers=h)))["any"]
        assert await _ok(c.post("/platform/wipe-demo", headers=h, json={"token": plan["token"]})) == {"removed": {}, "kept": {}}
        assert await _snapshot(tid) == after
    assert await _everything(other) == next_door
