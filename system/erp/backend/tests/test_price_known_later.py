"""Goods that arrive before anyone knows their price: they are worth what the product costs that day, the supplier is owed nothing yet, and the
price typed later puts right what is left of them, what was sold and what is owed, on the day it is typed. After every step the stock is worth
what the books say, and what waits for a price is an account of its own."""
from decimal import Decimal as D

import pytest

from app.platform.settings import vat
from app.platform.tenancy import clock
from tests.shortage_steps import call
from tests.test_accounting_ledger import _balances
from tests.test_bought_after_sold_below_zero import _buy, _cogs, _sell, _stock
from tests.test_free_goods import _with
from tests.test_opening_advances import _books_on, _opened
from tests.test_ready_finance import _sql, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_returns_in_a_closed_month import _close, _last_month


async def _arrives(env, qty, price=None, **more) -> str:
    """An order from «شركة الدلتا» with a price or without one, received. Its id."""
    if "supplier" not in env:
        env["supplier"] = (await call(env, "POST", "/suppliers", status=201, json={"name": "شركة الدلتا"}))["id"]
    order = (await call(env, "POST", "/purchases", json={"warehouse_id": str(env["warehouse_id"]), "supplier_id": env["supplier"],
                                                         "items": [{"product_id": str(env["product_id"]), "qty": str(qty), "unit_cost": price}]}))["id"]
    await call(env, "POST", f"/purchases/{order}/receive", json={"amount_paid": "0", **more})
    return order


async def _price(env, order, price, status: int = 200, **more) -> dict:
    [line] = (await call(env, "GET", f"/purchases/{order}"))["waiting"]
    return await call(env, "POST", f"/purchases/{order}/prices", status=status, json={"items": [{"item_id": line["id"], "unit_cost": str(price)}], **more})


async def _back(env, order, qty) -> None:
    await call(env, "POST", f"/purchases/{order}/returns", status=201, json={"items": [{"product_id": str(env["product_id"]), "qty": str(qty)}]})


async def _is(env, accounting: bool, pieces, worth, cogs, waits=0, owed=0) -> None:
    held, average = await _stock(env)
    [[balance]] = await _sql(env, "SELECT balance FROM suppliers WHERE id = :s", s=env["supplier"])
    assert (held, (held * average).quantize(D("0.01")), await _cogs(env), balance) == (pieces, worth, cogs, owed)
    assert D(str((await call(env, "GET", "/purchases/waiting-for-price"))["worth"])) == waits
    if accounting:
        books = await _balances()
        assert (books.get("inventory", 0), books.get("payables", 0)) == (worth, -owed)
        assert (await call(env, "GET", "/accounting/reconciliation", "accountant"))["ok"]


async def _without_a_cost(accounting: bool) -> dict:
    """One piece that nobody wrote a cost for."""
    env = await _with(False)
    await _sql(env, "UPDATE products SET avg_cost = 0, cost_price = 0 WHERE id = :p", p=env["product_id"])
    await _sql(env, "UPDATE stock_movements SET unit_cost = 0 WHERE tenant_id = :t AND product_id = :p", t=env["tenant_id"], p=env["product_id"])
    if accounting:
        await _books_on(env)
        await _opened(env)
    return env


both = pytest.mark.parametrize("accounting", [True, False])


@both
async def test_a_price_typed_after_some_were_sold(accounting):
    """Five are left of the ten: half of the difference is theirs, and half is the cost of those that were sold."""
    env = await _with(accounting)
    await _buy(env, 29, 60)
    order = await _arrives(env, 10)
    await _is(env, accounting, 40, 2400, 0, waits=600)
    if accounting:
        assert (await _balances())["goods_unpriced"] == -600
    await _sell(env, 35)
    await _is(env, accounting, 5, 300, 2100, waits=600)
    assert D((await _price(env, order, 66))["total"]) == 660
    await _is(env, accounting, 5, 330, 2130, owed=660)
    if accounting:
        assert (await _balances()).get("goods_unpriced", 0) == 0
    assert D(str((await call(env, "GET", f"/purchases/{order}"))["total"])) == 660
    [[listed]] = await _sql(env, "SELECT cost_price FROM products WHERE id = :p", p=env["product_id"])
    assert listed == 66
    await _price_again(env, order)


