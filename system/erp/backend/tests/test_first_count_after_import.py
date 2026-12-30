"""The first real count after a shop brought its old quantities, from Excel or by hand: what it finds puts the opening
stock right, and is neither a loss nor a gain of that month. Nobody had counted those goods, so the number was the old
program's. Sales in between keep their cost."""
import uuid
from decimal import Decimal as D

import pytest

from tests.test_c_stock_pur import cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_count_at_once import _open_books
from tests.test_imports_products import post, xlsx
from tests.test_product_counting import _account, _client, _known, _sell, _shop, _sql
from tests.test_profit_stock_losses import _lines, _profit
from tests.test_stocktake_approval import _approve, _enter, _open


async def _import(env, c, name: str, **branches) -> str:
    """A product from Excel, bought at 60, with a quantity in each branch named."""
    heads = ["الاسم", "سعر التجزئة", "التكلفة", *branches]
    r = await post(c, "/products/import/run", xlsx(heads, [[name, 100, 60, *branches.values()]]), env["h"]["manager"], {
        "options": {"create_categories": True}, "mapping": {f"opening:{env[b]}": 3 + i for i, b in enumerate(branches)}})
    assert r.status_code == 200 and r.json()["counts"].get("created") == 1, r.text
    return str((await _sql(env, "SELECT id FROM products WHERE tenant_id = :t AND name = :n", t=env["tenant_id"], n=name))[0].id)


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
