"""A completed website order is a sale (M2-20, #590, ADR-022 D4): in the reports, the books and the plan's count
like any other, once, with its delivery apart from the goods, and its stock taken once.

The order of these tests: 2 x 114 (VAT 14% inside) + 50 (exempt) + 57 delivery (VAT inside) = 335. Goods without
VAT 250, delivery 50, VAT 28 + 7. The 3 units cost 60 each."""
import asyncio
import json
import uuid
from decimal import Decimal as D

import pytest
from sqlalchemy import select, text

from app.activities.general.modules.sales.models.sale import Sale, SaleStatus
from app.db.base import AsyncSessionLocal
from app.platform.tenancy import clock
from app.platform.tenancy.context import bind_tenant
from tests.test_reporting import _client
from tests.test_site_order_ledger import (_balances, _entries, _move, _order, _shop, cleanup_db_connections,  # noqa: F401
                                          pytestmark)  # noqa: F401


async def _sql(env, statement: str, **params) -> list:
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        result = await s.execute(text(statement), params)
        rows = list(result.mappings().all()) if result.returns_rows else []
        await s.commit()
        return rows


async def _sales(env) -> list[Sale]:
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        return list((await s.execute(select(Sale).order_by(Sale.created_at, Sale.id))).scalars())


async def _stock(env) -> dict:
    """What is on hand of the two products, and how many movements made it so."""
    rows = await _sql(env, "SELECT product_id, qty FROM stock_balances")
    moves = await _sql(env, "SELECT count(*) AS n FROM stock_movements")
    on_hand = {r["product_id"]: r["qty"] for r in rows}
    return {"taxed": on_hand.get(env["product_id"]), "exempt": on_hand.get(env["exempt_id"]), "moves": moves[0]["n"]}


async def _call(env, method: str, path: str, expect: int = 200, **kw):
    async with _client() as c:
        r = await c.request(method, path, headers=env["h"], **kw)
    assert r.status_code == expect, r.text
    return r.json() if r.content and "json" in r.headers.get("content-type", "") else r


async def _completed(env, **kw) -> tuple[uuid.UUID, Sale]:
    oid = await _order(env, **kw)
    await _move(env, oid, "confirmed")
    await _move(env, oid, "completed")
    return oid, (await _sales(env))[-1]


# ── Completing ───────────────────────────────────────────────────────────────────────────────────

async def test_completing_an_order_makes_its_invoice_and_takes_stock_once():
    env = await _shop()
    before = await _stock(env)
    oid = await _order(env)
    await _move(env, oid, "confirmed")
    taken = await _stock(env)
    assert (taken["taxed"], taken["exempt"], taken["moves"]) == (before["taxed"] - 2, before["exempt"] - 1, before["moves"] + 2)
    assert await _sales(env) == []

    await _move(env, oid, "completed")
    assert await _stock(env) == taken                                   # completing moves no stock
    (sale,) = await _sales(env)
    assert (sale.status, sale.source, sale.order_id, sale.warehouse_id) == ("confirmed", "website", oid, env["warehouse_id"])
    assert sale.invoice_number.startswith("INV-") and sale.shift_id is None and sale.return_of is None
    assert (sale.total, sale.delivery_fee, sale.delivery_tax, sale.tax_amount, sale.net_total) == (
        D("278"), D("57"), D("7"), D("35"), D("335"))
    lines = await _sql(env, "SELECT product_id, qty, unit_price, unit_cost, net_amount, tax_amount FROM sale_items ORDER BY qty DESC")
    assert [(r["product_id"], r["qty"], r["unit_price"], r["unit_cost"], r["net_amount"], r["tax_amount"]) for r in lines] == [
        (env["product_id"], D("2"), D("114"), D("60"), D("200"), D("28")), (env["exempt_id"], D("1"), D("50"), D("60"), D("50"), D("0"))]
    assert [(r["method"], r["amount"]) for r in await _sql(env, "SELECT method, amount FROM sale_payments")] == [("cod", D("335"))]
    assert await _sql(env, "SELECT 1 FROM drawer_transactions") == []   # nobody's drawer took the money


async def test_an_order_completed_straight_from_new_takes_stock_once_too():
    env = await _shop()
    before = await _stock(env)
    await _move(env, await _order(env), "completed")
    assert (await _stock(env))["moves"] == before["moves"] + 2 and len(await _sales(env)) == 1


