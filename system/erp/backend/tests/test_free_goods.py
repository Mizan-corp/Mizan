"""Goods that came for nothing (a supplier's bonus boxes): a price of 0 is said, and shares what was paid among more pieces, so the stock is
worth what the inventory account holds after every step. A price nobody wrote is something else."""
from decimal import Decimal as D

import pytest

from app.activities.general.modules.inventory.exports import STOCK
from app.activities.general.modules.inventory.services.stock import recompute_avg_cost
from app.db.base import AsyncSessionLocal
from app.platform.tenancy import clock
from app.platform.tenancy.context import bind_tenant
from tests.shortage_steps import call
from tests.test_accounting_ledger import _balances
from tests.test_bought_after_sold_below_zero import _buy, _cogs, _count, _give_back, _sell, _stock
from tests.test_bought_after_sold_below_zero import _with as _shop_with
from tests.test_import_undo import run, xlsx
from tests.test_ready_finance import _client, _sql, cleanup_db_connections, pytestmark  # noqa: F401


async def _with(accounting: bool) -> dict:
    env = await _shop_with(accounting)
    await call(env, "POST", f"/safes/{env['safe_id']}/deposit", json={"amount": "100000"})
    return env


async def _free(env, qty, branch: str = "warehouse_id") -> str:
    order = (await call(env, "POST", "/purchases", json={"warehouse_id": str(env[branch]),
                                                         "items": [{"product_id": str(env["product_id"]), "qty": str(qty), "unit_cost": "0"}]}))["id"]
    await call(env, "POST", f"/purchases/{order}/receive", json={"pay_all": True, "items": [{"product_id": str(env["product_id"]), "unit_cost": "0"}]})
    return order


async def _is(env, accounting: bool, pieces, worth, cogs) -> None:
    held, average = await _stock(env)
    assert (held, (held * average).quantize(D("0.01")), await _cogs(env)) == (pieces, worth, cogs)
    if accounting:
        assert (await _balances()).get("inventory", D(0)) == worth, "the account is what the stock is worth"


async def _listed(env) -> D:
    [[cost]] = await _sql(env, "SELECT cost_price FROM products WHERE id = :p", p=env["product_id"])
    return cost


async def _recomputed(env) -> D:
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        return await recompute_avg_cost(s, env["product_id"])


@pytest.mark.parametrize("accounting", [True, False])
async def test_bonus_boxes_lower_the_average_and_their_return_raises_it(accounting):
    env = await _with(accounting)
    await _buy(env, 29, 60)
    bonus = await _free(env, 10)
    await _is(env, accounting, 40, 1800, 0)
    assert await _listed(env) == 60, "what it is bought at stays"
    assert await _recomputed(env) == 45
    await _sell(env, 10)
    await _is(env, accounting, 30, 1350, 450)
    await _give_back(env, bonus, 10, 0)
    await _is(env, accounting, 20, 1350, 450)
    await _buy(env, 10, 60)
    await _is(env, accounting, 30, 1950, 450)


@pytest.mark.parametrize("accounting", [True, False])
async def test_when_everything_left_came_for_nothing(accounting):
    """1,000 pieces are worth nothing to the piastre, the profit on them has nothing missing, and nothing shows the average they are kept at."""
    env = await _with(accounting)
    await _sell(env, 1)
    await _free(env, 1000)
    await _is(env, accounting, 1000, 0, 60)
    assert await _recomputed(env) > 0
    await _sell(env, 1)
    await _is(env, accounting, 999, 0, 60)
    today = {"from_date": str(clock.today()), "to_date": str(clock.today())}
    assert (await call(env, "GET", "/reports/profit", params=today))["uncosted"]["products"] == 0
    [sheet] = await _sql(env, f"SELECT cost_price, stock_value FROM ({STOCK}) x", tid=env["tenant_id"])
    assert tuple(sheet) == (0, 0)
    assert not await _sql(env, "SELECT 1 FROM audit_log a WHERE a.tenant_id = :t AND to_jsonb(a)::text ~ :mark", t=env["tenant_id"], mark='"[0-9.]*(0000001|E-[0-9]+)"')
    await _buy(env, 999, 70)
    await _is(env, accounting, 1998, 69930, 60)


@pytest.mark.parametrize("accounting", [True, False])
async def test_pieces_sold_below_zero_that_came_for_nothing_cost_nothing(accounting):
    env = await _with(accounting)
    await _sell(env, 6)
    await _free(env, 2)
    await _is(env, accounting, -3, -180, 240)
    await _free(env, 6)
    await _is(env, accounting, 3, 0, 60)


async def test_a_product_with_a_typed_cost_only_keeps_its_worth():
    env = await _with(True)
    await _count(env, 120)
    await _sql(env, "UPDATE products SET avg_cost = 0 WHERE id = :p", p=env["product_id"])
    await _free(env, 30)
    await _is(env, True, 150, 7200, 0)
    assert (await _listed(env), (await _stock(env))[1]) == (60, 48)


