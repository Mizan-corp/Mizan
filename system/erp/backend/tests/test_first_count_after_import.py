"""The first real count after a shop brought its old quantities, from Excel or by hand: what it finds puts the opening
stock right, and is neither a loss nor a gain of that month. Nobody had counted those goods, so the number was the old
program's. Sales in between keep their cost."""
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest

from app.activities.general.modules.accounting.services import reports
from app.activities.general.modules.inventory.models.stock import MovementType
from app.activities.general.modules.inventory.services.stock import Opening
from app.database import AsyncSessionLocal
from tests.test_c_stock_pur import cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_count_at_once import _open_books
from tests.test_imports_products import post, xlsx
from tests.test_product_counting import _account, _arrive, _client, _count, _known, _offline, _sell, _shop, _sql
from tests.test_profit_stock_losses import _lines, _profit
from tests.test_stocktake_approval import _approve, _enter, _line, _open
from tests.test_stocktake_questions import _settle
from tests.test_stocktake_two_phones import FLOOR, STORE, _approves, _begin, _of, _printed, _review, _sends


async def _import(env, c, name: str, **branches) -> str:
    """A product from Excel, bought at 60, with a quantity in each branch named."""
    heads = ["الاسم", "سعر التجزئة", "التكلفة", *branches]
    r = await post(c, "/products/import/run", xlsx(heads, [[name, 100, 60, *branches.values()]]), env["h"]["manager"], {
        "options": {"create_categories": True}, "mapping": {f"opening:{env[b]}": 3 + i for i, b in enumerate(branches)}})
    assert r.status_code == 200 and r.json()["counts"].get("created") == 1, r.text
    return str((await _sql(env, "SELECT id FROM products WHERE tenant_id = :t AND name = :n", t=env["tenant_id"], n=name))[0].id)


async def _moves(env, pid, branch="a") -> list:
    """What the counts did to a product's stock, oldest first: (kind, quantity, whether it put the opening stock right)."""
    return [tuple(r) for r in await _sql(env, """
        SELECT movement_type::text, qty, first_count FROM stock_movements WHERE product_id = :p AND warehouse_id = :w
           AND ref_type IN ('count', 'stocktake', 'stocktake_late') ORDER BY created_at, first_count DESC""", p=uuid.UUID(pid), w=env[branch])]


async def _stocktake(env, c, counted: dict) -> str:
    st = await _open(c, env)
    await _enter(c, env, st, counted)
    await _approve(c, env, st)
    return st


OUT, IN, OPENING = "adjustment_out", "adjustment_in", "opening_stock"


@pytest.mark.parametrize("books", [False, True])
async def test_a_shop_imports_sells_and_counts_less_and_lost_nothing(books):
    env = await _shop(accounting=books)
    async with _client() as c:
        pid = await _import(env, c, "جبنة رومي", a=195)
        if books:
            await _open_books(env)
        assert await _known(env, pid) == D(195)
        await _sell(env, c, pid, 30)
        st = await _open(c, env)
        await _enter(c, env, st, {pid: 20})
        await _approve(c, env, st)
        assert await _known(env, pid) == D(20)
        p = await _profit(c, env)
        assert _lines(p) == {} and D(p["net_profit"]) == 30 * (100 - 60)


@pytest.mark.parametrize("counted", [20, 200])
@pytest.mark.parametrize("opened", ["before", "after"])
async def test_the_books_take_the_first_count_into_the_opening_balance(opened, counted):
    """The opening entry before the count or after it: the same equity, no loss, no income, and the books agree with the stock."""
    env = await _shop(accounting=True)
    async with _client() as c:
        pid = await _import(env, c, "جبنة رومي", a=195)
        if opened == "before":
            await _open_books(env)
        await _stocktake(env, c, {pid: counted})
        if opened == "after":
            await _open_books(env)
        assert _lines(await _profit(c, env)) == {}
    # The shop's other product (30 at 60) and its safe (1,000) opened with it.
    assert await _account(env, "opening_equity") == -(30 * 60 + 1000 + counted * 60)
    assert (await _account(env, "inventory_loss"), await _account(env, "other_income")) == (0, 0)
    async with AsyncSessionLocal() as s:
        agreed = await reports.reconciliation(s, env["tenant_id"])
    assert agreed["ok"] is True, agreed["differences"]


