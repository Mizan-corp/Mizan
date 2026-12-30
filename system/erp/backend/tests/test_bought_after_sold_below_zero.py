"""Goods that come in while more was sold than was recorded: some of them were sold already, at the cost of before. The difference in cost on those
goes to the cost of goods sold on the day they arrive, so the inventory account is what the stock is worth after every step, and a shop
with books and one without read the same profit."""
from decimal import Decimal as D

import pytest

from app.db.base import AsyncSessionLocal
from app.framework.loader import registry
from app.platform.tenancy import clock
from app.platform.tenancy.context import bind_tenant
from tests.shortage_steps import call
from tests.test_accounting_ledger import _balances
from tests.test_import_undo import run, xlsx
from tests.test_opening_advances import _books_on, _opened
from tests.test_ready_finance import _client, _sql, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_returns_in_a_closed_month import _shop


async def _with(accounting: bool) -> dict:
    """A shop that sells below zero, with one piece at 60."""
    env = await _shop(False)
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        await registry.save_settings(s, "inventory", {"prevent_negative_stock": False})
        await s.commit()
    await _count(env, 1)
    if accounting:
        await _books_on(env)
        await _opened(env)
    return env


async def _count(env, qty) -> None:
    await call(env, "POST", "/inventory/stock/counts", json={"warehouse_id": str(env["warehouse_id"]), "items": [{"product_id": str(env["product_id"]), "qty": str(qty)}]})


async def _sell(env, qty) -> str:
    return (await call(env, "POST", "/sales", json={"warehouse_id": str(env["warehouse_id"]), "payment_method": "wallet", "wallet_id": str(env["wallet_id"]),
                                                    "items": [{"product_id": str(env["product_id"]), "qty": str(qty), "unit_price": "100"}]}))["id"]


async def _buy(env, qty, cost, branch: str = "warehouse_id") -> str:
    order = (await call(env, "POST", "/purchases", json={"warehouse_id": str(env[branch]),
                                                                     "items": [{"product_id": str(env["product_id"]), "qty": str(qty), "unit_cost": str(cost)}]}))["id"]
    await call(env, "POST", f"/purchases/{order}/receive", json={"pay_all": True, "safe_id": str(env["safe_id"])})
    return order


async def _give_back(env, order, qty, cost) -> None:
    await call(env, "POST", f"/purchases/{order}/returns", status=201, json={
        "items": [{"product_id": str(env["product_id"]), "qty": str(qty)}], "refund_amount": str(D(str(qty)) * D(str(cost))), "safe_id": str(env["safe_id"])})


async def _stock(env) -> tuple[D, D]:
    """(pieces in both branches, average cost)"""
    [row] = await _sql(env, "SELECT SUM(b.qty) AS qty, p.avg_cost FROM stock_balances b JOIN products p ON p.id = b.product_id WHERE p.id = :p GROUP BY p.avg_cost",
                       p=env["product_id"])
    return row.qty, row.avg_cost


async def _cogs(env) -> D:
    return D(str((await call(env, "GET", "/reports/profit", params={"from_date": str(clock.today()), "to_date": str(clock.today())}))["total_cogs"]))


async def _says(env, accounting: bool, pieces, average, cogs) -> None:
    assert (await _stock(env), await _cogs(env)) == ((pieces, average), cogs)
    if accounting:
        assert (await _balances()).get("inventory", D(0)) == pieces * average, "the account is what the stock is worth"


@pytest.mark.parametrize("accounting", [True, False])
async def test_the_change_in_price_on_a_missing_piece_is_the_cost_of_what_was_sold(accounting):
    env = await _with(accounting)
    for _ in range(2):  # the last piece, on two tills
        await _sell(env, 1)
    await _says(env, accounting, -1, 60, 120)
    await _buy(env, 5, 70)
    await _says(env, accounting, 4, 70, 130)
    await _count(env, 5)
    await _says(env, accounting, 5, 70, 130)


@pytest.mark.parametrize("accounting", [True, False])
async def test_fewer_came_in_than_were_missing(accounting):
    """Only what came in is known by its price: the rest stays at the cost it was sold at."""
    env = await _with(accounting)
    await _sell(env, 5)
    await _buy(env, 1, 70)
    await _says(env, accounting, -3, 60, 310)
    await _buy(env, 3, 50)
    await _says(env, accounting, 0, 50, 280)


@pytest.mark.parametrize("accounting", [True, False])
async def test_what_is_left_of_the_purchase_goes_back(accounting):
    """The fifth piece is the one that was sold: it stays bought, at its price."""
    env = await _with(accounting)
    await _sell(env, 2)
    order = await _buy(env, 5, 70)
    await _give_back(env, order, 4, 70)
    await _says(env, accounting, 0, 70, 130)


@pytest.mark.parametrize("accounting", [True, False])
async def test_the_whole_purchase_goes_back_and_its_difference_with_it(accounting):
    """One branch is short, the goods came to the other and went back from there: the piece is missing again, at the cost it was sold at."""
    env = await _with(accounting)
    await _sell(env, 2)
    order = await _buy(env, 5, 70, "warehouse2_id")
    await _says(env, accounting, 4, 70, 130)
    await _give_back(env, order, 4, 70)
    await _says(env, accounting, 0, 70, 130)
    await _give_back(env, order, 1, 70)
    await _says(env, accounting, -1, 60, 120)
    await _buy(env, 1, 65)
    await _says(env, accounting, 0, 65, 125)


@pytest.mark.parametrize("accounting", [True, False])
async def test_the_last_pieces_go_back_at_a_price_of_their_own(accounting):
    """Five at 60 and five at 70 are ten at 65. Five are sold, and the five at 70 go back: what was sold cost 60 each."""
    env = await _with(accounting)
    await _count(env, 5)
    order = await _buy(env, 5, 70)
    await _sell(env, 5)
    await _says(env, accounting, 5, 65, 325)
    await _give_back(env, order, 5, 70)
    await _says(env, accounting, 0, 65, 300)


@pytest.mark.parametrize("accounting", [True, False])
async def test_opening_stock_from_a_file_and_the_import_undone(accounting):
    """The other branch's opening stock comes from a file, at another cost; undoing the import leaves nothing of it."""
    env = await _with(accounting)
    await _sell(env, 2)
    await _sql(env, "UPDATE products SET barcode = 'B1' WHERE id = :p", p=env["product_id"])
    [[branch]] = await _sql(env, "SELECT name FROM warehouses WHERE id = :w", w=env["warehouse2_id"])
    async with _client() as c:
        batch = (await run(c, "/products/import", xlsx(["الاسم", "الباركود", "السعر", "التكلفة", f"الرصيد الافتتاحي — {branch}"], [["صنف", "B1", "100", "70", "5"]]),
                           env["h"]["admin"]))["batch_id"]
    await _says(env, accounting, 4, 70, 130)
    undone = await call(env, "POST", f"/products/import/history/{batch}/undo")
    assert (undone["movements_reversed"], await _cogs(env)) == (1, 120)
    if accounting:
        assert (await _balances())["inventory"] == -60


async def test_the_reconciliation_says_a_product_is_below_zero():
    env = await _with(True)
    await _sell(env, 2)
    [stock] = [i for i in (await call(env, "GET", "/accounting/reconciliation", "accountant"))["items"] if i["key"] == "inventory"]
    assert (stock["ok"], stock["below_zero"]) == (True, 1)
    await _count(env, 0)
    [stock] = [i for i in (await call(env, "GET", "/accounting/reconciliation", "accountant"))["items"] if i["key"] == "inventory"]
    assert (stock["ok"], stock["below_zero"]) == (True, 0)
