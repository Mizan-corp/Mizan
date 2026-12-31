"""What the stock lost in the profit report (reporting/service.py): shortage, damage and goods lost on a transfer are
expenses, what a count finds over the record is other income, a shop with a ledger and one without show the same
profit, and a branch's first count of a product is its opening stock whichever way it goes."""
import uuid
from datetime import timedelta
from decimal import Decimal as D

import pytest

from app.activities.general.modules.inventory.models.stock import MovementType
from app.activities.general.modules.reporting.scope import today
from tests.test_c_stock_pur import cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_count_at_once import _open_books
from tests.test_product_counting import _account, _add, _arrive, _client, _count, _sell, _shop, _sql
from tests.test_stocktake_approval import _approve, _enter, _open
from tests.test_transfers import _decide, _receive, _send

LOSS, LOST = "عجز وتلف المخزون", "بضاعة ضاعت في النقل"


async def _profit(c, env, who="manager", ok=200, days=0, until=0, **more) -> dict:
    r = await c.get("/reports/profit", headers=env["h"][who], params={
        "from_date": str(today() - timedelta(days=days)), "to_date": str(today() - timedelta(days=until)), **more})
    assert r.status_code == ok, r.text
    return r.json()


async def _behind(c, env, line, who="manager", ok=200, **more) -> dict:
    r = await c.get("/reports/profit/stock", headers=env["h"][who], params={"line": line, "from_date": str(today()), "to_date": str(today()), **more})
    assert r.status_code == ok, r.text
    return r.json()


def _lines(p: dict) -> dict:
    """What the stock lost, and what it was found to have over the record."""
    return {**{e["opens"]: (e["amount"], e["without_cost"]) for e in p["expenses_detail"] if e["opens"]},
            **({"surplus": (p["stock_surplus"]["amount"], p["stock_surplus"]["without_cost"])} if p["stock_surplus"] else {})}


async def _damage(c, env, pid, qty, branch="a"):
    r = await c.post("/stock/movements", headers=env["h"]["manager"], json={
        "product_id": str(pid), "warehouse_id": str(env[branch]), "movement_type": "damage", "qty": qty, "note": "اتكسر"})
    assert r.status_code == 200, r.text


async def _everything(c, env) -> None:
    """All a stock can lose and gain, at a cost of 60: 1 broken and 2 short in A, 2 lost between A and B, and 3 too many in B
    of which 2 were on their way and came after. And a product B counts for the first time, once more and once less than recorded."""
    p = env["product"]
    await _count(env, c, {p: 10})  # counted before, in both: what is found from here is a loss or a gain
    await _count(env, c, {p: 20}, "b")
    await _sell(env, c, p, 1)
    await _damage(c, env, p, 1)
    await _count(env, c, {p: 6})
    t = await _receive(c, env, await _send(c, env, {p: 3}), 1)
    await _decide(c, env, t, "lost", responsible="nobody")
    late = await _send(c, env, {p: 2})
    await _count(env, c, {p: 24}, "b")
    await _receive(c, env, late, in_count=True)
    more, less = await _add(env, c, "كابل"), await _add(env, c, "سماعة")
    await _count(env, c, {more: 7}, "b")
    await _count(env, c, {less: 9})
    await _sell(env, c, less, 1, "b")  # B never counted it, and has moved it: what comes stays uncounted there
    await _receive(c, env, await _send(c, env, {less: 5}))
    assert (await _sql(env, "SELECT qty FROM stock_balances WHERE product_id = :p AND warehouse_id = :w", p=uuid.UUID(less), w=env["b"]))[0].qty == 5
    said = await _count(env, c, {less: 3}, "b")
    assert said[less]["first"]


WANT = {"loss": ("180.00", 0), "transfer_loss": ("120.00", 0), "surplus": ("60.00", 0)}


@pytest.mark.parametrize("books", [True, False])
async def test_the_profit_is_the_same_with_a_ledger_and_without(books):
    env = await _shop(accounting=books)
    if books:
        await _open_books(env)
    async with _client() as c:
        await _everything(c, env)
        p = await _profit(c, env)
        a, b = [await _profit(c, env, warehouse_id=str(env[w])) for w in ("a", "b")]
    assert p["source"] == ("ledger" if books else "operations") and _lines(p) == WANT
    # Two sales at 100 which cost 60, less 180 and 120, and 60 found: a first count is in none of it.
    assert (p["gross_profit"], p["total_expenses"], p["other_income"], p["net_profit"]) == ("80.00", "300.00", "60.00", "-160.00")
    assert _lines(a) == {k: WANT[k] for k in ("loss", "transfer_loss")} and _lines(b) == {"surplus": WANT["surplus"]}
    assert (a["net_profit"], b["net_profit"]) == ("-260.00", "100.00")
    assert {e["note"]: e["note_en"] for e in p["expenses_detail"]} == {LOSS: "Inventory shortage and damage", LOST: "Goods lost in transfer"}


