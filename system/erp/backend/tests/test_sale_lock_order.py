"""Sales that cross each other, and whatever else moves the same stock and money, wait for one another and never in
a circle: Postgres breaks a circle by ending one of them, and the cashier reads a 500 with the customer waiting.

Each test holds one at the point where the two orders used to part, lets the other run until it ends or waits,
then lets the first go on. No luck in it: with two lock orders the circle is always closed."""
import asyncio
import uuid

import pytest
from sqlalchemy import select, text

from app.activities.general.modules.finance.services import wallets
from app.activities.general.modules.inventory.services import stock
from app.activities.general.modules.purchases import pricing
from app.activities.general.modules.purchases import service as purchases
from app.activities.general.modules.sales.services import sales
from app.activities.general.modules.sales.services.record import Line, Payment, Source, record_sale
from app.activities.general.modules.storefront.models import StorefrontOrderItem
from app.db.base import AsyncSessionLocal
from app.platform.auth.models.user import User
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from tests import test_first_cost as shop
from tests import test_site_order_ledger as site
from tests.test_product_counting import D, _client, _sql, cleanup_db_connections, pytestmark  # noqa: F401


async def _waiting() -> bool:
    """Whether a connection waits for another's lock. Asked with no shop bound: a shop's role can't see it."""
    bound = current_tenant_id.set(None)
    try:
        async with AsyncSessionLocal() as s:
            return bool(await s.scalar(text("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND wait_event_type = 'Lock'")))
    finally:
        current_tenant_id.reset(bound)


async def _until_it_waits(task) -> None:
    async with asyncio.timeout(60):
        while not task.done() and not await _waiting():
            await asyncio.sleep(0.05)


async def _cross(monkeypatch, owner, name: str, first, *others, before=False) -> None:
    """`first` stops once in `owner.name`, after it did its work (or `before`); each of the others then runs until it ends or
    waits; then `first` goes on. All of them must succeed."""
    real, there, go = getattr(owner, name), asyncio.Event(), asyncio.Event()

    async def stop(*args, **kwargs):
        if there.is_set():
            return await real(*args, **kwargs)
        if before:
            there.set()
            await go.wait()
            return await real(*args, **kwargs)
        out = await real(*args, **kwargs)
        there.set()
        await go.wait()
        return out

    monkeypatch.setattr(owner, name, stop)
    running = [asyncio.ensure_future(first)]
    try:
        held = asyncio.ensure_future(there.wait())
        await asyncio.wait({held, running[0]}, timeout=60, return_when=asyncio.FIRST_COMPLETED)
        held.cancel()
        assert there.is_set(), f"the first never reached {name}: {running[0].exception() if running[0].done() else 'still running'}"
        for other in others:
            running.append(asyncio.ensure_future(other))
            await _until_it_waits(running[-1])
    finally:
        go.set()
        ended = await asyncio.gather(*running, return_exceptions=True)
    failed = [x for x in ended if isinstance(x, BaseException)]
    assert not failed, failed


async def _shop(books=True) -> dict:
    """A shop with its books open and two products nobody has counted, at a cost of 50, `a` before `b` in the lock order."""
    env = await shop._shop(shop.COST)
    more = uuid.uuid4()
    await _sql(env, "INSERT INTO products (id, tenant_id, name, unit, retail_price, wholesale_price, cost_price, stock_status, kind, is_active) "
                    "VALUES (:i, :t, 'كابل', 'عدد', 114, 100, 50, 'untracked', 'stocked', true)", i=more, t=env["tenant_id"])
    if books:
        await shop._start_books(env)
    env["pa"], env["pb"] = sorted((env["pid"], more), key=str)
    return env


async def _sell(env, *products, qty=1, **sale) -> dict:
    return await shop._call(env, "POST", "/sales", warehouse_id=str(env["a"]),
                            items=[{"product_id": str(p), "qty": qty, "unit_price": 114} for p in products],
                            **{"payments": [{"method": "cash", "amount": 114 * qty * len(products)}], **sale})


