"""A closed month keeps the profit it was closed with. What its goods cost, found after that, counts on the day it is found, on a line of its
own, as the books have it. A month that was open then takes it on the day of the sale, as always."""
from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from app.platform.tenancy import clock
from tests import test_first_cost as first
from tests import test_site_order_ledger as site
from tests.shortage_steps import call
from tests.test_free_goods import _with
from tests.test_opening_advances import _books_on, _opened
from tests.test_price_known_later import _arrives, _price
from tests.test_ready_finance import _sql, cleanup_db_connections, pytestmark  # noqa: F401

THIS = clock.today().replace(day=1)
LAST = (THIS - timedelta(days=1)).replace(day=1)
BEFORE = (LAST - timedelta(days=1)).replace(day=1)
NEXT = (THIS + timedelta(days=32)).replace(day=1)
both = pytest.mark.parametrize("accounting", [True, False], ids=["books", "no books"])


def _month(first_day: date) -> str:
    return f"{first_day:%Y-%m}"


def _end(first_day: date) -> date:
    return (first_day + timedelta(days=32)).replace(day=1) - timedelta(days=1)


async def _shop(accounting: bool = False) -> dict:
    """A shop that sells below zero, with a product nobody wrote a cost for. Its books, if it has any, begin two months ago."""
    env = await _with(False)
    await _sql(env, "UPDATE products SET avg_cost = 0, cost_price = 0 WHERE id = :p", p=env["product_id"])
    await _sql(env, "UPDATE stock_movements SET unit_cost = 0, created_at = :at WHERE tenant_id = :t", at=clock.day_start(BEFORE), t=env["tenant_id"])
    if accounting:
        await _books_on(env)
        await _opened(env, on=BEFORE)
        await _sql(env, "UPDATE acc_accounts SET created_at = :at WHERE tenant_id = :t", at=clock.day_start(BEFORE), t=env["tenant_id"])
    return env


async def _on(env, day: date, monkeypatch, method: str, path: str, **kw) -> dict:
    """Done on that day, by the shop's clock and the database's."""
    at = clock.day_start(day) + timedelta(hours=12)
    with monkeypatch.context() as m:
        m.setattr(clock, "now", lambda: at)
        said = await call(env, method, path, **kw)
    for table in ("sales", "sale_payments", "wallet_transactions", "stock_movements"):
        await _sql(env, f"UPDATE {table} SET created_at = :at WHERE tenant_id = :t AND created_at > now() - interval '1 minute' AND created_at < now() + interval '1 minute' "
                        + ("AND cost_found_at IS NULL" if table == "stock_movements" else ""), at=at, t=env["tenant_id"])
    return said


async def _sell(env, qty, day: date, monkeypatch, branch: str = "warehouse_id") -> str:
    return (await _on(env, day, monkeypatch, "POST", "/sales", json={
        "warehouse_id": str(env[branch]), "payment_method": "wallet", "wallet_id": str(env["wallet_id"]),
        "items": [{"product_id": str(env["product_id"]), "qty": str(qty), "unit_price": "100"}]}))["id"]


async def _close(env, month: date) -> None:
    await call(env, "POST", f"/periods/{_month(month)}/close")


async def _cost(env, cost=20) -> None:
    await call(env, "PUT", f"/products/{env['product_id']}", json={"cost_price": str(cost)})


async def _profit(env, start: date, end: date | None = None, **more) -> dict:
    return await call(env, "GET", "/reports/profit", params={"from_date": str(start), "to_date": str(end or _end(start)), **more})


def _figures(p: dict) -> tuple:
    return D(p["total_cogs"]), D(p["gross_profit"]), D(p["net_profit"])


def _late(p: dict) -> dict:
    """The line of its own: {the month they were sold in: what they cost}."""
    late = p["late_cost"]
    months = {m["month"]: D(m["amount"]) for m in late["months"]} if late else {}
    assert sum(months.values()) == D(late["amount"] if late else 0)
    return months


