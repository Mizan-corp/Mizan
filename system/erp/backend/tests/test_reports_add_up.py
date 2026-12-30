"""What the sales reports read once and add up, against figures worked out by hand: an invoice discount beside a line's, a
website order with its delivery, a return, goods with no cost, and documents whose lines keep no value of their own (from
before VAT was stored, or a clinic's), which take their share of the invoice's discount."""
import uuid
from datetime import datetime
from decimal import Decimal

from app.activities.general.modules.inventory.models.product import Product
from app.activities.general.modules.reporting.scope import TZ
from app.activities.general.modules.sales.models.sale import Sale, SaleItem
from app.db.base import AsyncSessionLocal
from app.platform.tenancy.context import bind_tenant
from tests.test_reporting import _auth, _client, _scenario, cleanup_db_connections, pytestmark  # noqa: F401

D = Decimal
DAY = "2025-03-10"


async def _documents() -> dict:
    """A day long before _scenario's: «صنف» costs 60, «بلا تكلفة» nothing in branch 1 and 30 in branch 2."""
    env = await _scenario()
    t, here, there, cashier, manager = env["tenant_id"], env["warehouse_id"], env["warehouse2_id"], env["users"]["cashier"], env["users"]["manager"]
    a, b = env["product_id"], uuid.uuid4()
    at = datetime.fromisoformat(f"{DAY}T12:00").replace(tzinfo=TZ)

    def document(number: str, branch, seller, net: str, *lines: tuple, **more) -> Sale:
        return Sale(id=uuid.uuid4(), tenant_id=t, invoice_number=f"{number}-{t.hex[:6]}", warehouse_id=branch, cashier_id=seller, created_at=at,
                    total=D(net), net_total=D(net), paid_amount=D(net), **{"status": "confirmed", "sale_mode": "retail", "payment_method": "cash", **more},
                    items=[SaleItem(tenant_id=t, product_id=p, qty=D(qty), unit_price=D(price), discount=D(off), unit_cost=D(cost),
                                    net_amount=value and D(value)) for p, qty, price, off, cost, value in lines])

    async with AsyncSessionLocal() as s:
        await bind_tenant(s, t)
        s.add(Product(id=b, tenant_id=t, name="بلا تكلفة", code=f"N-{t.hex[:6]}", retail_price=D("50"), cost_price=D("0"), stock_status="tracked", is_active=True))
        await s.flush()
        first = document("A1", here, cashier, "216", (a, "2", "100", "10", "60", "171"), (b, "1", "50", "0", "0", "45"), discount_amount=D("24"))
        old = document("A2", there, manager, "162", (a, "1", "100", "0", "60", None), (b, "2", "50", "20", "30", None), discount_amount=D("18"), is_credit=True)
        s.add_all([first, old, document("A3", here, cashier, "135", (a, "1", "100", "5", "60", "95"), source="website", delivery_fee=D("40"))])
        await s.flush()
        s.add_all([document("R1", here, cashier, "85.50", (a, "1", "100", "5", "60", "85.50"), status="returned", return_of=first.id),
                   document("R2", there, manager, "36", (b, "1", "50", "10", "30", None), discount_amount=D("4"), status="returned", return_of=old.id)])
        await s.commit()
    return {**env, "a": str(a), "b": str(b), "here": str(here), "there": str(there)}


async def test_every_report_of_the_day_adds_up_to_its_documents():
    env = await _documents()
    span = {"from_date": DAY, "to_date": DAY}
    async with _client() as c:
        async def read(path: str, who: str = "manager", **params):
            r = await c.get(path, params=params or span, headers=_auth(env["users"][who], env["tenant_id"]))
            assert r.status_code == 200, r.text
            return r.json()

        by = {r["cashier_name"]: r for r in await read("/reports/sales/by-cashier")}
        top = {r["product_id"]: (r["qty"], r["revenue"]) for r in await read("/reports/sales/top-products")}
        daily = await read("/reports/sales/daily", target_date=DAY)
        overview = await read("/admin/overview")
        profit = await read("/reports/profit")
        mine_by = await read("/reports/sales/by-cashier", "clerk")
        mine_top = {r["product_id"]: (r["qty"], r["revenue"]) for r in await read("/reports/sales/top-products", "clerk")}

    def cashier(row: dict) -> tuple:
        return row["invoice_count"], row["gross_sales"], row["returns_total"], row["total_sales"], row["discounts_total"]

    # The website's discount is no cashier's: 24 + 10 less the return's 5. The other branch's: 18 + 20 less 4 + 10.
    assert {who: cashier(row) for who, row in by.items()} == {
        "cashier": (2, "351.00", "85.50", "265.50", "29.00"), "manager": (1, "162.00", "36.00", "126.00", "24.00")}
    assert daily["discounts_total"] == "58.00"  # theirs, and the website's 5
    # The old invoice's 18 over 100 and 80: 90 and 72. Its return's 4 off its one line: 36.
    assert top == {env["a"]: (3.0, "270.50"), env["b"]: (2.0, "81.00")}

    of = {str(b["id"]): b for b in overview["branches"]}
    figures = ("invoice_count", "revenue", "delivery", "gross_profit", "credit_sales", "cash_sales", "uncosted_sales")
    assert [of[env["here"]][k] for k in figures] == [2, "265.50", "40.00", "105.50", "0.00", "265.50", "45.00"]
    assert [of[env["there"]][k] for k in figures] == [1, "126.00", "0.00", "36.00", "162.00", "-36.00", "0.00"]
    assert (overview["summary"]["total_revenue"], overview["summary"]["total_profit"]) == ("391.50", "141.50")
    assert (overview["uncosted"]["sales"], overview["uncosted"]["products"]) == ("45.00", 1)
    assert (profit["total_cogs"], profit["gross_profit"], profit["uncosted"]["sales"]) == ("210.00", "141.50", "45.00")

    # Who works in the first branch gets its lines only.
    assert [cashier(row) for row in mine_by] == [(2, "351.00", "85.50", "265.50", "29.00")]
    assert mine_top == {env["a"]: (2.0, "180.50"), env["b"]: (1.0, "45.00")}


async def test_a_branch_that_sold_nothing_is_in_the_overview_at_zero():
    env = await _scenario()
    async with _client() as c:
        r = (await c.get("/admin/overview", params={"from_date": DAY, "to_date": DAY}, headers=_auth(env["users"]["manager"], env["tenant_id"]))).json()
    assert {(b["invoice_count"], b["revenue"], b["gross_profit"], b["cash_sales"]) for b in r["branches"]} == {(0, "0.00", "0.00", "0.00")}
    assert len(r["branches"]) == 2 and r["uncosted"]["sales"] == "0.00"