@pytest.mark.parametrize("stage", ["confirmed", "completed"])
async def test_two_people_moving_one_order_at_once_count_it_once(stage):
    env = await _shop()
    before = await _stock(env)
    oid = await _order(env)
    if stage == "completed":
        await _move(env, oid, "confirmed")
    async with _client() as a, _client() as b:
        answers = await asyncio.gather(*[c.post(f"/site/orders/{oid}/status", json={"status": stage}, headers=env["h"]) for c in (a, b)])
    assert sorted(r.status_code for r in answers) == [200, 409], [r.text for r in answers]
    assert (await _stock(env))["taxed"] == before["taxed"] - 2
    assert len(await _sales(env)) == (1 if stage == "completed" else 0)


async def test_a_coupon_and_the_shops_own_vat_setting():
    """The order's discount is the invoice's. Its prices are what the visitor pays, also in a shop whose own
    prices exclude VAT."""
    env = await _shop()
    await _sql(env, "INSERT INTO store_settings (tenant_id, key, value) VALUES (:t, 'prices_include_vat', 'false') "
                    "ON CONFLICT (tenant_id, key) DO UPDATE SET value = 'false'", t=env["tenant_id"])
    oid = await _order(env)
    await _sql(env, "UPDATE storefront_orders SET discount_amount = 27.80, total_amount = total_amount - 27.80 WHERE id = :o", o=oid)
    await _move(env, oid, "completed")
    (sale,) = await _sales(env)
    assert (sale.discount_amount, sale.net_total) == (D("27.80"), D("307.20"))
    assert (await _balances(env))["cod_receivable"] == D("307.20")

    # The day's discounts have it; whoever completed the order didn't give it.
    today = clock.today().isoformat()
    assert (await _call(env, "GET", "/reports/sales/daily"))["discounts_total"] == "27.80"
    by = await _call(env, "GET", "/reports/sales/by-cashier", params={"from_date": today, "to_date": today})
    assert [(r["invoice_count"], r["discounts_total"]) for r in by] == [(1, "0.00")]


async def test_an_order_that_costs_nothing_is_still_the_websites_not_cash():
    env = await _shop()
    oid = await _order(env, fee="0")
    await _sql(env, "UPDATE storefront_orders SET discount_amount = 278, total_amount = 0 WHERE id = :o", o=oid)
    await _move(env, oid, "completed")
    (sale,) = await _sales(env)
    assert (sale.net_total, sale.paid_amount, sale.payment_method, sale.is_credit, sale.shift_id) == (0, 0, "cod", False, None)
    assert await _sql(env, "SELECT 1 FROM drawer_transactions") == []


async def test_the_invoice_says_which_order_it_is_of_and_who_completed_it():
    env = await _shop()
    oid, sale = await _completed(env)
    assert (sale.from_module, sale.from_record, sale.from_part) == ("website", oid, "sale")
    (order,) = await _sql(env, "SELECT order_number FROM storefront_orders WHERE id = :o", o=oid)
    (row,) = await _sql(env, "SELECT user_id, branch_id, reason, details FROM audit_log WHERE entity_id = :s AND action_type = 'create'", s=sale.id)
    assert (row["user_id"], row["branch_id"]) == (sale.created_by, env["warehouse_id"])
    assert order["order_number"] in row["reason"] and json.loads(row["details"])["from_number"] == order["order_number"]


async def test_without_vat_or_accounting_it_is_a_sale_all_the_same():
    env = await _shop(registered=False, accounting=False)
    await _completed(env)
    (sale,) = await _sales(env)
    assert (sale.net_total, sale.tax_amount, sale.delivery_fee, sale.delivery_tax) == (D("335"), D("0"), D("57"), D("0"))
    assert await _entries(env) == []


async def test_a_line_whose_product_was_deleted_leaves_the_order_where_it_was():
    env = await _shop()
    oid = await _order(env)
    await _move(env, oid, "confirmed")
    await _sql(env, "UPDATE storefront_order_items SET product_id = NULL WHERE tenant_id = :t AND order_id = :o AND quantity = 1",
               t=env["tenant_id"], o=oid)
    assert "صنف معفى" in (await _move(env, oid, "completed", expect=409))["detail"]
    assert await _sales(env) == []
    assert (await _sql(env, "SELECT status FROM storefront_orders WHERE id = :o", o=oid))[0]["status"] == "confirmed"