async def test_books_opened_midway_count_nothing_twice():
    """Three days before the books and a day of them: each has its own losses, and together they are the whole."""
    env = await _shop()
    async with _client() as c:
        await _everything(c, env)
        for table, day in (("stock_movements", "created_at"), ("sales", "created_at")):
            await _sql(env, f"UPDATE {table} SET {day} = {day} - interval '3 days' WHERE tenant_id = :t", t=env["tenant_id"])
        await _sql(env, "UPDATE tenants SET active_modules = active_modules || CAST('[\"accounting\"]' AS jsonb) WHERE id = :t", t=env["tenant_id"])
        await _open_books(env)
        await _damage(c, env, env["product"], 1)
        before, after, whole = await _profit(c, env, days=5, until=1), await _profit(c, env), await _profit(c, env, days=5)
    assert [x["source"] for x in (before, after, whole)] == ["operations", "ledger", "operations"]
    assert _lines(before) == WANT and _lines(after) == {"loss": ("60.00", 0)} and _lines(whole) == {**WANT, "loss": ("240.00", 0)}
    assert D(before["net_profit"]) + D(after["net_profit"]) == D(whole["net_profit"]) == -220


@pytest.mark.parametrize("books", [True, False])
async def test_a_first_count_is_opening_stock_in_a_stocktake_too(books):
    """Counted on the shelf by a stocktake for the first time, less than what came: no shortage, and the books still agree."""
    env = await _shop(accounting=books)
    if books:
        await _open_books(env)
    async with _client() as c:
        new = await _add(env, c, "شنطة")
        await _sell(env, c, new, 1, "b")
        await _arrive(env, new, MovementType.purchase, 5, "b")
        was = await _account(env, "opening_equity") if books else 0
        st = await _open(c, env, warehouse_id=str(env["b"]))
        await _enter(c, env, st, {new: 3, env["product"]: 20}, who="manager")
        await _approve(c, env, st)
        assert _lines(await _profit(c, env)) == {}
        assert (await _behind(c, env, "loss"))["total"] == 0
        if books:
            assert await _account(env, "opening_equity") - was == 120 and await _account(env, "inventory_loss") == 0
        await _count(env, c, {new: 2}, "b")  # the second count is a count like any other
        assert _lines(await _profit(c, env)) == {"loss": ("60.00", 0)}


@pytest.mark.parametrize("books", [True, False])
async def test_a_loss_with_no_cost_is_said_and_not_counted_as_nothing(books):
    env = await _shop(accounting=books)
    if books:
        await _open_books(env)
    async with _client() as c:
        bare, other = [await _add(env, c, name, cost_price="0") for name in ("ميدالية", "حامل")]
        await _count(env, c, {bare: 9, other: 9})
        await _damage(c, env, bare, 2)
        await _damage(c, env, bare, 1)
        await _count(env, c, {other: 8})
        p = await _profit(c, env)
        assert _lines(p) == {"loss": ("0.00", 2)} and p["net_profit"] == "0.00"
        page = await _behind(c, env, "loss")
        assert [x["value"] for x in page["items"]] == [None] * 3 and page["total_value"] == "0.00"
        r = await c.put(f"/products/{bare}", headers=env["h"]["manager"], json={"cost_price": "10"})
        assert r.status_code == 200, r.text
        # Found the same day, so both reports have it there.
        assert _lines(await _profit(c, env)) == {"loss": ("30.00", 1)}


async def test_goods_lost_before_they_had_a_cost_go_to_the_transfers_account_when_it_is_known():
    env = await _shop(accounting=True)
    await _open_books(env)
    async with _client() as c:
        bare = await _add(env, c, "ميدالية", cost_price="0")
        await _count(env, c, {bare: 9})
        await _decide(c, env, await _receive(c, env, await _send(c, env, {bare: 5}), 3), "lost", responsible="nobody")
        assert _lines(await _profit(c, env)) == {"transfer_loss": ("0.00", 1)}
        assert (await c.put(f"/products/{bare}", headers=env["h"]["manager"], json={"cost_price": "10"})).status_code == 200
        assert _lines(await _profit(c, env)) == {"transfer_loss": ("20.00", 0)}
    assert (await _account(env, "transfer_loss"), await _account(env, "inventory_loss")) == (20, 0)


async def test_a_line_opens_the_movements_behind_it():
    env = await _shop()
    async with _client() as c:
        await _everything(c, env)
        loss, lost, over = [await _behind(c, env, x) for x in ("loss", "transfer_loss", "surplus")]
        assert [(x["kind"], D(x["qty"]), x["value"]) for x in loss["items"]] == [("adjustment_out", -2, "120.00"), ("damage", -1, "60.00")]
        assert (lost["total"], lost["total_value"], lost["items"][0]["branch"]) == (1, "120.00", loss["items"][0]["branch"])
        assert lost["items"][0]["transfer_number"] and lost["items"][0]["transfer_id"]
        assert sorted((D(x["qty"]), x["value"]) for x in over["items"]) == [(-2, "-120.00"), (3, "180.00")] and over["total_value"] == "60.00"
        assert (await _behind(c, env, "loss", page_size=1, page=2))["pages"] == 2
        assert (await _behind(c, env, "loss", warehouse_id=str(env["b"])))["total"] == 0
        await _behind(c, env, "loss", who="cashier", ok=403)
        await _behind(c, env, "everything", ok=422)
