"""What v193 keeps with a sale: the cash the customer handed over (so the receipt can say the change), and the
order its lines were added in."""
import os
import uuid
from decimal import Decimal as D

import pytest

from app.activities.general.modules.contacts.models.party import Customer
from app.activities.general.modules.finance.models.payment_wallet import PaymentWallet
from app.activities.general.modules.inventory.models.product import Product
from app.activities.general.modules.sales.schemas import SaleCreate, SaleItemCreate, SplitPaymentItem, UpdateSale, UpdateSaleItem
from app.activities.general.modules.sales.services import sales as sales_service
from app.db.base import AsyncSessionLocal
from app.platform.tenancy.context import current_tenant_id
from tests.test_print_receipt import cleanup_db_connections, words  # noqa: F401
from tests.test_reporting import _client, _scenario, _sql, _token

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

NAMES = ["شاي", "أرز", "سكر", "زيت", "عدس"]


async def _shop() -> dict:
    """Five untracked products at 10, sold by the manager at the second branch in the reverse of their ids' order."""
    env = await _scenario()
    t, ids = env["tenant_id"], sorted((uuid.uuid4() for _ in NAMES), key=str, reverse=True)
    wallet, customer = uuid.uuid4(), uuid.uuid4()
    current_tenant_id.set(t)
    async with AsyncSessionLocal() as s:
        s.add_all([Product(id=i, tenant_id=t, name=n, retail_price=D("10"), wholesale_price=D("10"), cost_price=D("5"),
                           stock_status="untracked") for i, n in zip(ids, NAMES, strict=True)])
        s.add(PaymentWallet(id=wallet, tenant_id=t, name="محفظة الدرج", type="vodafone_cash"))
        s.add(Customer(id=customer, tenant_id=t, name="كريم"))
        await s.commit()
    manager = env["users"]["manager"]
    return {**env, "ids": ids, "wallet": wallet, "customer": customer, "manager": manager,
            "print": _token(manager, t, scope="print"), "headers": {"Authorization": f"Bearer {_token(manager, t)}"}}


def _cart(env, **kw) -> SaleCreate:
    return SaleCreate(warehouse_id=env["warehouse2_id"], items=[
        SaleItemCreate(product_id=i, qty=D("1"), unit_price=D("10")) for i in env["ids"]], **kw)


async def _printed(env, sale, what: str = "receipt", lang: str = "ar") -> str:
    async with _client() as c:
        r = await c.get(f"/sales/{sale}/{what}", params={"token": env["print"], "lang": lang})
        assert r.status_code == 200, r.text[:300]
        return words(r.text)


# what the till sends for a sale of 50 (paid_amount, payment lines, more) -> the cash handed over, the change
HANDED = {
    "a note of 200": ({"paid_amount": "200"}, "200", "150"),
    "the exact total": ({"paid_amount": "50"}, "50", "0"),
    "nobody said": ({}, None, None),
    "nothing": ({"paid_amount": "0"}, None, None),
    "piastres let go": ({"paid_amount": "49.50"}, "49.50", "0"),
    "cash and a wallet": ({"paid_amount": "70", "payments": [("cash", "30"), ("wallet", "20")]}, "50", "20"),
    "two cash lines": ({"paid_amount": "100", "payments": [("cash", "10"), ("cash", "40")]}, "100", "50"),
    "only a wallet": ({"paid_amount": "50", "payments": [("wallet", "50")]}, None, None),
    "less than its lines": ({"paid_amount": "20", "payments": [("cash", "50")]}, None, None),
    "a first payment, the rest on credit": ({"paid_amount": "20", "is_credit": True, "payment_method": "credit"}, "20", "0"),
    "split with credit": ({"paid_amount": "30", "is_credit": True, "payments": [("cash", "10"), ("wallet", "20"), ("credit", "20")]}, "10", "0"),
    "split with credit, counted in": ({"paid_amount": "50", "is_credit": True, "payments": [("cash", "10"), ("wallet", "20"), ("credit", "20")]}, "10", "0"),
}