async def _overview(env, start: date, end: date | None = None) -> dict:
    """Adds up to the whole, and each branch says what its own profit report says."""
    o = await call(env, "GET", "/admin/overview", params={"from_date": str(start), "to_date": str(end or _end(start))})
    assert sum(D(b["gross_profit"]) for b in o["branches"]) == D(o["summary"]["total_profit"])
    assert sum(D(b["uncosted_sales"]) for b in o["branches"]) == D(o["uncosted"]["sales"])
    return o


@both
@pytest.mark.parametrize("how", ["typed", "priced"])
async def test_a_closed_month_reads_what_it_was_closed_with(accounting, how, monkeypatch):
    env = await _shop(accounting)
    await _sell(env, 15, LAST, monkeypatch)
    closed = await _profit(env, LAST)
    assert _figures(closed) == (0, 1500, 1500) and closed["uncosted"]["sales"] == "1500.00"
    order = await _arrives(env, 20) if how == "priced" else None
    await _close(env, LAST)
    now = await _profit(env, THIS)
    await (_price(env, order, 20) if order else _cost(env))

    again = await _profit(env, LAST)
    assert _figures(again) == _figures(closed) and _late(again) == {}
    # It still says that much of it is sales with no cost, and asks for none: they have one by now.
    assert again["uncosted"] == {"sales": "1500.00", "products": 1, "without_cost": 0, "product_ids": []} and again["closed"]
    found = await _profit(env, THIS)
    assert [a - b for a, b in zip(_figures(found), _figures(now), strict=True)] == [300, -300, -300]
    assert _late(found) == {_month(LAST): 300} and not found["closed"]
    assert found["source"] == ("ledger" if accounting else "operations")
    both_months = await _profit(env, LAST, _end(THIS))  # their sale and their cost are both in it: nothing came from outside
    assert D(both_months["total_cogs"]) == 300 and _late(both_months) == {}
    assert D(both_months["net_profit"]) == D(again["net_profit"]) + D(found["net_profit"])
    if accounting:
        for month, profit in ((LAST, again), (THIS, found)):
            said = await call(env, "GET", "/accounting/income-statement", params={"from": str(month), "to": str(_end(month))})
            assert D(str(said["net_profit"])) == D(profit["net_profit"])


async def test_an_open_month_takes_it_on_the_day_of_the_sale(monkeypatch):
    env = await _shop()
    await _sell(env, 15, LAST, monkeypatch)
    await _cost(env)
    assert _figures(await _profit(env, LAST)) == (300, 1200, 1200)
    assert _figures(await _profit(env, THIS)) == (0, 0, 0)
    await _close(env, LAST)  # closed with it
    assert _figures(await _profit(env, LAST)) == (300, 1200, 1200) and _late(await _profit(env, THIS)) == {}


@both
async def test_two_months_closed_and_one_open(accounting, monkeypatch):
    env = await _shop(accounting)
    await _sell(env, 2, BEFORE, monkeypatch)
    await _sell(env, 3, LAST, monkeypatch)
    await _sell(env, 4, THIS, monkeypatch)
    await _close(env, LAST)
    await _cost(env)
    assert [D((await _profit(env, m))["total_cogs"]) for m in (BEFORE, LAST, THIS)] == [0, 0, 180]
    assert _late(await _profit(env, THIS)) == {_month(BEFORE): 40, _month(LAST): 60}
    # One of the two and the open one: the other's alone came from outside.
    assert _late(await _profit(env, LAST, _end(THIS))) == {_month(BEFORE): 40}


async def test_found_in_a_month_that_is_closed_after_it(monkeypatch):
    """Found in the month after, which is closed in its turn: both keep what they were closed with."""
    env = await _shop()
    await _sell(env, 5, BEFORE, monkeypatch)
    await _close(env, BEFORE)
    await _cost(env)
    await _sql(env, "UPDATE accounting_periods SET closed_at = :at WHERE tenant_id = :t", at=clock.day_start(LAST), t=env["tenant_id"])
    await _sql(env, "UPDATE stock_movements SET cost_found_at = :at WHERE tenant_id = :t AND cost_found_at IS NOT NULL",
               at=clock.day_start(LAST) + timedelta(days=3), t=env["tenant_id"])
    for _ in range(2):
        assert [D((await _profit(env, m))["total_cogs"]) for m in (BEFORE, LAST, THIS)] == [0, 100, 0]
        assert _late(await _profit(env, LAST)) == {_month(BEFORE): 100}
        if _ == 0:
            await _close(env, LAST)


