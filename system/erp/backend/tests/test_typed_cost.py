"""A product counted with no cost given is valued at the cost typed on it. When that changes, what is on hand is worth more or less: the
books follow on that day, against the opening balances, and what was sold keeps its cost."""
import asyncio
import uuid

import pytest

from app.activities.general.modules.inventory.models.stock import MovementType
from app.activities.general.modules.inventory.services.stock import apply_movement, lock_balances, mark_known
from app.db.base import AsyncSessionLocal
from app.framework.loader import registry
from app.platform.tenancy.context import bind_tenant
from tests.test_first_cost import _books, _call, _client, _count, _sell, _shop, _sql, _start_books, _stock_difference, cleanup_db_connections, pytestmark, today  # noqa: F401
from tests.test_product_counting import D


async def _type(env, cost, **also):
    await _call(env, "PUT", f"/products/{env['pid']}", cost_price=str(cost), **also)


async def _entries(env) -> list[D]:
    """What each change of a typed cost put in the inventory account, the oldest first."""
    return [r.v for r in await _sql(env, """
        SELECT SUM(l.debit - l.credit) AS v FROM acc_entries e JOIN acc_lines l ON l.entry_id = e.id JOIN acc_accounts a ON a.id = l.account_id
        WHERE e.tenant_id = :t AND e.source_type = 'cost_change' AND a.role = 'inventory' GROUP BY e.id, e.number ORDER BY e.number""", t=env["tenant_id"])]


async def _ready(cost=50, **count) -> dict:
    """10 counted with no cost given, in a shop whose books are open."""
    env = await _shop(cost)
    await _start_books(env)
    env["was"] = await _books(env)
    await _count(env, 10, **count)
    return env


async def _branch(env, name: str) -> uuid.UUID:
    wid = uuid.uuid4()
    await _sql(env, "INSERT INTO warehouses (id, tenant_id, code, name, is_active) VALUES (:i, :t, :c, :n, true)", i=wid, t=env["tenant_id"], c=f"T-{wid.hex[:6]}", n=name)
    return wid


async def _moved(env) -> dict:
    """What the accounts moved by since the books opened, the accounts at zero left out."""
    now = await _books(env)
    return {k: v for k in now if (v := now[k] - env["was"].get(k, D(0)))}


async def _profit(env) -> tuple[D, D]:
    async with _client() as c:
        r = (await c.get(f"/reports/profit?from_date={today()}&to_date={today()}", headers=env["h"])).json()
    return D(str(r["net_revenue"])), D(str(r["total_cogs"]))


@pytest.mark.parametrize("sold", [0, 4])
@pytest.mark.parametrize("before,after", [(50, 80), (80, 50)])
async def test_the_books_follow_the_cost_typed_after_the_count(before, after, sold):
    env = await _ready(before)
    if sold:
        await _sell(env, sold)
    left, equity = 10 - sold, (await _moved(env))["opening_equity"]
    assert await _stock_difference(env) == 0
    profit = await _profit(env)

    await _type(env, after)
    assert await _stock_difference(env) == 0
    assert (await _moved(env))["inventory"] == left * after
    assert (await _moved(env))["opening_equity"] == equity - left * (after - before)  # a credit is below zero here
    assert await _entries(env) == [left * (after - before)]
    assert await _profit(env) == profit, "what was sold keeps its cost"

    await _sell(env, left)
    assert await _stock_difference(env) == 0
    assert "inventory" not in await _moved(env)
    cost = sold * before + left * after
    assert (await _moved(env))["cogs"] == cost
    assert (await _profit(env))[1] == cost, "the profit report says the same as the books"


async def test_typed_before_the_count_there_is_nothing_to_correct():
    env = await _shop(50)
    await _start_books(env)
    env["was"] = await _books(env)
    await _type(env, 80)
    await _count(env, 10)
    assert (await _moved(env))["inventory"] == 800
    await _sell(env, 10)
    assert await _entries(env) == [] and await _stock_difference(env) == 0


async def test_a_product_with_an_average_keeps_it():
    env = await _ready(unit_cost="50")
    await _type(env, 80)
    assert await _entries(env) == [] and await _stock_difference(env) == 0
    assert (await _moved(env))["inventory"] == 500
    assert await _sql(env, "SELECT id FROM product_cost_changes WHERE tenant_id = :t", t=env["tenant_id"]) == []


async def test_each_change_is_posted_once_and_a_save_with_none_posts_nothing():
    env = await _ready()
    await _type(env, 50, name="شاحن سريع")  # as the page sends it: every field, whatever changed
    assert await _entries(env) == []
    await _type(env, 80)
    await _type(env, 80, retail_price="120")
    await _type(env, 60)
    assert await _entries(env) == [300, -200]
    assert await _stock_difference(env) == 0
    memos = [r.memo for r in await _sql(env, "SELECT memo FROM acc_entries WHERE tenant_id = :t AND source_type = 'cost_change' ORDER BY number", t=env["tenant_id"])]
    assert memos == ["تغيير تكلفة صنف — شاحن سريع: من 50 لـ 80", "تغيير تكلفة صنف — شاحن سريع: من 80 لـ 60"]


