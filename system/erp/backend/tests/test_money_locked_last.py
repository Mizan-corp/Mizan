"""A document of many lines (goods received, a count, a stocktake) holds its products and its own branch's stock, writes its lines, and
only then locks the money of what is also sold by the strip (inventory stock.lines_first, stock.settle). So the other branches sell
meanwhile, no two of them wait for each other, and quantities and costs come out as if they had been made one after the other."""
import asyncio
import json
import uuid
from decimal import Decimal as D

import pytest

from app.activities.general.modules.inventory.models.stock import MovementType
from app.activities.general.modules.inventory.schemas.stock import CountIn
from app.activities.general.modules.inventory.services import counting, stock
from app.activities.general.modules.inventory.services.small_unit import InStock
from app.activities.general.modules.purchases import service as purchases
from app.activities.general.modules.sales.services.checks import load_actor
from app.db.base import AsyncSessionLocal
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from tests import test_stocktake_approval as takes
from tests.test_count_at_once import _open_books
from tests.test_sold_in_a_smaller_unit import _call, _in, _shop, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_ready_sales_pos import _client, _sql

DOCUMENTS = ("purchase", "first cost", "count", "stocktake", "return")
BRANCH = {"cashier": "wh", "cashier2": "wh2"}


async def _shelf() -> dict:
    """Two branches, each with 60 strips of two medicines at 60 a box, 60 of something with no strips, and 60 of a medicine nobody gave
    a cost. `a` is before `b` in the order rows are locked in. The first cashier sells in the first branch, the second in the second."""
    env = await _shop("20")
    await _sql(env, "UPDATE tenants SET active_modules = CAST(:m AS jsonb) WHERE id = :t", t=env["tid"],
               m=json.dumps(["sales", "pos", "inventory", "finance", "contacts", "purchases", "accounting"]))
    clone = ("INSERT INTO products SELECT (jsonb_populate_record(NULL::products, to_jsonb(p) || CAST(:x AS jsonb))).* FROM products p WHERE p.id = :p")
    free = {"avg_cost": 0, "cost_price": 0}
    for key, more in (("second", {}), ("whole", {"small_unit": None, "per_unit": None, "small_price": None}), ("new", free)):
        env[key] = uuid.uuid4()
        await _sql(env, clone, x=json.dumps({"id": str(env[key]), "code": key, "name": key, "barcode": None, **more}), p=env["product"])
        if key != "whole":
            await _sql(env, "INSERT INTO product_values (tenant_id, product_id, value) VALUES (:t, :p, 0)", t=env["tid"], p=env[key])
    await _sql(env, "UPDATE products SET avg_cost = 60 WHERE tenant_id = :t AND id <> :n", t=env["tid"], n=env["new"])
    await _sql(env, "DELETE FROM stock_movements WHERE tenant_id = :t", t=env["tid"])
    await _sql(env, "DELETE FROM stock_balances WHERE tenant_id = :t", t=env["tid"])
    for w in ("wh", "wh2"):
        for key in ("product", "second", "whole", "new"):
            await _sql(env, "INSERT INTO stock_movements (id, tenant_id, product_id, warehouse_id, movement_type, qty, unit_cost, unit_price, created_by) "
                            "VALUES (gen_random_uuid(), :t, :p, :w, 'opening_stock', 60, :c, 0, :u)", t=env["tid"], p=env[key], w=env[w], c=0 if key == "new" else 60, u=env["manager"])
            await _sql(env, "INSERT INTO stock_balances (tenant_id, product_id, warehouse_id, qty) VALUES (:t, :p, :w, 60)", t=env["tid"], p=env[key], w=env[w])
            await _sql(env, "INSERT INTO warehouse_product_status (tenant_id, warehouse_id, product_id, status, known_since) VALUES (:t, :w, :p, 'tracked', now()) "
                            "ON CONFLICT (warehouse_id, product_id) DO UPDATE SET status = 'tracked'", t=env["tid"], w=env[w], p=env[key])
    await _sql(env, "UPDATE shifts SET warehouse_id = :w WHERE id = :s", w=env["wh2"], s=env["shift2"])
    env["a"], env["b"] = sorted((env["product"], env["second"]), key=str)
    env["supplier"] = (await _call(env, "POST", "/suppliers", 201, "manager", json={"name": "شركة الأدوية"}))["id"]
    await _open_books({"tenant_id": env["tid"], "users": env})
    return env