async def _bill(env, *products, payments=None) -> None:
    """A module's sale of these products (record_sale), as its route makes it: in its own transaction."""
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        seller = await s.scalar(select(User).where(User.username.like("own_%")))
        await record_sale(s, user=seller, branch=env["a"], source=Source("repairs", uuid.uuid4()), request=uuid.uuid4(),
                          lines=[Line(p, D(1), D(114)) for p in products], payments=payments or [Payment("cash")])
        await s.commit()


async def _pay(env, customer: str, wallet: str, amount: int) -> None:
    async with _client() as c:
        r = await c.post(f"/customers/{customer}/payments", headers=env["h"], json={"amount": amount, "method": "wallet", "wallet_id": wallet})
    assert r.status_code == 200, r.text


async def _order(env, *products) -> uuid.UUID:
    """A website order of these products, bought in this order."""
    oid = await site._order(env["order"])
    await _sql(env, "DELETE FROM storefront_order_items WHERE order_id = :o AND tenant_id = :t", o=oid, t=env["tenant_id"])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        for p in products:
            s.add(StorefrontOrderItem(order_id=oid, product_id=p, product_name="صنف", unit_price=114.0, quantity=1, total_price=114.0))
            await s.flush()
        await s.commit()
    return oid


@pytest.mark.parametrize("kind", ["quotation", "draft", "order"])
async def test_a_document_that_becomes_an_invoice_and_a_sale(monkeypatch, kind):
    """What wasn't counted is written in the books as it leaves: with the invoice's number taken before that, or after."""
    env = await _shop()
    if kind == "order":
        doc = site._move(env, await _order(env, env["pa"]), "completed")
    else:
        path = "/sales/quotations" if kind == "quotation" else "/sales/draft"
        made = await shop._call(env, "POST", path, warehouse_id=str(env["a"]), items=[{"product_id": str(env["pa"]), "qty": 1, "unit_price": 114}])
        doc = shop._call(env, "POST", f"/sales/{made['id']}/confirm-quotation") if kind == "quotation" else shop._call(env, "PUT", f"/sales/{made['id']}/confirm")
    await _cross(monkeypatch, sales, "_invoice_number", doc, _sell(env, env["pb"]), before=True)


async def test_a_sale_paid_to_a_wallet_and_a_customers_payment_into_it(monkeypatch):
    env = await _shop()
    wallet = (await shop._call(env, "POST", "/wallets", ok=201, name="محفظة", type="vodafone_cash"))["id"]
    customer = (await shop._call(env, "POST", "/customers", name="منى", phone="01001234567"))["id"]
    await _sell(env, env["pb"], is_credit=True, customer_id=customer, payments=None)
    paid = _pay(env, customer, wallet, 50)
    await _cross(monkeypatch, sales, "_record_payments", _sell(env, env["pa"], payments=[{"method": "wallet", "amount": 114, "wallet_id": wallet}]), paid, before=True)
    assert (await _sql(env, "SELECT balance FROM payment_wallets WHERE id = :w", w=uuid.UUID(wallet)))[0].balance == D(164)


async def test_a_sale_cancelled_and_one_made_with_the_same_two_wallets(monkeypatch):
    env = await _shop(books=False)
    one, two = sorted([(await shop._call(env, "POST", "/wallets", ok=201, name=n, type="vodafone_cash"))["id"] for n in ("محفظة", "محفظة تانية")])

    def split(*ids):
        return [{"method": "wallet", "amount": 57, "wallet_id": w} for w in ids]

    sold = await _sell(env, env["pa"], payments=split(one, two))
    await _cross(monkeypatch, wallets, "record_wallet_tx", shop._call(env, "PUT", f"/sales/{sold['id']}/cancel"), _sell(env, env["pb"], payments=split(two, one)))


async def test_a_modules_sale_takes_its_products_as_the_till_does(monkeypatch):
    """Billed in the other order than the one they are locked in."""
    env = await _shop(books=False)
    await _cross(monkeypatch, stock, "_movement_cost", _bill(env, env["pb"], env["pa"]), _sell(env, env["pa"], env["pb"]))