async def test_each_branch_has_its_own_part_below_zero_and_on_the_way_too():
    env = await _ready()
    second, third = await _branch(env, "فرع المعادي"), await _branch(env, "فرع الهرم")
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        await registry.save_settings(s, "inventory", {"prevent_negative_stock": False})
        await mark_known(s, env["pid"], [second, third])
        await apply_movement(s, product_id=env["pid"], warehouse_id=third, movement_type=MovementType.damage, qty=D(3), created_by=None)
        await s.commit()
    await _call(env, "POST", "/inventory/transfers", ok=201, from_warehouse_id=str(env["a"]), to_warehouse_id=str(second),
                items=[{"product_id": str(env["pid"]), "qty": 4}])
    assert await _stock_difference(env) == 0

    await _type(env, 80)
    rows = await _sql(env, """
        SELECT l.warehouse_id, a.role, SUM(l.debit - l.credit) AS v FROM acc_entries e JOIN acc_lines l ON l.entry_id = e.id JOIN acc_accounts a ON a.id = l.account_id
        WHERE e.tenant_id = :t AND e.source_type = 'cost_change' GROUP BY 1, 2""", t=env["tenant_id"])
    assert {(r.warehouse_id, r.role): r.v for r in rows} == {
        (env["a"], "inventory"): 300, (env["a"], "opening_equity"): -300,  # 6 on the shelf and 4 on the way, still this branch's
        (third, "inventory"): -90, (third, "opening_equity"): 90}
    assert await _stock_difference(env) == 0


async def test_what_was_sold_before_comes_back_at_its_own_cost():
    env = await _ready()
    returned, cancelled = await _sell(env, 2), await _sell(env, 3)
    await _type(env, 80)
    await _call(env, "PUT", f"/sales/{cancelled}/cancel")
    assert await _stock_difference(env) == 0
    await _call(env, "POST", f"/sales/{returned}/partial-return", items=[{"product_id": str(env["pid"]), "qty": 1}])
    assert await _stock_difference(env) == 0


async def test_a_sale_being_made_is_neither_missed_nor_counted_twice():
    """The sale has its goods and hasn't saved yet: the new cost waits for it, and is posted on what it left."""
    env = await _ready()
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        await lock_balances(s, env["a"], [env["pid"]])
        typing = asyncio.create_task(_type(env, 80))
        await asyncio.sleep(1)
        assert not typing.done()
        await apply_movement(s, product_id=env["pid"], warehouse_id=env["a"], movement_type=MovementType.damage, qty=D(4), created_by=None)
        await s.commit()
    await typing
    assert await _entries(env) == [180]
    assert await _stock_difference(env) == 0


async def test_a_cost_taken_off_and_typed_again():
    env = await _ready()
    await _type(env, 0)
    assert await _entries(env) == [-500] and "inventory" not in await _moved(env)
    await _type(env, 70)
    assert await _entries(env) == [-500, 700] and await _stock_difference(env) == 0
    await _type(env, 0)
    async with AsyncSessionLocal() as s:  # and bought at, with the ten still there at nothing
        await bind_tenant(s, env["tenant_id"])
        await apply_movement(s, product_id=env["pid"], warehouse_id=env["a"], movement_type=MovementType.opening_stock, qty=D(5), unit_cost=D(60))
        await s.commit()
    assert (await _moved(env))["inventory"] == 900 and await _stock_difference(env) == 0


async def test_a_shop_whose_books_are_not_open_posts_nothing_and_opens_right():
    env = await _shop(50)
    await _count(env, 10)
    before = await _books(env)
    await _type(env, 80)
    assert await _entries(env) == [] and await _books(env) == before
    await _start_books(env)
    assert await _stock_difference(env) == 0


@pytest.mark.parametrize("opening", [False, True])
@pytest.mark.parametrize("typed_since", [False, True])
async def test_a_file_changes_it_and_its_undo_puts_it_back(opening, typed_since):
    from tests import test_import_undo as imp

    env = await _ready()
    await _sql(env, "UPDATE products SET barcode = 'TC1' WHERE id = :p", p=env["pid"])
    await _branch(env, "فرع المعادي")
    async with _client() as c:
        heads, row = ["الاسم", "الباركود", "السعر", "التكلفة"], [["شاحن", "TC1", "114", "80"]]
        if opening:
            heads, row = [*heads, "الرصيد الافتتاحي — فرع المعادي"], [[*row[0], "5"]]
        out = await imp.run(c, "/products/import", imp.xlsx(heads, row), env["h"])
        assert (await _moved(env))["inventory"] == (1200 if opening else 800)
        assert await _stock_difference(env) == 0
        if typed_since:
            await _type(env, 90)
            assert await _stock_difference(env) == 0
        r = await c.post(f"/products/import/history/{out['batch_id']}/undo", headers=env["h"])
        assert r.status_code == 200, r.text
    assert (await _moved(env))["inventory"] == (900 if typed_since else 500)  # a cost typed since stays
    assert await _stock_difference(env) == 0


async def test_another_files_stock_undone_leaves_the_cost_typed_before_it():
    """Its opening stock came at no cost of its own, so the average is rebuilt from the movements, which were made at the old one."""
    from tests import test_import_undo as imp

    env = await _ready()
    await _sql(env, "UPDATE products SET barcode = 'TC2' WHERE id = :p", p=env["pid"])
    await _type(env, 80)
    await _branch(env, "فرع المعادي")
    async with _client() as c:
        out = await imp.run(c, "/products/import", imp.xlsx(["الاسم", "الباركود", "السعر", "الرصيد الافتتاحي — فرع المعادي"], [["شاحن", "TC2", "114", "5"]]), env["h"])
        await _sql(env, "UPDATE import_batches SET record = CAST(REPLACE(CAST(record AS text), '\"valued_at_typed\": true', '\"valued_at_typed\": false') AS jsonb) "
                        "WHERE tenant_id = :t", t=env["tenant_id"])  # as a file from before this release says it
        assert (await _moved(env))["inventory"] == 1200
        r = await c.post(f"/products/import/history/{out['batch_id']}/undo", headers=env["h"])
        assert r.status_code == 200, r.text
    assert (await _moved(env))["inventory"] == 800 and await _stock_difference(env) == 0