async def _order(env, *lines, where="wh") -> str:
    """A purchase that hasn't arrived: (product, boxes, cost of one)."""
    r = await _call(env, "POST", "/purchases", 200, "manager", json={"warehouse_id": str(env[where]), "supplier_id": env["supplier"], "items": [
        {"product_id": str(env[p]), "qty": str(q), "unit_cost": c if c is None else str(c)} for p, q, c in lines]})
    return r["id"]


async def _document(env, kind: str, where="wh", back=False):
    """A document of that kind over `a`, `b` and what has no strips, in that order or `back`: what makes it, once called."""
    order = ["b", "whole", "a"] if back else ["a", "whole", "b"]
    if kind == "return":
        po = await _order(env, *((p, 5, 60) for p in order), where=where)
        await _call(env, "POST", f"/purchases/{po}/receive", 200, "manager", json={})
        return lambda: _call(env, "POST", f"/purchases/{po}/returns", 201, "manager", json={"items": [{"product_id": str(env[p]), "qty": "1"} for p in order]})
    if kind in ("purchase", "first cost"):
        po = await _order(env, *(([("new", 2, 45)] if kind == "first cost" else []) + [(p, 5, 66) for p in order]), where=where)
        return lambda: _call(env, "POST", f"/purchases/{po}/receive", 200, "manager", json={})
    if kind == "count":
        return lambda: _call(env, "POST", "/inventory/stock/counts", 200, "manager", json={"warehouse_id": str(env[where]), "items": [{"product_id": str(env[p]), "qty": "10"} for p in order]})
    there = {"a": env[where], "h": env["h"]}
    async with _client() as c:
        st = await takes._open(c, there)
        await takes._enter(c, there, st, {env[p]: 10 for p in order}, who="manager")

    async def approve():
        async with _client() as c:
            return await takes._approve(c, there, st)
    return approve


async def _sell(env, *keys, who="cashier2") -> dict:
    """One strip of each (one piece, where there are none)."""
    return await _call(env, "POST", "/sales", 200, who, json={"warehouse_id": str(env[BRANCH[who]]), "items": [
        {"product_id": str(env[k]), "qty": "1", **({"unit_price": "72"} if k == "whole" else {"unit_price": "25", "small": True})} for k in keys]})


def _door(monkeypatch, *, held: bool):
    """The first to lock the money stops there, having it or not yet, until it is let go."""
    came, go, real = asyncio.Event(), asyncio.Event(), stock.lock_values

    async def lock_values(db, ids):
        first = not came.is_set()
        if held:
            await real(db, ids)
        if first:
            came.set()
            await go.wait()
        if not held:
            await real(db, ids)

    monkeypatch.setattr(stock, "lock_values", lock_values)
    return came, go


async def _all_adds_up(env) -> None:
    wrong = await _sql(env, "SELECT b.product_id, b.qty FROM stock_balances b WHERE b.tenant_id = :t AND b.qty <> (SELECT SUM(CASE WHEN m.movement_type::text = ANY(:ins) "
                            "THEN m.qty ELSE -m.qty END) FROM stock_movements m WHERE m.tenant_id = :t AND m.product_id = b.product_id AND m.warehouse_id = b.warehouse_id)",
                       t=env["tid"], ins=list(stock.IN_TYPES))
    assert not wrong


async def _has(env, key, where="wh") -> D:
    return (await _sql(env, "SELECT qty FROM stock_balances WHERE product_id = :p AND warehouse_id = :w", p=env[key], w=env[where]))[0].qty


async def _average(env, key) -> D:
    return (await _sql(env, "SELECT avg_cost FROM products WHERE id = :p", p=env[key]))[0].avg_cost


async def _soon(work, seconds=30):
    return await asyncio.wait_for(work, seconds)


# ── Nobody waits for the lines, and nobody waits for each other ─────────────────────────
@pytest.mark.parametrize("kind", [d for d in DOCUMENTS if d != "return"])
async def test_the_other_branches_sell_while_its_lines_are_written(monkeypatch, kind):
    env = await _shelf()
    make = await _document(env, kind)
    came, go = _door(monkeypatch, held=False)
    doc = asyncio.create_task(make())
    await _soon(came.wait())
    await _soon(_sell(env, "b", "whole", "a"), 10)  # the lines are written, or about to be, and nothing of theirs is in its way
    go.set()
    await _soon(doc)
    await _all_adds_up(env)
    assert await _has(env, "a", "wh2") == 59


