"""A product with no price isn't sold: 0 is how a price nobody set is stored.

The rule follows the price charged, so a wholesale price or one typed by someone allowed to still
sells. Documents saved before the rule keep working: returns, and a till's sale made with no
connection, which is refused and kept until the product has a price, then recorded as it was sold.
"""
import os
import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import text

from app.activities.general.modules.pos.offline import _sign
from app.activities.general.modules.sales.schemas import SaleCreate, SaleItemCreate, UpdateSale, UpdateSaleItem
from app.activities.general.modules.sales.services import sales as sales_service
from app.core.exceptions import BusinessError
from app.db.base import AsyncSessionLocal
from tests.test_money_flows_sales import _env, _one, _sale, cleanup_db_connections  # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


async def _run(sql: str, **params) -> None:
    async with AsyncSessionLocal() as s:
        await s.execute(text(sql), params)
        await s.commit()


async def _prices(env, retail="0", wholesale="0") -> None:
    await _run("UPDATE products SET retail_price = CAST(:r AS numeric), wholesale_price = CAST(:w AS numeric) WHERE id = :p",
               r=retail, w=wholesale, p=env["product_id"])


async def _unpriced() -> dict:
    env = await _env()
    await _prices(env)
    return env


async def _role(env, role: str) -> None:
    from app.platform.auth.models.user import User
    from tests.conftest import give_roles

    async with AsyncSessionLocal() as s:
        user = await s.get(User, env["cashier_id"])
        user.role = role
        await give_roles(s)
        await s.commit()


async def _refused(call) -> str:
    async with AsyncSessionLocal() as s:
        with pytest.raises(BusinessError) as e:
            await call(s)
        return str(getattr(e.value, "detail", None) or e.value)


@pytest.mark.asyncio
@pytest.mark.parametrize("how", ["create_sale", "create_draft_sale", "create_quotation"])
async def test_no_document_is_made_for_a_product_with_no_price(how):
    env = await _unpriced()
    said = await _refused(lambda s: getattr(sales_service, how)(s, _sale(env, price="0"), env["cashier_id"]))
    assert "لسه من غير سعر" in said and "اطلب من المدير" in said
    name = (await _one("SELECT name FROM products WHERE id = :p", p=env["product_id"])).name
    assert f"«{name}»" in said
    assert (await _one("SELECT count(*) AS n FROM sales WHERE tenant_id = :t", t=env["tenant_id"])).n == 0
    assert (await _one("SELECT qty FROM stock_balances WHERE product_id = :p", p=env["product_id"])).qty == Decimal("50")


@pytest.mark.asyncio
async def test_a_credit_sale_is_refused_too():
    env = await _unpriced()
    said = await _refused(lambda s: sales_service.create_sale(
        s, _sale(env, price="0", customer_id=env["customer_id"], is_credit=True), env["cashier_id"]))
    assert "لسه من غير سعر" in said


@pytest.mark.asyncio
async def test_who_may_price_it_is_told_where():
    env = await _unpriced()
    await _role(env, "manager")
    said = await _refused(lambda s: sales_service.create_sale(s, _sale(env, price="0"), env["cashier_id"]))
    assert "حط له سعر من المنتجات" in said


@pytest.mark.asyncio
async def test_the_price_charged_is_what_counts():
    env = await _env()
    await _prices(env, retail="0", wholesale="80")
    async with AsyncSessionLocal() as s:
        sale = await sales_service.create_sale(s, _sale(env, price="80", sale_mode="wholesale"), env["cashier_id"])
    assert sale.net_total == Decimal("160")
    assert "لسه من غير سعر" in await _refused(
        lambda s: sales_service.create_sale(s, _sale(env, price="0"), env["cashier_id"]))