async def test_a_modules_sale_and_one_cancelled_with_the_same_two_wallets(monkeypatch):
    env = await _shop(books=False)
    one, two = sorted([(await shop._call(env, "POST", "/wallets", ok=201, name=n, type="vodafone_cash"))["id"] for n in ("محفظة", "محفظة تانية")])
    sold = await _sell(env, env["pa"], payments=[{"method": "wallet", "amount": 57, "wallet_id": w} for w in (one, two)])
    billed = _bill(env, env["pb"], payments=[Payment("wallet", D(57), uuid.UUID(w)) for w in (two, one)])
    await _cross(monkeypatch, wallets, "record_wallet_tx", billed, shop._call(env, "PUT", f"/sales/{sold['id']}/cancel"))


async def test_a_customer_returns_one_sale_and_buys_another_on_credit(monkeypatch):
    env = await _shop(books=False)
    customer = (await shop._call(env, "POST", "/customers", name="منى", phone="01001234567"))["id"]
    paid = await _sell(env, env["pa"], customer_id=customer)
    on_credit = _sell(env, env["pa"], is_credit=True, customer_id=customer, payments=None)
    await _cross(monkeypatch, sales, "_check_credit_limit", on_credit, shop._call(env, "POST", f"/sales/{paid['id']}/return"), before=True)


@pytest.mark.parametrize("other", ["order", "sale"])
async def test_an_order_takes_its_products_as_a_sale_does(monkeypatch, other):
    """Bought in the other order than the one they are locked in."""
    env = await _shop(books=False)
    first = site._move(env, await _order(env, env["pb"], env["pa"]), "confirmed")
    second = site._move(env, await _order(env, env["pa"], env["pb"]), "confirmed") if other == "order" else _sell(env, env["pa"], env["pb"])
    await _cross(monkeypatch, stock, "_movement_cost", first, second)


async def test_an_order_cancelled_puts_them_back_in_the_same_order(monkeypatch):
    env = await _shop(books=False)
    oid = await _order(env, env["pb"], env["pa"])
    await site._move(env, oid, "confirmed")
    await _cross(monkeypatch, stock, "_update_stock_balance", site._move(env, oid, "cancelled"), _sell(env, env["pa"], env["pb"]))


async def test_goods_received_and_a_sale_of_them(monkeypatch):
    env = await _shop(books=False)
    supplier = await shop._call(env, "POST", "/suppliers", ok=201, name="مورد")
    made = await shop._call(env, "POST", "/purchases", warehouse_id=str(env["a"]), supplier_id=supplier["id"],
                            items=[{"product_id": str(p), "qty": 5, "unit_cost": 50} for p in (env["pa"], env["pb"])])
    for line, product in zip(await _sql(env, "SELECT id FROM purchase_order_items WHERE po_id = :o ORDER BY id", o=uuid.UUID(made["id"])),
                             (env["pb"], env["pa"]), strict=True):  # received by the lines' ids: here `b` comes first
        await _sql(env, "UPDATE purchase_order_items SET product_id = :p WHERE id = :i AND tenant_id = :t", p=product, i=line.id, t=env["tenant_id"])
    received = shop._call(env, "POST", f"/purchases/{made['id']}/receive")
    await _cross(monkeypatch, stock, "_update_stock_balance", received, _sell(env, env["pa"], env["pb"]))


async def test_goods_returned_to_their_supplier_and_a_sale_of_them(monkeypatch):
    """The sale has their balances when its lines come to name the products, which the return holds."""
    env = await _shop(books=False)
    supplier = await shop._call(env, "POST", "/suppliers", ok=201, name="مورد")
    made = await shop._call(env, "POST", "/purchases", warehouse_id=str(env["a"]), supplier_id=supplier["id"],
                            items=[{"product_id": str(p), "qty": 5, "unit_cost": 50} for p in (env["pa"], env["pb"])])
    await shop._call(env, "POST", f"/purchases/{made['id']}/receive")
    back = shop._call(env, "POST", f"/purchases/{made['id']}/returns", ok=201, items=[{"product_id": str(p), "qty": 1} for p in (env["pb"], env["pa"])])
    await _cross(monkeypatch, stock, "lock_balances", _sell(env, env["pa"], env["pb"]), back)