async def test_found_in_a_month_closed_before_its_end(monkeypatch):
    """No closed month changes, not even the one of that day: it counts from the first day that is open."""
    env = await _shop()
    await call(env, "POST", f"/periods/{_month(THIS)}/close", status=400)  # not from the screen
    await _sell(env, 5, LAST, monkeypatch)
    await _sell(env, 1, THIS, monkeypatch)
    for month in (LAST, THIS):
        await _sql(env, "INSERT INTO accounting_periods (id, tenant_id, month, status, closed_at) VALUES (gen_random_uuid(), :t, :m, 'closed', now())",
                   t=env["tenant_id"], m=_month(month))
    await _cost(env)
    assert [D((await _profit(env, m))["total_cogs"]) for m in (LAST, THIS, NEXT)] == [0, 0, 120]
    assert _late(await _profit(env, NEXT)) == {_month(LAST): 100, _month(THIS): 20}


@both
async def test_what_came_back_is_taken_off_once(accounting, monkeypatch):
    env = await _shop(accounting)
    early, late = await _sell(env, 5, LAST, monkeypatch), await _sell(env, 5, LAST, monkeypatch)

    async def back(sale, qty, day=THIS):
        [line] = await _sql(env, "SELECT id FROM sale_items WHERE sale_id = CAST(:s AS uuid)", s=sale)
        await _on(env, day, monkeypatch, "POST", f"/sales/{sale}/partial-return", json={"items": [{"line_id": str(line.id), "qty": str(qty)}]})

    await back(early, 1, LAST)
    await back(early, 1)
    await _close(env, LAST)
    await _cost(env)
    assert D((await _profit(env, THIS))["total_cogs"]) == 200 - 20 - 20
    await back(late, 2)
    found = await _profit(env, THIS)
    assert D(found["total_cogs"]) == 200 - 20 - 20 - 40 and _late(found) == {_month(LAST): 180}
    assert D((await _profit(env, LAST))["total_cogs"]) == 0


async def test_a_month_opened_again_takes_it_back_and_is_closed_with_it(monkeypatch):
    env = await _shop()
    await _sell(env, 5, LAST, monkeypatch)
    await _close(env, LAST)
    await _cost(env)
    was = await _profit(env, LAST, _end(THIS))
    await call(env, "POST", f"/periods/{_month(LAST)}/reopen", json={"reason": "تكلفة ناقصة"})
    for _ in ("open", "closed again"):
        assert [D((await _profit(env, m))["total_cogs"]) for m in (LAST, THIS)] == [100, 0]
        assert _late(await _profit(env, THIS)) == {} and await _profit(env, LAST, _end(THIS)) == {**was, "closed": _ != "open"}
        if _ == "open":
            await _close(env, LAST)


@both
async def test_the_overview_says_the_same_by_branch_and_adds_up(accounting, monkeypatch):
    env = await _shop(accounting)
    await call(env, "POST", "/shifts/open", json={"warehouse_id": str(env["warehouse2_id"]), "initial_amount": "0"})
    await _sell(env, 5, LAST, monkeypatch)
    await _sell(env, 3, LAST, monkeypatch, "warehouse2_id")
    await _sell(env, 1, THIS, monkeypatch, "warehouse2_id")
    await _close(env, LAST)
    closed = await _overview(env, LAST)
    await _cost(env)
    assert await _overview(env, LAST) == {**closed, "uncosted": {**closed["uncosted"], "without_cost": 0, "product_ids": []},
                                          **{k: (await _overview(env, LAST))[k] for k in ("stock_per_warehouse",)},
                                          "summary": {**closed["summary"], **{k: (await _overview(env, LAST))["summary"][k] for k in ("total_stock_cost", "net_capital")}}}
    found = await _overview(env, THIS)
    cost = {str(env["warehouse_id"]): (100, 100), str(env["warehouse2_id"]): (80, 60)}  # all of it, and the part of the closed month
    for b in found["branches"]:
        alone = await _profit(env, THIS, warehouse_id=b["id"])
        assert D(alone["gross_profit"]) == D(b["gross_profit"]) and D(alone["total_cogs"]) == cost.get(b["id"], (0, 0))[0]
        assert _late(alone) == ({_month(LAST): cost[b["id"]][1]} if b["id"] in cost else {})
    assert _late(found) == _late(await _profit(env, THIS)) == {_month(LAST): 160}
    assert D(found["summary"]["total_profit"]) == D((await _profit(env, THIS))["gross_profit"]) == 100 - 180


