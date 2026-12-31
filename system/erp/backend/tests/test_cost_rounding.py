"""What rounding leaves in the stock goes to the cost of goods sold once a night: a product's sales cost adds up to what was paid for it, and the
inventory account is what the stock is worth, to the piastre, whatever moved it (inventory/services/cost_rounding.py)."""
from decimal import Decimal as D

import pytest

from app.activities.general.modules.accounting.services import reports
from app.activities.general.modules.inventory.services import cost_rounding
from app.activities.general.modules.inventory.services.stock import recompute_avg_cost
from app.db.base import AsyncSessionLocal
from app.platform.automation_worker.runner import JOB_REGISTRY
from app.platform.tenancy import clock
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from tests.shortage_steps import call
from tests.test_accounting_ledger import _balances
from tests.test_books_gap import _catch_up, _missing, _on
from tests.test_bought_after_sold_below_zero import _buy, _cogs, _count, _give_back, _sell
from tests.test_bought_after_sold_below_zero import _with as _shop_with
from tests.test_opening_advances import _books_on, _opened
from tests.test_ready_finance import _sql, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_returns_in_a_closed_month import _close

both = pytest.mark.parametrize("accounting", [True, False])


async def _with(accounting: bool) -> dict:
    env = await _shop_with(accounting)
    await call(env, "POST", f"/safes/{env['safe_id']}/deposit", json={"amount": "1000000"})
    return env


async def _night(env) -> D:
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        moved = await cost_rounding.settle(s)
        await s.commit()
    return moved


async def _worth(env) -> D:
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        return await reports.stock_value(s, env["tenant_id"])


async def _left(env) -> D:
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        return sum((await cost_rounding.left_over(s)).values(), D(0))


async def _holds(env, accounting: bool) -> None:
    """The books are what the stock is worth and what is left of rounding, before the night and after it; and the profit is the books'."""
    if accounting:
        assert abs((await _balances()).get("inventory", D(0)) - (await _worth(env) + await _left(env))) < D("0.0001")
    await _night(env)
    assert abs(await _left(env)) <= D("0.005")
    assert await _night(env) == 0, "a second run moves nothing"
    if accounting:
        books = await _balances()
        assert books.get("inventory", D(0)) == (await _worth(env)).quantize(D("0.01"))
        assert books.get("cogs", D(0)) == await _cogs(env)


@both
async def test_what_the_sales_cost_is_what_was_paid_once_the_last_piece_is_gone(accounting):
    env = await _with(accounting)
    await _buy(env, 120, 59)  # with the one at 60: 7,140.00 paid
    await _sell(env, 120)
    await _sell(env, 1)
    assert await _cogs(env) == D("7140.21")
    assert await _night(env) == D("-0.21")
    assert (await _cogs(env), await _worth(env)) == (7140, 0)
    await _holds(env, accounting)
    entries = await _sql(env, "SELECT memo, date FROM acc_entries WHERE tenant_id = :t AND source_type = 'cost_rounding'", t=env["tenant_id"])
    assert [tuple(e) for e in entries] == ([("فروق تقريب تكلفة البضاعة", clock.today())] if accounting else [])


@both
async def test_a_product_that_never_runs_out_leaves_nothing_behind(accounting):
    env = await _with(accounting)
    for cost in ("10.01", "10.05", "9.97"):
        await _buy(env, 700, cost)
        await _sell(env, 333)
        await _sell(env, 334)
        await _holds(env, accounting)
    kilos = "0.333"
    for _ in range(4):
        await _sell(env, kilos)
    await _holds(env, accounting)
    sold = await _cogs(env)
    assert abs(sold + await _worth(env) - (60 + 700 * D("30.03"))) <= D("0.02"), "what was paid is in what was sold and what is left"


@both
async def test_below_zero_a_count_and_what_came_back(accounting):
    env = await _with(accounting)
    await _buy(env, 6, "59.99")
    sale = await _sell(env, 12)
    await _holds(env, accounting)
    order = await _buy(env, 11, "61.13")
    await _holds(env, accounting)
    await _count(env, 4)
    await _holds(env, accounting)
    await call(env, "POST", "/inventory/stock/counts", json={"warehouse_id": str(env["warehouse_id"]), "items": [
        {"product_id": str(env["product_id"]), "qty": "11", "unit_cost": "57.77"}]})
    await _holds(env, accounting)
    await call(env, "POST", f"/sales/{sale}/partial-return", json={"items": [{"product_id": str(env["product_id"]), "qty": 5}]})
    await _holds(env, accounting)
    await _give_back(env, order, 3, "61.13")
    await _holds(env, accounting)
    await call(env, "POST", "/stock/movements", json={"product_id": str(env["product_id"]), "warehouse_id": str(env["warehouse_id"]),
                                                      "movement_type": "damage", "qty": "2.5", "note": "اتكسر"})
    await _holds(env, accounting)
    await call(env, "PUT", f"/sales/{await _sell(env, 3)}/cancel")
    await _holds(env, accounting)


