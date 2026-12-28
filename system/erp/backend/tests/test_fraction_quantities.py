"""A quantity sold by weight or length stays exact from the till to stock, the invoice, its returns and
the reports: 2.335 m is 2.335 everywhere, and its price is rounded once, to the piastre."""
import os
import uuid
from decimal import Decimal

import pytest

from app.platform.tenancy.context import current_tenant_id
from tests.test_ready_sales_pos import _body, _client, _env, _sql
from tests.test_reporting import _range

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
D = Decimal


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


async def _stock(env) -> Decimal:
    return (await _sql(env, "SELECT qty FROM stock_balances WHERE product_id = :p AND warehouse_id = :w",
                       p=env["product"], w=env["wh"]))[0][0]


async def test_a_fraction_is_exact_in_stock_invoice_returns_and_reports():
    env = await _env(stock=D("10"))
    await _sql(env, "UPDATE products SET retail_price = 38.50, unit = 'متر' WHERE id = :p", p=env["product"])
    async with _client() as c:
        h, boss = env["h"]["cashier"], env["h"]["manager"]
        r = await c.post("/sales", json=_body(env, qty="2.335", price="38.50", paid_amount="89.90"), headers=h)
        assert r.status_code == 200, r.text
        sale = r.json()
        assert D(sale["items"][0]["qty"]) == D("2.335")
        assert D(sale["net_total"]) == D("89.90")  # 89.8975, rounded once
        assert await _stock(env) == D("7.665")
        drawer = await _sql(env, "SELECT amount FROM drawer_transactions WHERE ref_id = :s", s=uuid.UUID(sale["id"]))
        assert [x[0] for x in drawer] == [D("89.90")]

        back = {"items": [{"product_id": str(env["product"]), "qty": "0.335"}]}
        first = await c.post(f"/sales/{sale['id']}/partial-return", json=back, headers=h)
        assert first.status_code == 200, first.text
        assert await _stock(env) == D("8.000")
        seen = (await c.get(f"/sales/{sale['id']}", headers=h)).json()
        assert D(str(seen["items"][0]["returned_qty"])) == D("0.335")
        # More than what is left, by a gram, is refused; the rest comes back to the piastre.
        over = {"items": [{"product_id": str(env["product"]), "qty": "2.001"}]}
        assert (await c.post(f"/sales/{sale['id']}/partial-return", json=over, headers=h)).status_code == 400

        top = (await c.get("/reports/sales/top-products", params=_range(), headers=boss)).json()
        rows = top["items"] if isinstance(top, dict) else top
        assert D(str(rows[0]["qty"])) == D("2")
        assert (await c.post(f"/sales/{sale['id']}/return", headers=h)).status_code == 200
        assert await _stock(env) == D("10.000")
        paid = await _sql(env, "SELECT SUM(net_total) FROM sales WHERE return_of = :s", s=uuid.UUID(sale["id"]))
        assert paid[0][0] == D("89.90")


async def test_more_than_three_decimals_is_refused_instead_of_rounded():
    """Fails on the old code: 1.2345 was priced as typed and taken off stock as 1.235 (or 1.234)."""
    env = await _env(stock=D("10"))
    async with _client() as c:
        h = env["h"]["cashier"]
        r = await c.post("/sales", json=_body(env, qty="1.2345"), headers=h)
        assert r.status_code == 422 and "ثلاث خانات" in r.text
        assert (await c.post("/sales", json=_body(env, qty="1.2340"), headers=h)).status_code == 200
        assert await _stock(env) == D("8.766")