@pytest.mark.parametrize("who", ["cashier", "cashier2"])
@pytest.mark.parametrize("kind", DOCUMENTS)
async def test_a_document_and_a_sale_that_has_the_money(monkeypatch, kind, who):
    """In either branch, in opposite orders: the sale has everything it needs, and the document waits for it and not the other way."""
    env = await _shelf()
    make = await _document(env, kind)
    came, go = _door(monkeypatch, held=True)
    sale = asyncio.create_task(_sell(env, "b", "whole", "a", who=who))
    await _soon(came.wait())
    doc = asyncio.create_task(make())
    await asyncio.sleep(1)
    assert not doc.done()
    go.set()
    await _soon(asyncio.gather(sale, doc))
    await _all_adds_up(env)


@pytest.mark.parametrize("kind", DOCUMENTS)
async def test_a_sale_and_a_document_that_has_the_money(monkeypatch, kind):
    env = await _shelf()
    make = await _document(env, kind)
    came, go = _door(monkeypatch, held=True)
    doc = asyncio.create_task(make())
    await _soon(came.wait())
    sales = [asyncio.create_task(_sell(env, "b", "whole", "a", who=who)) for who in BRANCH]
    await asyncio.sleep(1)
    go.set()
    await _soon(asyncio.gather(doc, *sales))
    await _all_adds_up(env)


@pytest.mark.parametrize("second", DOCUMENTS)
@pytest.mark.parametrize("first", DOCUMENTS)
async def test_two_documents_in_opposite_orders(monkeypatch, first, second):
    where = "wh" if first < second else "wh2"  # one of the two in the same branch, the other in another
    env = await _shelf()
    one, two = await _document(env, first), await _document(env, second, where, back=True)
    came, go = _door(monkeypatch, held=True)
    a = asyncio.create_task(one())
    await _soon(came.wait())
    b = asyncio.create_task(two())
    await asyncio.sleep(0.5)
    go.set()
    await _soon(asyncio.gather(a, b))
    await _all_adds_up(env)


# ── What comes out ──────────────────────────────────────────────────────────────────────
async def test_the_average_is_of_what_there_is_when_the_money_is_locked(monkeypatch):
    env = await _shelf()
    po = await _order(env, ("a", 5, 66), ("b", 5, 66))
    came, go = _door(monkeypatch, held=False)
    doc = asyncio.create_task(_call(env, "POST", f"/purchases/{po}/receive", 200, "manager", json={}))
    await _soon(came.wait())
    await _soon(_sell(env, *["a"] * 20), 10)
    go.set()
    await _soon(doc)
    assert await _average(env, "a") == ((100 * D(60) + 15 * D(66)) / 115).quantize(D("0.0001"))  # 120 strips, less 20 sold meanwhile
    assert await _average(env, "b") == ((120 * D(60) + 15 * D(66)) / 135).quantize(D("0.0001"))


@pytest.mark.parametrize("worth", ["an average", "what is listed", "below zero"])
@pytest.mark.parametrize("arrived", [
    [[("a", 5, 66), ("b", 2, 0), ("whole", 4, 50)], [("b", 1, 90), ("a", 3, "70.5")]],
    [[("a", 5, 66), ("new", 3, 45)], [("new", 1, 0)]], [[("new", 1, 0), ("b", 2, 70)], [("new", 3, 45)]],
    [[("a", 4, None), ("new", 2, None), ("whole", 3, None)], [("b", 7, "61.35"), ("a", 1, 0)]]])