async def test_clearing_the_sample_data_keeps_a_sample_product_someone_ordered():
    env = await _shop()
    oid = await _order(env)
    await _sql(env, "UPDATE products SET is_demo = true WHERE tenant_id = :t", t=env["tenant_id"])
    await _sql(env, "DELETE FROM stock_movements WHERE tenant_id = :t", t=env["tenant_id"])
    await _sql(env, "DELETE FROM stock_balances WHERE tenant_id = :t", t=env["tenant_id"])
    plan = await _call(env, "GET", "/platform/samples/plan")
    await _call(env, "POST", "/platform/wipe-demo", json={"token": plan["token"]})
    left = await _sql(env, "SELECT count(*) AS n FROM storefront_order_items WHERE order_id = :o AND product_id IS NOT NULL", o=oid)
    assert left[0]["n"] == 2


async def test_it_counts_toward_the_plans_invoices_and_the_limit_never_stops_it(monkeypatch):
    from app.platform.billing.services import plan_gating

    real = plan_gating.get_plan_limits
    monkeypatch.setattr(plan_gating, "get_plan_limits", lambda plan: {**real(plan), "max_monthly_sales": 1})
    env = await _shop()
    for n in (1, 2):  # the second is past the limit
        await _completed(env)
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, env["tenant_id"])
            assert await plan_gating.monthly_invoice_count(s, env["tenant_id"]) == n


# ── Taking it back ───────────────────────────────────────────────────────────────────────────────

async def test_taking_the_order_back_cancels_the_invoice_and_the_goods_come_back_once():
    env = await _shop()
    before = await _stock(env)
    oid, first = await _completed(env)
    out = await _stock(env)
    await _move(env, oid, "out_for_delivery", internal_note="العميل ما استلمش")
    assert [s.status for s in await _sales(env)] == ["cancelled"]
    assert await _stock(env) == out and await _balances(env) == {}      # the goods are still with the courier

    await _move(env, oid, "completed")
    sales = await _sales(env)
    assert [s.status for s in sales] == ["cancelled", "confirmed"] and sales[0].invoice_number != sales[1].invoice_number

    await _move(env, oid, "out_for_delivery", internal_note="رجع")
    await _move(env, oid, "cancelled")
    after = await _stock(env)
    assert (after["taxed"], after["exempt"]) == (before["taxed"], before["exempt"])
    assert await _balances(env) == {} and {s.status for s in await _sales(env)} == {"cancelled"}


async def test_the_invoice_is_cancelled_through_its_order_only():
    env = await _shop()
    _oid, sale = await _completed(env)
    stock = await _stock(env)
    refused = await _call(env, "PUT", f"/sales/{sale.id}/cancel", expect=400)
    assert "طلبات الموقع" in refused["detail"]
    assert (await _sales(env))[0].status == "confirmed" and await _stock(env) == stock


# ── Returns ──────────────────────────────────────────────────────────────────────────────────────

async def test_a_full_return_puts_the_goods_back_and_refunds_goods_and_delivery():
    env = await _shop()
    before = await _stock(env)
    oid, sale = await _completed(env)
    await _call(env, "POST", f"/sales/{sale.id}/return")
    after = await _stock(env)
    assert (after["taxed"], after["exempt"]) == (before["taxed"], before["exempt"])
    back = next(s for s in await _sales(env) if s.return_of)
    assert (back.source, back.order_id, back.net_total, back.delivery_fee, back.delivery_tax, back.tax_amount) == (
        "website", None, D("335"), D("57"), D("7"), D("35"))
    assert [(r["method"], r["amount"]) for r in await _sql(env, "SELECT method, amount FROM sale_payments WHERE sale_id = :s", s=back.id)] == [
        ("cod", D("335"))]
    async with AsyncSessionLocal() as s:                                # the books: nothing left to collect, no income
        await bind_tenant(s, env["tenant_id"])
        left = {r.role: r.bal for r in (await s.execute(text(
            "SELECT a.role, SUM(l.debit - l.credit) AS bal FROM acc_lines l JOIN acc_accounts a ON a.id = l.account_id "
            "JOIN acc_entries e ON e.id = l.entry_id WHERE e.source_type IN ('sale', 'sale_return') GROUP BY a.role"))).all() if r.bal}
    assert left == {"sales": D("-250.00"), "sales_returns": D("250.00")}
    # The goods are back already: the order can't go back a step and be cancelled, which would return them again.
    refused = await _move(env, oid, "out_for_delivery", expect=400, internal_note="مرتجع")
    assert sale.invoice_number in refused["detail"] and await _stock(env) == after