async def test_the_cash_handed_over_is_kept_and_the_receipt_says_the_change():
    env = await _shop()
    for name, (sent, received, change) in HANDED.items():
        sent = dict(sent)
        if "payments" in sent:
            sent["payments"] = [SplitPaymentItem(method=m, amount=D(a), wallet_id=env["wallet"] if m == "wallet" else None) for m, a in sent["payments"]]
        async with AsyncSessionLocal() as s:
            sale = await sales_service.create_sale(s, _cart(env, customer_id=env["customer"] if sent.get("is_credit") else None, **sent), env["manager"])
        got = (await _sql(env, "SELECT SUM(cash_received), SUM(cash_received - amount), SUM(amount) FROM sale_payments WHERE sale_id = :id", id=sale.id))[0]
        assert got[:2] == (received and D(received), change and D(change)), name
        assert got[2] == sale.net_total, f"{name}: the payment lines are still what the sale cost"
        ar, en = await _printed(env, sale.id), await _printed(env, sale.id, lang="en")
        if D(change or 0):
            assert f"كاش {D(received):.2f}" in ar and f"الباقي لك {D(change):.2f}" in ar and f"Your change {D(change):.2f}" in en, name
        else:
            assert "الباقي لك" not in ar and "Your change" not in en, name
        assert "الباقي لك" not in await _printed(env, sale.id, "document"), "an invoice says what was paid"


async def test_the_drawer_the_sale_and_its_return_count_what_stayed():
    env = await _shop()
    async with AsyncSessionLocal() as s:
        sale = await sales_service.create_sale(s, _cart(env, paid_amount=D("200")), env["manager"])
        assert (sale.paid_amount, sale.net_total) == (D("50"), D("50"))
    assert (await _sql(env, "SELECT SUM(amount) FROM drawer_transactions WHERE ref_id = :id", id=sale.id))[0][0] == D("50")
    async with AsyncSessionLocal() as s:
        await sales_service.return_sale(s, sale.id, env["manager"])
    back = (await _sql(env, "SELECT p.amount, p.cash_received, s.id FROM sale_payments p JOIN sales s ON s.id = p.sale_id WHERE s.return_of = :id", id=sale.id))[0]
    assert back[:2] == (D("50"), None)
    assert "الباقي لك" not in await _printed(env, back[2])


async def _order(env, sale) -> None:
    """The five lines stand in the order they were added: on the screen and on both papers."""
    async with _client() as c:
        r = await c.get(f"/sales/{sale}", headers=env["headers"])
        assert r.status_code == 200, r.text[:300]
        assert [i["product_name"] for i in r.json()["items"]] == NAMES
    for what in ("receipt", "document"):
        said = await _printed(env, sale, what)
        at = [said.index(n) for n in NAMES]
        assert at == sorted(at), (what, said)


async def test_lines_keep_the_order_they_were_added_in():
    env = await _shop()
    async with AsyncSessionLocal() as s:
        sold = (await sales_service.create_sale(s, _cart(env), env["manager"])).id
    async with AsyncSessionLocal() as s:
        await sales_service.return_sale(s, sold, env["manager"])
    async with AsyncSessionLocal() as s:
        draft = (await sales_service.create_draft_sale(s, _cart(env), env["manager"])).id
    async with AsyncSessionLocal() as s:
        quotation = (await sales_service.create_quotation(s, _cart(env), env["manager"])).id
    for sale in (sold, (await _sql(env, "SELECT id FROM sales WHERE return_of = :id", id=sold))[0][0], draft, quotation):
        await _order(env, sale)

    # Edited, its lines are in the order of the edit.
    async with AsyncSessionLocal() as s:
        await sales_service.update_quotation(s, quotation, UpdateSale(items=[
            UpdateSaleItem(product_id=i, qty=D("2"), unit_price=D("10")) for i in reversed(env["ids"])]), env["manager"])
    said = await _printed(env, quotation, "document")
    at = [said.index(n) for n in reversed(NAMES)]
    assert at == sorted(at), said


async def test_a_sale_from_before_still_opens_and_prints():
    env = await _shop()
    async with AsyncSessionLocal() as s:
        sale = (await sales_service.create_sale(s, _cart(env, paid_amount=D("200")), env["manager"])).id
    await _sql(env, "UPDATE sale_items SET line_no = NULL WHERE tenant_id = :t AND sale_id = :id", t=env["tenant_id"], id=sale)
    await _sql(env, "UPDATE sale_payments SET cash_received = NULL WHERE tenant_id = :t AND sale_id = :id", t=env["tenant_id"], id=sale)
    said = await _printed(env, sale)
    assert all(n in said for n in NAMES) and "كاش 50.00" in said and "الباقي لك" not in said