async def test_it_costs_what_it_did_with_the_money_locked_first(monkeypatch, arrived, worth):
    """The same purchases and the same count after them, with the money locked before the first line, as it was: the same costs, averages and books.
    Of goods with an average, of goods worth their listed cost until these come, and of goods sold before they came."""
    async def money_first(db, product_ids):
        await stock.lock_values(db, product_ids)

    said = []
    for first in (True, False):
        env = await _shelf()
        if worth == "what is listed":
            await _sql(env, "UPDATE products SET avg_cost = 0 WHERE tenant_id = :t", t=env["tid"])
        elif worth == "below zero":
            await _sql(env, "UPDATE stock_balances SET qty = -70 WHERE tenant_id = :t AND warehouse_id = :w AND product_id <> :n", t=env["tid"], w=env["wh2"], n=env["new"])
        with monkeypatch.context() as m:
            if first:
                m.setattr(stock, "lines_first", money_first)
                m.setattr(purchases, "lines_first", money_first)
            for lines in arrived:
                await _call(env, "POST", f"/purchases/{await _order(env, *lines)}/receive", 200, "manager", json={})
            await _call(env, "POST", "/inventory/stock/counts", 200, "manager", json={"warehouse_id": str(env["wh"]), "items": [
                {"product_id": str(env[p]), "qty": q, "unit_cost": "80"} for p, q in (("a", 40), ("b", 3), ("whole", 70))]})
        name = {env[k]: k for k in ("product", "second", "whole", "new")}
        moved = await _sql(env, "SELECT product_id, movement_type::text AS kind, qty, unit_cost, COALESCE(already_sold, 0) AS sold, COALESCE(sold_cost_change, 0) AS more, COALESCE(cost_rounding, 0) AS rounding "
                                "FROM stock_movements WHERE tenant_id = :t", t=env["tid"])
        changes = await _sql(env, "SELECT product_id, qty, value_change FROM product_cost_changes WHERE tenant_id = :t", t=env["tid"])
        cost = await _sql(env, "SELECT id, avg_cost, cost_price FROM products WHERE tenant_id = :t", t=env["tid"])
        books = await _sql(env, "SELECT a.code, SUM(l.debit) AS dr, SUM(l.credit) AS cr FROM acc_lines l JOIN acc_accounts a ON a.id = l.account_id "
                                "WHERE l.tenant_id = :t GROUP BY a.code", t=env["tid"])
        # Which of the two medicines comes first in the locks' order is chance: they are told by their part in the purchase.
        part = {env["a"]: "a", env["b"]: "b", env["whole"]: "whole", env["new"]: "new"}
        assert set(part) == set(name)
        said.append((sorted((part[m.product_id], m.kind, m.qty, m.unit_cost, m.sold, m.more) for m in moved), sorted((part[c.product_id], c.qty, c.value_change) for c in changes), sorted((part[c.id], c.avg_cost, c.cost_price) for c in cost),
                     sorted((b.code, b.dr, b.cr) for b in books),
                     sorted((k, sum(m.rounding for m in moved if part[m.product_id] == k)) for k in part.values())))  # a count writes a product's once, on its last line
    for with_the_money_first, with_it_last in zip(*said, strict=True):
        assert with_the_money_first == with_it_last


@pytest.mark.parametrize("held", [60, -65])
async def test_the_end_writes_what_rounding_left_as_each_line_would(held):
    """The same goods come in, for a price that isn't quantity × cost to the piastre, for nothing and with no cost, then are counted: one product's
    money waits for the end of its document, and the other's doesn't."""
    env = await _shelf()
    await _sql(env, "UPDATE stock_balances SET qty = :q WHERE tenant_id = :t AND warehouse_id = :w", t=env["tid"], w=env["wh2"], q=held)

    async def document(s):
        pair = [env["a"], env["whole"]]
        await stock.lock_many(s, env["wh"], pair, values=False)
        later = await stock.lines_first(s, pair)
        for qty, cost, value in ((7, "14.2857", "100"), (3, "0", "0"), (11, "9.0909", "99.99"), (5, None, None)):
            for p in pair:
                await stock.apply_movement(s, product_id=p, warehouse_id=env["wh"], movement_type=MovementType.purchase, qty=InStock(qty), unit_cost=cost and D(cost),
                                           value=value and D(value), created_by=env["manager"], later=later)
        lines = [stock.Difference(p, kind, InStock(qty), cost, "جرد") for kind, qty, cost in ((MovementType.adjustment_in, 7, D("31.33")), (MovementType.adjustment_out, 9, None)) for p in pair]
        for half in (lines[:2], lines[2:]):
            await stock.apply_differences(s, env["wh"], half, created_by=env["manager"], ref_type="count", ref_id=uuid.uuid4(), later=later)
        await stock.settle(s, later, env["manager"])

    await _in(env, document)
    a, whole = [[tuple(r) for r in await _sql(env, "SELECT movement_type::text AS kind, qty, unit_cost, already_sold, sold_cost_change, COALESCE(cost_rounding, 0) AS rounding FROM stock_movements "
                                                            "WHERE product_id = :p AND warehouse_id = :w ORDER BY movement_type::text, qty, unit_cost", p=env[key], w=env["wh"])] for key in ("a", "whole")]
    assert a == whole and sum(1 for r in a if r[-1]) >= 4, a
    assert await _average(env, "a") == await _average(env, "whole")