@pytest.mark.parametrize("registered", [True, False])
async def test_a_partial_return_refunds_goods_only_and_the_rest_adds_up(registered):
    env = await _shop(registered=registered)
    _oid, sale = await _completed(env)
    one = {"items": [{"product_id": str(env["product_id"]), "qty": 1}]}
    await _call(env, "POST", f"/sales/{sale.id}/partial-return", json=one)
    part = [s for s in await _sales(env) if s.return_of]
    assert [(s.net_total, s.delivery_fee) for s in part] == [(D("114"), D("0"))]
    # Every last product by hand: goods only, the delivery was made.
    rest = {"items": [{"product_id": str(env["product_id"]), "qty": 1}, {"product_id": str(env["exempt_id"]), "qty": 1}]}
    await _call(env, "POST", f"/sales/{sale.id}/partial-return", json=rest)
    returns = [s for s in await _sales(env) if s.return_of]
    assert sum(s.net_total for s in returns) == D("278") and not any(s.delivery_fee for s in returns)
    # "Return everything" after that refunds the delivery, and then there is nothing left.
    await _call(env, "POST", f"/sales/{sale.id}/return")
    sales = await _sales(env)
    assert sum(s.net_total for s in sales if s.return_of) == D("335") and next(s for s in sales if not s.return_of).returns_total == D("335")
    await _call(env, "POST", f"/sales/{sale.id}/return", expect=400)


# ── Reports ──────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("accounting", [True, False])
async def test_the_reports_show_goods_and_delivery_apart(accounting):
    env = await _shop(accounting=accounting)
    await _completed(env)
    today = clock.today()
    span = {"from_date": today.isoformat(), "to_date": today.isoformat()}

    day = await _call(env, "GET", "/reports/sales/daily")
    assert {k: day[k] for k in ("total_sales", "goods_sales", "delivery_sales", "tax_total", "website_sales")} == {
        "total_sales": "300.00", "goods_sales": "250.00", "delivery_sales": "50.00", "tax_total": "35.00", "website_sales": "300.00"}
    assert (day["invoice_count"], day["website_invoice_count"], day["total_items"]) == (1, 1, 3.0)

    top = await _call(env, "GET", "/reports/sales/top-products", params=span)
    assert sorted(p["revenue"] for p in top) == ["200.00", "50.00"]      # no delivery on a product

    profit = await _call(env, "GET", "/reports/profit", params=span)
    assert profit["source"] == ("ledger" if accounting else "operations")
    assert {k: profit[k] for k in ("total_revenue", "total_cogs", "gross_profit", "other_income", "net_profit")} == {
        "total_revenue": "250.00", "total_cogs": "180.00", "gross_profit": "70.00", "other_income": "50.00", "net_profit": "120.00"}
    assert profit["gross_margin"] == 28.0                                # 70 of 250: the goods' own

    flow = await _call(env, "GET", "/reports/cash-flow", params=span)
    assert flow["total_in"] == "0.00"                                    # still to collect from the courier

    await _call(env, "POST", f"/sales/{(await _sales(env))[0].id}/return")
    day = await _call(env, "GET", "/reports/sales/daily")
    assert (day["total_sales"], day["goods_sales"], day["delivery_sales"], day["returns_total"]) == ("0.00", "0.00", "0.00", "300.00")


async def test_the_companys_overview_keeps_the_goods_margin():
    env = await _shop(accounting=False)
    await _completed(env)
    out = await _call(env, "GET", "/admin/overview")
    assert {k: out["summary"][k] for k in ("total_revenue", "total_profit", "profit_margin")} == {
        "total_revenue": "300.00", "total_profit": "70.00", "profit_margin": 28.0}
    branch = next(b for b in out["branches"] if b["id"] == str(env["warehouse_id"]) or str(b["id"]) == str(env["warehouse_id"]))
    assert (branch["revenue"], branch["delivery"], branch["cash_sales"]) == ("300.00", "50.00", "0.00")