@pytest.mark.parametrize("books", [False, True])
async def test_only_what_is_missing_beyond_the_imported_quantity_is_a_loss(books):
    env = await _shop(accounting=books)
    async with _client() as c:
        pid = await _import(env, c, "جبنة رومي", a=195)
        if books:
            await _open_books(env)
        await _arrive(env, pid, "purchase", 50)
        st = await _open(c, env)
        await _enter(c, env, st, {pid: 5})
        seen = await _line(c, env, st, pid)
        assert (D(seen["difference"]), D(seen["to_opening"]), D(seen["value"])) == (-240, 195, -240 * 60)
        await _approve(c, env, st)
        assert await _moves(env, pid) == [(OUT, D(195), True), (OUT, D(45), False)] and await _known(env, pid) == D(5)
        assert _lines(await _profit(c, env)) == {"loss": ("2700.00", 0)}
        kept = await _line(c, env, st, pid)
        assert (D(kept["difference"]), D(kept["to_opening"]), D(kept["value"])) == (-240, 195, -240 * 60)
        if books:
            assert await _account(env, "inventory_loss") == 2700


async def test_a_surplus_was_there_all_along():
    env = await _shop()
    async with _client() as c:
        pid = await _import(env, c, "جبنة رومي", a=195)
        await _sell(env, c, pid, 5)
        await _stocktake(env, c, {pid: 200})
        assert await _moves(env, pid) == [(OPENING, D(10), False)] and await _known(env, pid) == D(200)
        assert _lines(await _profit(c, env)) == {}


async def test_each_branch_has_its_own_first_count_and_the_second_is_an_ordinary_one():
    env = await _shop()
    async with _client() as c:
        pid = await _import(env, c, "جبنة رومي", a=100, b=80)
        await _count(env, c, {pid: 90})
        await _count(env, c, {pid: 88})  # 2 went missing since
        await _count(env, c, {pid: 91})
        assert await _moves(env, pid) == [(OUT, D(10), True), (OUT, D(2), False), (IN, D(3), False)]
        assert _lines(await _profit(c, env)) == {"loss": ("120.00", 0), "surplus": ("180.00", 0)}
        assert await _known(env, pid, "b") == D(80)
        await _count(env, c, {pid: 30}, "b")
        assert await _moves(env, pid, "b") == [(OUT, D(50), True)]
        assert _lines(await _profit(c, env)) == {"loss": ("120.00", 0), "surplus": ("180.00", 0)}


async def test_a_first_count_that_agrees_is_still_the_first():
    env = await _shop()
    async with _client() as c:
        pid = await _import(env, c, "جبنة رومي", a=100)
        await _count(env, c, {pid: 100})
        await _count(env, c, {pid: 99})
        assert await _moves(env, pid) == [(OUT, D(1), False)]


async def test_a_quantity_typed_by_hand_is_the_same_and_one_corrected_by_hand_is_counted():
    env = await _shop()
    async with _client() as c:
        typed, corrected = [await _import(env, c, n) for n in ("شاي", "سكر")]
        by_hand = {"warehouse_id": str(env["a"]), "note": "من الدفتر"}
        for pid in (typed, corrected):
            r = await c.post("/stock/movements", headers=env["h"]["manager"], json={**by_hand, "product_id": pid, "movement_type": OPENING, "qty": 50, "unit_cost": 60})
            assert r.status_code == 200, r.text
        r = await c.post("/stock/movements", headers=env["h"]["manager"], json={**by_hand, "product_id": corrected, "movement_type": OUT, "qty": 10})
        assert r.status_code == 200, r.text  # someone looked: from here it is his number
        await _count(env, c, {typed: 30, corrected: 30})
        assert await _moves(env, typed) == [(OUT, D(20), True)] and await _moves(env, corrected) == [(OUT, D(10), False)]


async def test_what_a_purchase_made_known_can_be_missing():
    env = await _shop()
    async with _client() as c:
        pid = await _import(env, c, "بن")
        await _arrive(env, pid, "purchase", 12)
        await _count(env, c, {pid: 9})
        assert await _moves(env, pid) == [(OUT, D(3), False)]


async def test_a_quantity_from_the_examples_was_never_there():
    env = await _shop()
    async with _client() as c:
        pid = await _import(env, c, "زيت")
        await _sql(env, "INSERT INTO stock_balances (tenant_id, product_id, warehouse_id, qty) VALUES (:t, :p, :w, 40) "
                        "ON CONFLICT (product_id, warehouse_id) DO UPDATE SET qty = 40", t=env["tenant_id"], p=uuid.UUID(pid), w=env["a"])
        await _sql(env, "INSERT INTO warehouse_product_status (tenant_id, product_id, warehouse_id, status) VALUES (:t, :p, :w, 'tracked') "
                        "ON CONFLICT (warehouse_id, product_id) DO UPDATE SET status = 'tracked'", t=env["tenant_id"], p=uuid.UUID(pid), w=env["a"])
        await _sell(env, c, pid, 4)
        await _count(env, c, {pid: 6})
        assert await _moves(env, pid) == [(OUT, D(30), True)] and _lines(await _profit(c, env)) == {}