@pytest.mark.asyncio
async def test_a_typed_price_sells_it_and_a_gift_takes_a_discount():
    env = await _unpriced()
    await _role(env, "manager")
    await _run("INSERT INTO store_settings (id, tenant_id, key, value) VALUES (:i, :t, 'mod_settings_pos', :v)",
               i=uuid.uuid4(), t=env["tenant_id"], v='{"allow_price_override": true}')
    async with AsyncSessionLocal() as s:
        sale = await sales_service.create_sale(s, _sale(env, qty="1", price="25"), env["cashier_id"])
    assert sale.net_total == Decimal("25")
    await _prices(env, retail="100")
    assert "ما يتباعش بصفر" in await _refused(
        lambda s: sales_service.create_sale(s, _sale(env, qty="1", price="0"), env["cashier_id"]))
    async with AsyncSessionLocal() as s:
        gift = await sales_service.create_sale(s, _sale(env, qty="1", price="100", discount="100"), env["cashier_id"])
    assert (gift.total, gift.net_total) == (Decimal("100"), Decimal("0"))


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["quotation", "draft"])
async def test_an_old_document_at_zero_becomes_an_invoice_once_it_has_a_price(kind):
    env = await _env()
    make = sales_service.create_quotation if kind == "quotation" else sales_service.create_draft_sale
    confirm = sales_service.confirm_quotation if kind == "quotation" else sales_service.confirm_draft_sale
    async with AsyncSessionLocal() as s:
        doc = (await make(s, _sale(env, qty="1"), env["cashier_id"])).id
    # As it was saved before the rule.
    await _run("UPDATE sale_items SET unit_price = 0 WHERE tenant_id = :t AND sale_id = :s", t=env["tenant_id"], s=doc)
    await _run("UPDATE sales SET total = 0, net_total = 0 WHERE id = :s", s=doc)
    await _prices(env)
    assert "لسه من غير سعر" in await _refused(lambda s: confirm(s, doc, env["cashier_id"]))
    await _prices(env, retail="100")
    assert "عدّل المستند" in await _refused(lambda s: confirm(s, doc, env["cashier_id"]))
    async with AsyncSessionLocal() as s:
        await sales_service.update_quotation(
            s, doc, UpdateSale(items=[UpdateSaleItem(product_id=env["product_id"], qty=Decimal("1"))]), env["cashier_id"])
        await s.commit()
    async with AsyncSessionLocal() as s:
        assert (await confirm(s, doc, env["cashier_id"])).net_total == Decimal("100")


@pytest.mark.asyncio
async def test_an_old_invoice_at_zero_is_still_returned():
    env = await _env()
    async with AsyncSessionLocal() as s:
        sale = await sales_service.create_sale(s, _sale(env, qty="2"), env["cashier_id"])
    item = (await _one("SELECT id FROM sale_items WHERE sale_id = :s", s=sale.id)).id
    await _run("UPDATE sale_items SET unit_price = 0 WHERE id = :i", i=item)
    await _prices(env)
    async with AsyncSessionLocal() as s:
        await sales_service.return_sale(s, sale.id, env["cashier_id"])
    assert (await _one("SELECT qty FROM stock_balances WHERE product_id = :p", p=env["product_id"])).qty == Decimal("50")


@pytest.mark.asyncio
async def test_a_sale_made_offline_at_zero_waits_for_a_price_and_is_then_recorded_as_sold():
    env = await _unpriced()
    at = datetime.now(UTC).isoformat(timespec="seconds")
    data = SaleCreate(
        warehouse_id=env["warehouse_id"], shift_id=env["shift_id"], local_id=str(uuid.uuid4()), items=[SaleItemCreate(
            product_id=env["product_id"], qty=Decimal("1"), unit_price=Decimal("0"),
            offer={"at": at, "retail": "0.00", "wholesale": "0.00", "sig": _sign(env["product_id"], Decimal(0), Decimal(0), at)})])
    assert "لسه من غير سعر" in await _refused(lambda s: sales_service.create_sale(s, data, env["cashier_id"]))
    await _prices(env, retail="100")
    async with AsyncSessionLocal() as s:
        sale = await sales_service.create_sale(s, data, env["cashier_id"])
    assert sale.net_total == Decimal("0")
    assert (await _one("SELECT qty FROM stock_balances WHERE product_id = :p", p=env["product_id"])).qty == Decimal("49")