async def _price_again(env, order) -> None:
    [[line]] = await _sql(env, "SELECT i.id FROM purchase_receipt_items i JOIN purchase_receipts r ON r.id = i.receipt_id WHERE r.po_id = :o AND NOT r.prices_only", o=order)
    await call(env, "POST", f"/purchases/{order}/prices", status=409, json={"items": [{"item_id": str(line), "unit_cost": "70"}]})


@both
async def test_some_went_back_and_some_to_another_branch_before_the_price(accounting):
    """What goes back before its price is known goes first, and he is owed nothing for it."""
    env = await _with(accounting)
    await _buy(env, 29, 60)
    order = await _arrives(env, 10)
    await call(env, "POST", "/inventory/transfers", status=201, json={"from_warehouse_id": str(env["warehouse_id"]), "to_warehouse_id": str(env["warehouse2_id"]),
                                                                      "arrived": True, "items": [{"product_id": str(env["product_id"]), "qty": "20"}]})
    await _back(env, order, 4)
    await _is(env, accounting, 36, 2160, 0, waits=360)
    await _price(env, order, 54)
    await _is(env, accounting, 36, 2124, 0, owed=324)
    await _back(env, order, 2)
    await _is(env, accounting, 34, 2016, 0, owed=216)
    [line] = (await call(env, "GET", f"/purchases/{order}/returns"))["returnable"]
    assert [D(str(line[k])) for k in ("unit_cost", "returnable", "waiting")] == [54, 4, 0]


@both
async def test_everything_that_waited_went_back(accounting):
    env = await _with(accounting)
    await _back(env, await _arrives(env, 10), 10)
    await _is(env, accounting, 1, 60, 0)


@both
async def test_its_price_is_the_first_cost_of_a_product(accounting):
    env = await _without_a_cost(accounting)
    order = await _arrives(env, 10)
    await _sell(env, 4)
    await _is(env, accounting, 7, 0, 0)
    await _price(env, order, 50)
    await _is(env, accounting, 7, 350, 200, owed=500)


@both
async def test_the_first_cost_of_the_product_came_with_other_goods_meanwhile(accounting):
    env = await _without_a_cost(accounting)
    order = await _arrives(env, 10)
    await _buy(env, 10, 40)
    await _is(env, accounting, 21, 840, 0, waits=400)
    await _back(env, order, 2)
    await _is(env, accounting, 19, 760, 0, waits=320)
    await _price(env, order, 50)
    await _is(env, accounting, 19, 840, 0, owed=400)


@both
async def test_it_turns_out_to_be_free(accounting):
    env = await _with(accounting)
    await _buy(env, 29, 60)
    await _price(env, await _arrives(env, 10), 0)
    await _is(env, accounting, 40, 1800, 0)


@both
async def test_goods_that_came_while_the_product_was_below_zero(accounting):
    """The five that were missing cost the price of these, as if it had been known when they came."""
    env = await _with(accounting)
    await _sell(env, 6)
    order = await _arrives(env, 8)
    await _is(env, accounting, 3, 180, 360, waits=480)
    await _price(env, order, 70)
    await _is(env, accounting, 3, 210, 410, owed=560)


@both
async def test_what_came_after_them_was_not_sold_before_them(accounting):
    env = await _with(accounting)
    order = await _arrives(env, 10)
    await _sell(env, 10)
    await _buy(env, 9, 10)
    await _is(env, accounting, 10, 150, 600, waits=600)
    await _price(env, order, 1)  # one piece is left of the ten
    await _is(env, accounting, 10, 91, 69, owed=10)


@both
async def test_what_is_paid_before_the_price_is_known_is_his_credit(accounting):
    env = await _with(accounting)
    order = await _arrives(env, 10, amount_paid="100", safe_id=str(env["safe_id"]))
    await _is(env, accounting, 11, 660, 0, waits=600, owed=-100)
    await _price(env, order, 66)
    await _is(env, accounting, 11, 720, 0, owed=560)