@both
async def test_what_the_stock_lost_or_had_over_follows_the_same_rule(accounting, monkeypatch):
    env = await _shop(accounting)

    async def moves(kind, qty):
        await _on(env, LAST, monkeypatch, "POST", "/stock/movements", json={
            "product_id": str(env["product_id"]), "warehouse_id": str(env["warehouse_id"]), "movement_type": kind, "qty": str(qty), "note": "اتكسر"})

    def lines(p) -> dict:
        lost = {e["opens"]: (D(e["amount"]), e["without_cost"]) for e in p["expenses_detail"] if e["opens"]}
        over = p["stock_surplus"]
        return {**lost, **({"surplus": (D(over["amount"]), over["without_cost"])} if over else {})}

    async def behind(month) -> dict:
        return await call(env, "GET", "/reports/profit/stock", params={"line": "loss", "from_date": str(month), "to_date": str(_end(month))})

    await moves("adjustment_in", 10)
    await moves("damage", 4)
    await _close(env, LAST)
    closed, listed = await _profit(env, LAST), await behind(LAST)
    assert lines(closed) == {"loss": (0, 1), "surplus": (0, 1)}
    await _cost(env)
    assert lines(await _profit(env, LAST)) == lines(closed) and _figures(await _profit(env, LAST)) == _figures(closed)
    assert await behind(LAST) == listed and [x["value"] for x in listed["items"]] == [None]
    found = await _profit(env, THIS)
    assert lines(found) == {"loss": (80, 0), "surplus": (200, 0)} and D(found["net_profit"]) == 120 and _late(found) == {}
    now = await behind(THIS)
    [x] = now["items"]
    assert (D(now["total_value"]), D(x["value"])) == (80, 80)
    assert (x["at"][:7], x["counted_at"][:10]) in {(_month(LAST), str(clock.today())), (_month(LAST), str(clock.today() - timedelta(days=1)))}  # UTC
    assert D((await behind(LAST))["total_value"]) == 0


async def test_a_website_orders_goods_are_found_by_their_order():
    """What an order took left under the order, not under the invoice it became."""
    env = await first._shop(0)
    oid = await site._order(env["order"])
    for stage in ("confirmed", "completed"):
        await site._move(env["order"], oid, stage)
    at = clock.day_start(LAST) + timedelta(hours=12)
    for table in ("sales", "stock_movements"):
        await _sql(env, f"UPDATE {table} SET created_at = :at WHERE tenant_id = :t", at=at, t=env["tenant_id"])
    await _sql(env, "UPDATE tenants SET active_modules = active_modules - 'accounting' WHERE id = :t", t=env["tenant_id"])
    await _sql(env, "INSERT INTO accounting_periods (id, tenant_id, month, status, closed_at) VALUES (gen_random_uuid(), :t, :m, 'closed', now())",
               t=env["tenant_id"], m=_month(LAST))
    [[qty]] = await _sql(env, "SELECT i.qty FROM sale_items i JOIN sales s ON s.id = i.sale_id WHERE s.tenant_id = :t AND i.product_id = :p AND s.order_id IS NOT NULL",
                        t=env["tenant_id"], p=env["pid"])
    async def cogs(month) -> tuple:
        p = await first._call(env, "GET", f"/reports/profit?from_date={month}&to_date={_end(month)}")
        return D(p["total_cogs"]), _late(p)

    closed = await cogs(LAST)  # what else was in it had its cost
    await first._call(env, "PUT", f"/products/{env['pid']}", cost_price="20")
    assert await cogs(LAST) == closed
    assert await cogs(THIS) == (20 * qty, {_month(LAST): 20 * qty})