async def test_a_product_nobody_wrote_a_cost_for_waits_for_it_with_its_free_pieces():
    """What was sold before is still to be corrected by the first cost, so the free pieces don't take that away."""
    env = await _with(False)
    await _sql(env, "UPDATE products SET avg_cost = 0, cost_price = 0 WHERE id = :p", p=env["product_id"])
    await _sql(env, "UPDATE stock_movements SET unit_cost = 0 WHERE tenant_id = :t AND product_id = :p", t=env["tenant_id"], p=env["product_id"])
    await _sell(env, 1)
    await _free(env, 10)
    assert (await _stock(env), await _cogs(env)) == ((10, 0), 0)
    await _buy(env, 10, 50)
    assert (await _stock(env), await _cogs(env)) == ((20, 50), 50)


async def test_by_hand_and_in_a_count_a_typed_0_is_free_and_an_empty_cost_is_not():
    env = await _with(True)
    await _buy(env, 29, 60)
    by_hand = {"product_id": str(env["product_id"]), "warehouse_id": str(env["warehouse_id"]), "movement_type": "adjustment_in", "qty": "10"}
    await call(env, "POST", "/stock/movements", json=by_hand)
    await _is(env, True, 40, 2400, 0)
    await call(env, "POST", "/stock/movements", json={**by_hand, "unit_cost": "0"})
    await _is(env, True, 50, 2400, 0)
    await call(env, "POST", "/inventory/stock/counts", json={"warehouse_id": str(env["warehouse_id"]),
                                                             "items": [{"product_id": str(env["product_id"]), "qty": "60", "unit_cost": "0"}]})
    await _is(env, True, 60, 2400, 0)
    await _count(env, 61)
    await _is(env, True, 61, 2440, 0)
    assert await _recomputed(env) == 40


async def test_an_average_is_kept_to_four_places():
    """The column takes any number of them, for the one mark that needs more: a third of a piastre isn't written out."""
    env = await _with(False)
    kept = "SELECT scale(avg_cost), avg_cost FROM products WHERE id = :p"
    by_hand = {"product_id": str(env["product_id"]), "warehouse_id": str(env["warehouse_id"]), "movement_type": "adjustment_in", "qty": "2"}
    await _buy(env, 2, 61)  # 1 at 60 and 2 at 61
    assert tuple((await _sql(env, kept, p=env["product_id"]))[0]) == (4, D("60.6667"))
    await call(env, "POST", "/inventory/stock/counts", json={"warehouse_id": str(env["warehouse_id"]),
                                                             "items": [{"product_id": str(env["product_id"]), "qty": "7", "unit_cost": "61.123456"}]})
    assert tuple((await _sql(env, kept, p=env["product_id"]))[0]) == (4, D("60.9277"))
    assert await _recomputed(env) == D("60.9257") and (await _sql(env, kept, p=env["product_id"]))[0][0] == 4
    order = await _free(env, 3)
    await _give_back(env, order, 1, 0)
    assert (await _sql(env, kept, p=env["product_id"]))[0][0] == 4
    # A first cost is written as it was said.
    await _sql(env, "UPDATE products SET avg_cost = 0, cost_price = 0 WHERE id = :p", p=env["product_id"])
    await _sql(env, "UPDATE stock_movements SET unit_cost = 0 WHERE tenant_id = :t AND product_id = :p", t=env["tenant_id"], p=env["product_id"])
    await call(env, "POST", "/stock/movements", json={**by_hand, "unit_cost": "3.333333333"})
    assert tuple((await _sql(env, kept, p=env["product_id"]))[0]) == (4, D("3.3333"))


async def test_a_0_in_a_file_is_a_cost_nobody_wrote():
    env = await _with(True)
    await _sql(env, "UPDATE products SET barcode = 'B1' WHERE id = :p", p=env["product_id"])
    [[branch]] = await _sql(env, "SELECT name FROM warehouses WHERE id = :w", w=env["warehouse2_id"])
    async with _client() as c:
        await run(c, "/products/import", xlsx(["الاسم", "الباركود", "السعر", "التكلفة", f"الرصيد الافتتاحي — {branch}"], [["صنف", "B1", "100", "0", "5"]]), env["h"]["admin"])
    assert await _stock(env) == (6, 60)


async def test_a_price_left_empty_is_asked_for_when_the_goods_arrive():
    env = await _with(True)
    order = (await call(env, "POST", "/purchases", json={"warehouse_id": str(env["warehouse_id"]),
                                                         "items": [{"product_id": str(env["product_id"]), "qty": "2", "unit_cost": "0"}]}))["id"]
    refused = await call(env, "POST", f"/purchases/{order}/receive", status=400, json={"pay_all": True, "safe_id": str(env["safe_id"])})
    assert "أو 0 لو ببلاش" in str(refused)
    await _is(env, True, 1, 60, 0)