async def test_a_sale_made_offline_before_the_first_count_comes_in_as_opening_stock():
    env = await _shop()
    async with _client() as c:
        pid = await _import(env, c, "جبنة رومي", a=195)
        between = datetime.now(UTC)
        await _count(env, c, {pid: 20})
        await _offline(env, pid, 3, between)
        assert await _known(env, pid) == D(20)
        await _offline(env, pid, 1, datetime.now(UTC) + timedelta(seconds=5))
        assert await _known(env, pid) == D(19)
        assert "surplus" not in _lines(await _profit(c, env)) and "loss" not in _lines(await _profit(c, env))


@pytest.mark.parametrize("imported", [True, False])
async def test_a_phone_that_comes_late_adds_to_the_same_first_count(imported):
    env = await _shop()
    async with _client() as c:
        pid = await _import(env, c, "جبنة رومي", **({"a": 195} if imported else {}))
        st = await _begin(c, env)
        await _sends(c, env, st, STORE, {pid: 20})
        await _approves(c, env, st, without_phones=True)
        await _sends(c, env, st, FLOOR, {pid: 5}, ago=9)
        await _settle(c, env, st, pid, "added")
        await _sends(c, env, st, STORE, {pid: 12}, ago=8)  # he had typed 20 for 12
        await _settle(c, env, st, pid, "added")
        first = (OUT, D(175), True) if imported else (OPENING, D(20), False)
        assert await _moves(env, pid) == [first, (OPENING, D(5), False), (OUT, D(8), True)] and await _known(env, pid) == D(17)
        assert _lines(await _profit(c, env)) == {}
        await _count(env, c, {pid: 16})  # and from there it is an ordinary one
        assert (await _moves(env, pid))[-1] == (OUT, D(1), False)


def test_more_of_a_count_gives_back_its_loss_first():
    """Imported 195, bought 50, counted 0: 195 were never there and 50 are a loss. 60 more on a phone that came late
    leave what a count of 60 would have: 185 that were never there."""
    late = Opening(left=D(0), lost=D(50))
    assert late.shares(D(60)) == [(MovementType.adjustment_in, D(50), False), (MovementType.opening_stock, D(10), True)]
    assert late.shares(D(-3)) == [(MovementType.adjustment_out, D(3), False)]
    assert Opening(D(195)).shares(D(-245)) == [(MovementType.adjustment_out, D(195), True), (MovementType.adjustment_out, D(50), False)]
    assert Opening(D(195)).shares(D(0)) == []


async def test_the_review_and_the_paper_say_the_difference_is_not_in_the_profit():
    env = await _shop()
    said, some = "ومش داخل في الأرباح", "اللي بيظبط رصيد أول المدة مش داخل في الأرباح"
    async with _client() as c:
        cheese, tea = await _import(env, c, "جبنة رومي", a=195), await _import(env, c, "شاي", a=40)
        st = await _open(c, env)
        await _enter(c, env, st, {cheese: 20, tea: 44})
        seen = await _review(c, env, st)
        for pid, difference, right in ((cheese, -175, 175), (tea, 4, 4)):
            x = _of(seen, pid)
            assert (x["first"], x["status"], D(x["difference"]), D(x["to_opening"])) == (False, "difference", difference, right)
        assert (D(seen["totals"]["short"]["value"]), D(seen["totals"]["over"]["value"])) == (-175 * 60, 4 * 60)
        await _approve(c, env, st)
        kept = await _review(c, env, st)
        assert {p: D(_of(kept, p)["to_opening"]) for p in (cheese, tea)} == {cheese: 175, tea: 4}
        page = await _printed(c, env, st)
        assert said in page and some not in page and "−10,500.00" in page
        # Counted again beside one counted for the first time: each line says which it is.
        sugar = await _import(env, c, "سكر", a=30)
        page = await _printed(c, env, await _stocktake(env, c, {cheese: 18, sugar: 10}))
        assert some in page and said not in page and page.count("<small>بيظبط رصيد أول المدة</small>") == 1
        page = await _printed(c, env, await _stocktake(env, c, {cheese: 17}))
        assert "رصيد أول المدة" not in page