async def test_the_vat_report_has_the_deliverys_vat():
    env = await _shop()
    await _completed(env)
    report = await _call(env, "GET", "/accounting/vat-report")
    standard = next(r for r in report["by_code"]["sales"] if r["tax_code"] == "standard")
    assert (D(str(standard["taxable"])), D(str(standard["tax"]))) == (D("250"), D("35"))   # 200 + 50, 28 + 7
    assert D(str(report["output"]["sales"])) == D("35")


async def test_the_finance_page_shows_what_is_still_to_collect():
    env = await _shop(accounting=False)
    await _completed(env)
    today = clock.today().isoformat()
    s = (await _call(env, "GET", "/reports/ledger", params={"from_date": today, "to_date": today}))["summary"]
    assert (s["total_sales"], s["cash_sales"], s["cod_sales"], s["cash_closing"]) == (335.0, 0.0, 335.0, 0.0)


# ── The sales screen and the documents ───────────────────────────────────────────────────────────

async def test_the_sales_screen_shows_and_filters_the_source():
    env = await _shop()
    oid, sale = await _completed(env)
    number = (await _sql(env, "SELECT order_number FROM storefront_orders WHERE id = :o", o=oid))[0]["order_number"]
    row = (await _call(env, "GET", "/sales/page", params={"source": "website"}))["items"][0]
    assert (row["id"], row["source"], row["order_number"], row["customer_name"]) == (str(sale.id), "website", number, "منى")
    assert (D(row["delivery_fee"]), D(row["net_total"])) == (D("57"), D("335"))
    assert (await _call(env, "GET", "/sales/page", params={"source": "till"}))["total"] == 0
    for term in (number, "منى"):
        assert (await _call(env, "GET", "/sales/page", params={"search": term}))["total"] == 1
    cards = await _call(env, "GET", "/sales/summary")
    assert (D(cards["net_sales"]), D(cards["delivery_sales"])) == (D("300"), D("50"))
    one = await _call(env, "GET", f"/sales/{sale.id}")
    assert (one["source"], one["order_number"], one["customer_name"]) == ("website", number, "منى")


async def test_the_printed_invoice_adds_up_with_its_delivery():
    env = await _shop()
    _oid, sale = await _completed(env)
    token = (await _call(env, "POST", "/auth/print-token"))["token"]
    for path, delivery in ((f"/print/sale/{sale.id}?", "التوصيل"), (f"/print/receipt/{sale.id}?", "التوصيل"),
                           (f"/print/receipt/{sale.id}?lang=en&", "Delivery")):
        async with _client() as c:
            page = (await c.get(f"{path}token={token}")).text
        assert delivery in page and "منى" in page, path
    assert "57.00" in page and "On delivery" in page and "335.00" in page


async def test_its_whatsapp_message_goes_to_who_ordered_with_all_they_pay():
    env = await _shop()
    oid, sale = await _completed(env)
    order = (await _sql(env, "SELECT customer_name, customer_phone FROM storefront_orders WHERE id = :o", o=oid))[0]
    m = await _call(env, "GET", f"/invoices/{sale.id}/messages")
    assert m["whatsapp"] and m["whatsapp"].endswith(order["customer_phone"].lstrip("0"))
    assert order["customer_name"] in m["items"][0]["text"] and "335" in m["items"][0]["text"]


# ── Orders completed before ──────────────────────────────────────────────────────────────────────

async def _completed_before(env) -> uuid.UUID:
    """As the release before left a completed order: its own entry in the books, and no invoice."""
    from app.activities.general.modules.accounting.posting.common import role
    from app.activities.general.modules.accounting.services.posting import active_source, cr, dr, post, today

    oid = await _order(env)
    await _move(env, oid, "confirmed")
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        t = env["tenant_id"]
        _none, source_id = await active_source(s, t, "site_order", str(oid), "complete")
        await post(s, t, "site_order", source_id, "complete", today(), [
            dr(await role(s, t, "cod_receivable"), D("335")), cr(await role(s, t, "sales"), D("250")),
            cr(await role(s, t, "delivery_income"), D("50")), cr(await role(s, t, "vat_output"), D("35"))], memo="طلب موقع قديم")
        await s.execute(text("UPDATE storefront_orders SET status = 'completed', payment_status = 'paid' WHERE id = :o"), {"o": oid})
        await s.commit()
    return oid


