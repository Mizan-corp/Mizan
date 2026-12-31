"""What a cost learned or changed while accounting was off did, and what was undone then that came before it: found, and posted as it would
have been (#794)."""
from collections import Counter

import pytest

from app.activities.general.modules.inventory.models.stock import MovementType
from app.activities.general.modules.inventory.services.stock import apply_movement
from app.db.base import AsyncSessionLocal
from app.framework.loader import registry
from app.platform.tenancy.context import bind_tenant
from tests import test_site_order_ledger as site
from tests.test_books_gap import _books, _catch_up, _missing, _on
from tests.test_first_cost import _call, _count, _sell, _shop, _start_books, _stock_difference, _week, D
from tests.test_import_undo import run, xlsx
from tests.test_opening_advances import _books_on, _opened
from tests.test_ready_finance import _client, _sql, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_returns_in_a_closed_month import _shop as _open_shop
from tests.test_undone_after_opening import CASES, _missing as _left_by_opening


async def _twins(cost) -> tuple[dict, dict]:
    """Two shops with their books open and the same product, that may sell below zero."""
    shops = await _shop(cost), await _shop(cost)
    for env in shops:
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, env["tenant_id"])
            await registry.save_settings(s, "inventory", {"prevent_negative_stock": False})
            await s.commit()
        await _start_books(env)
    return shops


async def _type(env, cost) -> None:
    await _call(env, "PUT", f"/products/{env['pid']}", cost_price=str(cost))


async def _caught_up(kept: dict, off: dict, found: Counter) -> None:
    """The shop that was off lacks exactly this, and once it is posted has the books of the one that never was."""
    assert await _missing(kept) == Counter(), "a shop that never turned it off lacks nothing"
    seen = await _missing(off)
    assert {k: seen[k] for k in found} == found, seen
    assert await _books(off) != await _books(kept)
    await _catch_up({**off, "h": {"accountant": off["h"]}})
    assert await _missing(off) == Counter()
    assert await _books(off) == await _books(kept)
    assert await _stock_difference(off) == await _stock_difference(kept) == 0


async def test_a_first_cost_learned_while_it_was_off():
    kept, off = await _twins(0)
    begun = {}
    for env in (kept, off):
        begun[env["pid"]] = [await _week(env), await _sell(env, 2), await _sell(env, 1)]
    await _on(off, False)
    for env in (kept, off):
        waiting, back, gone = begun[env["pid"]]
        later, since = await _week(env), await _sell(env, 1)
        await _call(env, "PUT", f"/sales/{gone}/cancel")
        await _type(env, 50)
        for sale in (back, since):  # sold when there was no cost, and undone now that there is one
            await _call(env, "PUT", f"/sales/{sale}/cancel")
        for order in (waiting, later):
            await site._move(env, order, "completed")
        await _sell(env, 1)
        await _call(env, "POST", "/stock/movements", product_id=str(env["pid"]), warehouse_id=str(env["a"]), movement_type="damage", qty=1, note="اتكسر")
    await _on(off, True)
    await _caught_up(kept, off, Counter({"first_cost": 1, "stock": 1}))


async def test_a_cost_learned_after_it_was_on_again_with_the_days_not_posted_yet():
    """The cost's own entry is posted at once, and has what the days still missing sold: they are posted without it."""
    kept, off = await _twins(0)
    for env in (kept, off):
        await _week(env)
    await _on(off, False)
    sold = {}
    for env in (kept, off):
        sold[env["pid"]] = [await _sell(env, 2), await _sell(env, 1)]
        await _week(env)
    await _on(off, True)
    for env in (kept, off):
        await _type(env, 50)
        await _call(env, "PUT", f"/sales/{sold[env['pid']][0]}/cancel")
    await _caught_up(kept, off, Counter({"first_cost": 0, "stock": 0}))
    for env in (kept, off):  # and one undone after its day was posted
        await _call(env, "PUT", f"/sales/{sold[env['pid']][1]}/cancel")
    assert await _books(off) == await _books(kept)
    assert await _stock_difference(off) == 0


async def test_a_typed_cost_changed_and_goods_bought_after_they_were_sold():
    kept, off = await _twins(50)
    for env in (kept, off):
        await _count(env, 10)
        await _type(env, 60)
    await _on(off, False)
    for env in (kept, off):
        await _sell(env, 2)
        await _type(env, 80)
        await _type(env, 70)
        await _sell(env, 11)
        async with AsyncSessionLocal() as s:  # three of them are there already sold
            await bind_tenant(s, env["tenant_id"])
            await apply_movement(s, product_id=env["pid"], warehouse_id=env["a"], movement_type=MovementType.adjustment_in, qty=D(5), unit_cost=D(90))
            await s.commit()
        await _type(env, 95)  # it has an average now
    await _on(off, True)
    await _caught_up(kept, off, Counter({"cost_change": 2, "sold_cost": 1, "stock": 1, "sale": 2, "first_cost": 0}))


@pytest.mark.parametrize("while_off", ["undone", "both"])
async def test_an_import_undone_while_it_was_off(while_off):
    kept, off = await _twins(50)
    done = {}

    async def bring(env) -> None:
        async with _client() as c:
            goods = await run(c, "/products/import", xlsx(["الاسم", "الباركود", "السعر", "التكلفة", "الرصيد الافتتاحي"], [["شاي", "N1", "45", "30", "10"]]), env["h"])
            people = await run(c, "/customers/import", xlsx(["الاسم", "الهاتف", "الرصيد الافتتاحي"], [["منى", "01001234567", "250"]]), env["h"])
        done[env["pid"]] = [("products", goods["batch_id"]), ("customers", people["batch_id"])]

    async def undo(env) -> None:
        async with _client() as c:
            for what, batch in done[env["pid"]]:
                r = await c.post(f"/{what}/import/history/{batch}/undo", headers=env["h"])
                assert r.status_code == 200, r.text

    if while_off == "undone":
        for env in (kept, off):
            await bring(env)
    await _on(off, False)
    for env in (kept, off):
        if while_off == "both":
            await bring(env)
        await undo(env)
        await _sell(env, 1)
    await _on(off, True)
    n = int(while_off == "undone")
    await _caught_up_sums(kept, off, Counter({"import_stock_undone": n, "import_customer_undone": n, "import_sold_cost_undone": 0, "sale": 1}))


async def _caught_up_sums(kept: dict, off: dict, found: Counter) -> None:
    """As _caught_up, by what each account holds: brought in and undone in the gap, it was never in the books at all."""
    seen = await _missing(off)
    assert {k: seen[k] for k in found} == found, seen
    await _catch_up({**off, "h": {"accountant": off["h"]}})
    assert await _missing(off) == Counter()
    held = [{(day, account): dr - cr for (day, account), (dr, cr) in (await _books(env)).items() if dr != cr} for env in (kept, off)]
    assert held[0] == held[1]
    assert await _stock_difference(off) == 0


@pytest.mark.parametrize("case", CASES)
async def test_what_came_before_the_opening_entry_and_was_undone_while_it_was_off(case):
    make, undo = CASES[case]
    env = await _open_shop(False)
    made = await make(env)
    await _books_on(env)
    await _opened(env)
    await _on(env, False)
    await undo(env, made)
    await _on(env, True)
    assert await _left_by_opening(env) != []
    await _catch_up(env)
    assert await _left_by_opening(env) == [], "the books hold what the screens do"
    assert await _missing(env) == Counter()