async def test_a_count_and_a_sale_of_the_same_branch_lose_nothing():
    """Whichever is first: the count tells what differs from the balance it holds, so the sale is before it or after it."""
    for _ in range(4):
        env = await _shelf()
        count = _call(env, "POST", "/inventory/stock/counts", 200, "manager", json={"warehouse_id": str(env["wh"]), "items": [{"product_id": str(env[p]), "qty": "10"} for p in ("a", "b")]})
        said, _sale = await _soon(asyncio.gather(count, _sell(env, "b", "a", who="cashier")))
        for key in ("a", "b"):
            row = next(x for x in said["items"] if x["product_id"] == str(env[key]))
            assert D(row["before"]) in (60, 59)
            assert await _has(env, key) == (30 if D(row["before"]) == 59 else 29), row
        await _all_adds_up(env)


async def test_a_count_locks_the_money_of_what_differs_only():
    env = await _shelf()
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tid"])
        await counting.count(s, CountIn(warehouse_id=env["wh"], items=[{"product_id": env["a"], "qty": 20}, {"product_id": env["b"], "qty": 19}]),
                             await load_actor(s, env["manager"]))  # `a` is as recorded
        free = await _sql(env, "SELECT product_id FROM product_values WHERE tenant_id = :t FOR UPDATE SKIP LOCKED", t=env["tid"])
        assert {r.product_id for r in free} == {env["a"], env["new"]}
        await s.rollback()
    current_tenant_id.set(None)


async def test_goods_with_no_price_yet_go_back_and_get_one_in_strips():
    """What waits for its price is boxes on its paper and strips on the shelf, like any other line."""
    env = await _shelf()
    po = await _order(env, ("a", 5, None), ("whole", 5, None))
    await _call(env, "POST", f"/purchases/{po}/receive", 200, "manager", json={})
    assert (await _has(env, "a"), await _has(env, "whole")) == (75, 65)
    await _call(env, "POST", f"/purchases/{po}/returns", 201, "manager", json={"items": [{"product_id": str(env[p]), "qty": "2"} for p in ("a", "whole")]})
    assert (await _has(env, "a"), await _has(env, "whole")) == (69, 63)
    waiting = (await _call(env, "GET", f"/purchases/{po}", 200, "manager"))["waiting"]
    assert [D(line["qty"]) for line in waiting] == [3, 3]
    priced = await _call(env, "POST", f"/purchases/{po}/prices", 200, "manager", json={"items": [{"item_id": line["id"], "unit_cost": "66"} for line in waiting]})
    assert (D(priced["total"]), priced["waiting"]) == (396, 0)
    assert (await _has(env, "a"), await _has(env, "whole")) == (69, 63)
    await _all_adds_up(env)


async def test_a_purchase_whose_end_fails_leaves_no_line():
    """The safe hasn't what is paid: that is found after the lines and their money."""
    env = await _shelf()
    po = await _order(env, ("a", 5, 66), ("whole", 5, 66), ("b", 5, 66))

    async def everything():
        return [await _sql(env, q, t=env["tid"]) for q in (
            "SELECT id, qty, unit_cost FROM stock_movements WHERE tenant_id = :t ORDER BY id", "SELECT product_id, warehouse_id, qty FROM stock_balances WHERE tenant_id = :t ORDER BY 1, 2",
            "SELECT id, avg_cost, cost_price FROM products WHERE tenant_id = :t ORDER BY id", "SELECT id FROM purchase_receipts WHERE tenant_id = :t",
            "SELECT id FROM purchase_price_history WHERE tenant_id = :t", "SELECT status::text, amount_paid FROM purchase_orders WHERE tenant_id = :t",
            "SELECT id FROM supplier_transactions WHERE tenant_id = :t", "SELECT count(*) AS n FROM acc_entries WHERE tenant_id = :t")]

    before = await everything()
    await _call(env, "POST", f"/purchases/{po}/receive", 400, "manager", json={"pay_all": True, "safe_id": str(env["safe"])})
    assert await everything() == before
    await _call(env, "POST", f"/purchases/{po}/receive", 200, "manager", json={})
    assert await _has(env, "a") == 75