async def test_goods_received_and_goods_returned_to_one_supplier(monkeypatch):
    """Of different products. The receipt and the return each name the supplier before either changes what he is owed."""
    env = await _shop(books=False)
    supplier = await shop._call(env, "POST", "/suppliers", ok=201, name="مورد")
    first, second = [(await shop._call(env, "POST", "/purchases", warehouse_id=str(env["a"]), supplier_id=supplier["id"],
                                       items=[{"product_id": str(p), "qty": 5, "unit_cost": 50}]))["id"] for p in (env["pa"], env["pb"])]
    await shop._call(env, "POST", f"/purchases/{first}/receive")
    back = shop._call(env, "POST", f"/purchases/{first}/returns", ok=201, items=[{"product_id": str(env["pa"]), "qty": 1}])
    await _cross(monkeypatch, purchases, "lock_many", shop._call(env, "POST", f"/purchases/{second}/receive"), back)
    owed = await _sql(env, "SELECT balance FROM suppliers WHERE id = :s", s=supplier["id"])
    assert owed[0].balance == 5 * 50 + 4 * 50


async def test_prices_typed_later_and_a_sale_of_the_goods_in_another_branch(monkeypatch):
    """A price changes what the goods are worth in every branch: all of the document's products are held there before the first is priced."""
    env, there = await _shop(books=False), uuid.uuid4()
    await _sql(env, "INSERT INTO warehouses (id, tenant_id, code, name, is_active) VALUES (:i, :t, :c, 'فرع أكتوبر', true)", i=there, t=env["tenant_id"], c=f"W-{there.hex[:6]}")
    await _sell(env, env["pa"], env["pb"])  # both have a balance here from now on
    supplier = await shop._call(env, "POST", "/suppliers", ok=201, name="مورد")
    made = await shop._call(env, "POST", "/purchases", warehouse_id=str(there), supplier_id=supplier["id"],
                            items=[{"product_id": str(p), "qty": 5, "unit_cost": None} for p in (env["pa"], env["pb"])])
    lines = {i["product_id"]: i["id"] for i in (await shop._call(env, "GET", f"/purchases/{made['id']}"))["items"]}
    await shop._call(env, "POST", f"/purchases/{made['id']}/receive", items=[{"item_id": i, "price_later": True} for i in lines.values()])
    waiting = {r.product_id: str(r.id) for r in await _sql(env, "SELECT id, product_id FROM purchase_receipt_items WHERE tenant_id = :t AND unit_cost IS NULL", t=env["tenant_id"])}
    priced = shop._call(env, "POST", f"/purchases/{made['id']}/prices", items=[{"item_id": waiting[p], "unit_cost": 40} for p in (env["pb"], env["pa"])])
    await _cross(monkeypatch, pricing, "price_known", priced, _sell(env, env["pa"], env["pb"]))


async def test_many_products_adjusted_at_once_and_a_sale_of_them(monkeypatch):
    env = await _shop()
    said = await shop._call(env, "POST", "/inventory/stock/counts", warehouse_id=str(env["a"]),
                            items=[{"product_id": str(p), "qty": 5} for p in (env["pa"], env["pb"])])
    assert [i["status"] for i in said["items"]] == ["saved", "saved"]

    async def adjust():
        async with _client() as c:
            r = await c.post("/stock/adjustment/bulk", headers=env["h"], json=[
                {"product_id": str(p), "warehouse_id": str(env["a"]), "movement_type": "damage", "qty": 1} for p in (env["pb"], env["pa"])])
        assert r.status_code == 200, r.text

    await _cross(monkeypatch, stock, "_update_stock_balance", adjust(), _sell(env, env["pa"], env["pb"]))


async def test_a_first_count_and_a_sale_of_a_product_with_no_balance_yet(monkeypatch):
    """The count makes the balance rows that are missing; it takes them with the others, in their order."""
    env = await _shop()
    await _sell(env, env["pa"])  # `a` has a balance row, `b` none

    async def count_both():
        said = await shop._call(env, "POST", "/inventory/stock/counts", warehouse_id=str(env["a"]),
                                items=[{"product_id": str(p), "qty": 5} for p in (env["pa"], env["pb"])])
        assert [i["status"] for i in said["items"]] == ["saved", "saved"]

    await _cross(monkeypatch, stock, "get_balance", _sell(env, env["pa"], env["pb"]), count_both())