async def test_what_moves_between_branches_leaves_nothing():
    env = await _with(True)
    await _buy(env, 6, "59.99")
    await call(env, "POST", "/stock/transfer", json={"from_warehouse_id": str(env["warehouse_id"]), "to_warehouse_id": str(env["warehouse2_id"]),
                                                     "product_id": str(env["product_id"]), "qty": "3"})
    await _holds(env, True)
    kept = await _sql(env, "SELECT COUNT(*) FROM stock_movements WHERE tenant_id = :t AND movement_type::text LIKE 'transfer%' AND cost_rounding IS NOT NULL", t=env["tenant_id"])
    assert kept[0][0] == 0


@both
async def test_a_price_with_vat_and_a_price_typed_later(accounting):
    env = await _with(accounting)
    for key, value in (("vat_registered", "true"), ("prices_include_vat", "true"), ("tax_number", "123456789")):
        await _sql(env, "INSERT INTO store_settings (id, tenant_id, key, value) VALUES (gen_random_uuid(), :t, :k, :v)", t=env["tenant_id"], k=key, v=value)
    await _buy(env, 1000, "9.99")  # 9,990.00 with 1,226.84 of VAT
    await _holds(env, accounting)
    supplier = (await call(env, "POST", "/suppliers", status=201, json={"name": "شركة الدلتا"}))["id"]
    order = (await call(env, "POST", "/purchases", json={"warehouse_id": str(env["warehouse_id"]), "supplier_id": supplier,
                                                         "items": [{"product_id": str(env["product_id"]), "qty": "300", "unit_cost": None}]}))["id"]
    await call(env, "POST", f"/purchases/{order}/receive", json={"amount_paid": "0"})
    await _sell(env, 701)
    await _holds(env, accounting)
    [line] = (await call(env, "GET", f"/purchases/{order}"))["waiting"]
    await call(env, "POST", f"/purchases/{order}/prices", json={"items": [{"item_id": line["id"], "unit_cost": "10.33"}]})
    await _holds(env, accounting)


@both
async def test_goods_sent_back_for_more_than_what_is_left_is_worth(accounting):
    """The rest is what the pieces sold had cost too much, not a debt of the stock."""
    env = await _with(accounting)
    dear = await _buy(env, 10, 100)
    await _buy(env, 40, 10)
    await _sell(env, 45)
    await _give_back(env, dear, 5, 100)  # 6 are left, at 28.6275: 171.76
    [[average]] = await _sql(env, "SELECT avg_cost FROM products WHERE id = :p", p=env["product_id"])
    assert await _worth(env) < D("0.001") and average > 0
    await _holds(env, accounting)
    assert await _cogs(env) == 60 + 1000 + 400 - 500
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        assert await recompute_avg_cost(s, env["product_id"]) == average


async def test_a_closed_month_waits_for_a_night_that_can_take_it():
    env = await _with(True)
    await _buy(env, 120, 59)
    await _sell(env, 120)
    await _close(env, clock.today().strftime("%Y-%m"))
    async with AsyncSessionLocal() as s:
        out = await cost_rounding.settle_all(s)
    assert out["failed"] == 0
    assert await _sql(env, "SELECT 1 FROM cost_roundings WHERE tenant_id = :t", t=env["tenant_id"]) == []
    await _sql(env, "DELETE FROM accounting_periods WHERE tenant_id = :t", t=env["tenant_id"])
    async with AsyncSessionLocal() as s:
        out = await JOB_REGISTRY["accounting_reconciliation"]["handler"](s)
    assert out["failed"] == 0
    current_tenant_id.set(env["tenant_id"])  # the job leaves none bound
    await _holds(env, True)
    assert len(await _sql(env, "SELECT 1 FROM cost_roundings WHERE tenant_id = :t", t=env["tenant_id"])) == 1


async def test_the_opening_entry_takes_the_stock_at_what_it_is_worth_and_the_days_accounting_was_off_are_made_up():
    env = await _with(False)
    await _buy(env, 120, 59)
    await _sell(env, 100)
    await _books_on(env)
    await _opened(env)
    assert (await _balances())["inventory"] == (await _worth(env)).quantize(D("0.01"))
    assert abs(await _left(env)) <= D("0.005")
    await _on(env, False)
    await _sell(env, 15)
    assert await _night(env) != 0
    await _on(env, True)
    assert (await _missing(env))["cost_rounding"] == 1
    await _catch_up(env)
    assert (await _balances())["inventory"] == (await _worth(env)).quantize(D("0.01"))