async def _to_collect(env) -> D:
    return (await _sql(env, "SELECT COALESCE(SUM(l.debit - l.credit), 0) AS bal FROM acc_lines l "
                            "JOIN acc_accounts a ON a.id = l.account_id WHERE a.role = 'cod_receivable'"))[0]["bal"]


async def test_an_order_completed_before_stays_out_until_it_is_completed_again():
    env = await _shop()
    oid = await _completed_before(env)
    assert (await _call(env, "GET", "/reports/sales/daily"))["total_sales"] == "0.00" and await _to_collect(env) == D("335")
    await _move(env, oid, "out_for_delivery", internal_note="يتحسب من الأول")
    assert await _to_collect(env) == D("0")
    await _move(env, oid, "completed")
    assert len(await _sales(env)) == 1 and await _to_collect(env) == D("335")      # in the books once


async def test_an_old_entry_never_stands_next_to_the_invoice():
    """Taken back while accounting was off, its old entry still stands: the invoice replaces it."""
    env = await _shop()
    oid = await _completed_before(env)
    await _sql(env, "UPDATE storefront_orders SET status = 'out_for_delivery' WHERE id = :o", o=oid)
    await _move(env, oid, "completed")
    assert await _to_collect(env) == D("335")


async def test_the_database_refuses_a_second_live_invoice():
    from sqlalchemy.exc import IntegrityError

    env = await _shop()
    oid, sale = await _completed(env)
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        s.add(Sale(invoice_number="INV-TWICE", tenant_id=env["tenant_id"], warehouse_id=sale.warehouse_id, cashier_id=sale.cashier_id,
                   status=SaleStatus.confirmed, order_id=oid))
        with pytest.raises(IntegrityError):
            await s.flush()


# ── Sales turned off ────────────────────────────────────────────

async def _modules(env, *, without=()) -> None:
    kept = [m for m in ("sales", "pos", "shifts", "inventory", "finance", "contacts", "purchases", "website", "accounting") if m not in without]
    await _sql(env, "UPDATE tenants SET active_modules = CAST(:m AS jsonb) WHERE id = :t", m=json.dumps(kept), t=env["tenant_id"])


async def _as_it_stands(env, oid) -> tuple:
    """All a refused move must leave as it was: the order, its history, the goods, the invoice and the books."""
    (order,) = await _sql(env, "SELECT status, payment_status FROM storefront_orders WHERE id = :o", o=oid)
    (moves,) = await _sql(env, "SELECT count(*) AS n FROM record_stage_events WHERE record_id = :o", o=oid)
    return (dict(order), moves["n"], await _stock(env), [(s.id, s.status) for s in await _sales(env)], len(await _entries(env)))


@pytest.mark.parametrize("stage", ["pending", "confirmed"])
async def test_with_sales_off_an_order_is_not_completed_and_nothing_changes(stage):
    """It answered 200 and showed "paid", with no invoice (r695)."""
    env = await _shop()
    oid = await _order(env)
    if stage != "pending":
        await _move(env, oid, stage)
    before = await _as_it_stands(env, oid)
    await _modules(env, without=["sales"])
    refused = await _move(env, oid, "completed", expect=409)
    assert "«إدارة المبيعات والفوترة»" in refused["detail"] and "«الوحدات» في الإعدادات" in refused["detail"], refused
    assert "“Sales & Invoicing”" in refused["detail_en"] and "Settings › Modules" in refused["detail_en"], refused
    assert await _as_it_stands(env, oid) == before and before[0]["payment_status"] == "unpaid"

    await _modules(env)
    await _move(env, oid, "completed")
    assert [s.order_id for s in await _sales(env)] == [oid]