async def test_without_a_supplier_the_price_is_asked_for():
    env = await _with(True)
    order = (await call(env, "POST", "/purchases", json={"warehouse_id": str(env["warehouse_id"]), "items": [{"product_id": str(env["product_id"]), "qty": "2"}]}))["id"]
    refused = await call(env, "POST", f"/purchases/{order}/receive", status=400, json={"pay_all": True, "safe_id": str(env["safe_id"])})
    assert "أو 0 لو ببلاش" in str(refused) and "من غير مورد" in str(refused)
    env["supplier"] = (await call(env, "POST", "/suppliers", status=201, json={"name": "شركة الدلتا"}))["id"]
    await call(env, "POST", f"/purchases/{order}/receive", json={"amount_paid": "0", "supplier_id": env["supplier"]})
    await _is(env, True, 3, 180, 0, waits=120)


async def test_a_price_the_order_had_can_be_left_for_later():
    """The supplier's price changed, and the new one isn't known on the day the goods come."""
    env = await _with(True)
    order = await _arrives(env, 10, "58", items=[{"product_id": str(env["product_id"]), "price_later": True}])
    await _is(env, True, 11, 660, 0, waits=600)
    await _price(env, order, 66)
    assert (await call(env, "GET", f"/purchases/{order}"))["items"][0]["unit_cost"] == 58, "the order keeps what it said"


async def test_the_month_it_came_in_is_closed():
    """Closing that month says how many receipts wait, and the price is entered on the day it is typed."""
    first, last = _last_month()
    env = await _with(False)
    await _books_on(env)
    await _opened(env, first)
    order = await _arrives(env, 10)
    await _sql(env, "UPDATE stock_movements SET created_at = created_at - interval '3 months' WHERE tenant_id = :t AND purchase_id IS NULL", t=env["tenant_id"])
    for table, column in (("purchase_receipts", "po_id"), ("stock_movements", "purchase_id")):
        await _sql(env, f"UPDATE {table} SET created_at = CAST(CAST(:d AS text) AS timestamp) AT TIME ZONE 'UTC' WHERE tenant_id = :t AND {column} = :o",
                   d=f"{last} 12:00", t=env["tenant_id"], o=order)
    month = next(m for m in (await call(env, "GET", "/accounting/periods", "accountant"))["months"] if m["month"] == last.strftime("%Y-%m"))
    assert (month["can_close"], month["unpriced"]) == (True, 1)
    await _close(env, last.strftime("%Y-%m"))
    await _price(env, order, 66)
    [[day]] = await _sql(env, "SELECT date FROM acc_entries WHERE tenant_id = :t AND source_type = 'purchase' AND event = 'receive-2'", t=env["tenant_id"])
    assert day == clock.today()
    await _is(env, True, 11, 720, 0, owed=660)


async def test_the_tax_is_of_the_day_the_price_is_typed(monkeypatch):
    env = await _with(True)
    order = await _arrives(env, 10)
    real = vat.vat_settings

    async def registered(db):
        cfg = await real(db)
        return cfg.__class__(**{**cfg.__dict__, "registered": True, "prices_include_vat": True})
    monkeypatch.setattr(vat, "vat_settings", registered)
    await _price(env, order, "68.40")
    await _is(env, True, 11, 660, 0, owed=684)
    assert (await _balances())["vat_input"] == 84
    [line] = (await call(env, "GET", f"/purchases/{order}/returns"))["returnable"]
    assert (line["unit_cost"], line["unit_tax"]) == (60, 8.4)


async def test_the_books_opened_while_some_goods_wait_for_a_price():
    env = await _with(False)
    order = await _arrives(env, 10)
    await _books_on(env)
    opening = await _opened(env)
    assert [x["credit"] for x in opening["lines"] if x["section"] == "goods_unpriced"] == [600.0]
    await _is(env, True, 11, 660, 0, waits=600)
    await _price(env, order, 66)
    await _is(env, True, 11, 720, 0, owed=660)