@pytest.mark.parametrize("accounting", [True, False])
async def test_with_sales_off_a_completed_order_is_not_taken_back(accounting):
    """Its invoice would stay, and the goods come back if it is then cancelled. Accounting listens to this too, and
    its answer isn't enough."""
    env = await _shop()
    oid, _sale = await _completed(env)
    before = await _as_it_stands(env, oid)
    await _modules(env, without=["sales"] if accounting else ["sales", "accounting"])
    await _move(env, oid, "out_for_delivery", expect=409, note="رجعت")
    assert await _as_it_stands(env, oid) == before

    await _modules(env)
    await _move(env, oid, "out_for_delivery", note="رجعت")
    assert [s.status for s in await _sales(env)] == ["cancelled"]


async def test_the_rest_of_an_orders_way_needs_no_sales():
    env = await _shop()
    await _modules(env, without=["sales"])
    oid = await _order(env)
    await _move(env, oid, "confirmed")
    await _move(env, oid, "cancelled", note="العميل لغى")


# ── Completed without an invoice, before that was refused ───────

async def _lost(env, monkeypatch) -> uuid.UUID:
    """An order completed while Sales was off, as it went before: its event reached nobody."""
    from app.framework import events

    oid = await _order(env)
    await _move(env, oid, "confirmed")
    with monkeypatch.context() as m:
        m.setattr(events, "_listeners", lambda: {})
        await _move(env, oid, "completed")
    assert await _sales(env) == []
    return oid


async def test_the_owner_sees_those_orders_and_makes_each_invoice(monkeypatch):
    env = await _shop()
    oid, other = await _lost(env, monkeypatch), await _lost(env, monkeypatch)
    await _order(env)  # still open: not one of them
    stock = await _stock(env)
    listed = await _call(env, "GET", "/sales/orders-without-invoice")
    assert {(r["id"], r["total_amount"]) for r in listed} == {(str(oid), "335.00"), (str(other), "335.00")}
    assert all(r["order_number"] and r["completed_at"] for r in listed) and await _sales(env) == []  # reading makes none

    made = await _call(env, "POST", f"/sales/orders-without-invoice/{oid}")
    (sale,) = await _sales(env)
    assert (sale.order_id, sale.net_total, sale.source, made["invoice_number"]) == (oid, D("335"), "website", sale.invoice_number)
    assert await _stock(env) == stock and (await _balances(env))["cod_receivable"] == D("335")
    assert [r["id"] for r in await _call(env, "GET", "/sales/orders-without-invoice")] == [str(other)]

    await _call(env, "POST", f"/sales/orders-without-invoice/{oid}", expect=409)  # it has one now
    assert len(await _sales(env)) == 1


async def test_a_sale_the_shop_recorded_itself_leaves_the_list_and_can_come_back(monkeypatch):
    env = await _shop()
    oid = await _lost(env, monkeypatch)
    path = f"/sales/orders-without-invoice/{oid}"
    said = await _call(env, "POST", f"{path}/by-hand")
    assert said["by_hand_by"] and said["by_hand_at"]
    assert await _call(env, "POST", f"{path}/by-hand") == said  # pressed twice: said once
    assert [r["by_hand_at"] for r in await _call(env, "GET", "/sales/orders-without-invoice")] == [said["by_hand_at"]]
    await _call(env, "POST", path, expect=409)                  # so it isn't sold twice
    assert await _sales(env) == []

    assert (await _call(env, "DELETE", f"{path}/by-hand"))["by_hand_at"] is None
    trail = await _sql(env, "SELECT action_type, user_id, user_name, reason FROM audit_log WHERE entity_type = 'site_order' ORDER BY created_at")
    assert [r["action_type"] for r in trail] == ["sale_by_hand", "sale_by_hand_undone"]
    assert all(r["user_id"] and r["user_name"] and "طلب الموقع" in r["reason"] for r in trail)
    await _call(env, "POST", path)
    assert len(await _sales(env)) == 1


async def test_an_open_order_gets_no_invoice_that_way():
    env = await _shop()
    oid = await _order(env)
    await _move(env, oid, "confirmed")
    await _call(env, "POST", f"/sales/orders-without-invoice/{oid}", expect=409)
    await _call(env, "POST", f"/sales/orders-without-invoice/{uuid.uuid4()}", expect=404)
    assert await _sales(env) == []


async def test_an_order_completed_before_the_release_is_not_one_of_them():
    """The books have it already, and no invoice is made for it (ADR-022 D4)."""
    env = await _shop()
    await _completed_before(env)
    assert await _call(env, "GET", "/sales/orders-without-invoice") == []
