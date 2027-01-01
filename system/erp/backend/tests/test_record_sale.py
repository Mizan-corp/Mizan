"""A module makes a sale through the function the till's own sales go through (sales/services/record.py), against
the database. The caller here stands for a repair, a visit or a table: it names its record and commits itself."""
import asyncio
import json
import uuid
from datetime import UTC, datetime
from decimal import Decimal as D

import pytest
from fastapi import HTTPException
from sqlalchemy import text

from app.activities.general.modules.inventory.models.product import Product
from app.activities.general.modules.inventory.models.stock import MovementType
from app.activities.general.modules.inventory.services.stock import apply_movement, first_costs
from app.activities.general.modules.sales.schemas import SaleCreate, SaleItemCreate
from app.activities.general.modules.sales.services import papers
from app.activities.general.modules.sales.services import sales as sales_service
from app.activities.general.modules.sales.services.record import Agreed, AlreadyBilled, Buyer, Line, Payment, Source, record_sale, undo_sale
from app.db.base import AsyncSessionLocal
from app.platform.auth.models.user import User
from app.platform.auth.security import hash_password
from app.platform.tenancy import clock
from app.platform.tenancy.context import bind_tenant
from tests.conftest import give_roles
from tests.test_accounting_vat import _env as _books
from tests.test_money_flows_sales import _env, _expected_cash, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_reporting import _auth, _client

CASH = [Payment("cash")]


def _ticket(part: str = "sale") -> Source:
    return Source("repairs", uuid.uuid4(), part)


async def _in_shop(env, work, *, commit=True):
    """`work(session)` in one transaction of the shop, as a module's route runs."""
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        out = await work(s)
        await (s.commit() if commit else s.rollback())
        return out


async def _record(env, lines=None, *, who="cashier_id", commit=True, **kw):
    kw = {"source": _ticket(), "request": uuid.uuid4(), "payments": CASH, "branch": env["warehouse_id"], **kw}
    lines = lines if lines is not None else [Line(env["product_id"], D("2"), D("100"))]

    async def work(s):
        user = await s.get(User, env[who])
        return await record_sale(s, user=user, lines=lines, **kw)
    return await _in_shop(env, work, commit=commit)


async def _refused(status: int, says: str, call) -> None:
    with pytest.raises(HTTPException) as e:
        await call
    assert (e.value.status_code, says in e.value.detail) == (status, True), e.value.detail


async def _sql(env, statement: str, **params) -> list:
    return await _in_shop(env, lambda s: _rows(s, statement, params))


async def _rows(s, statement, params) -> list:
    result = await s.execute(text(statement), params)
    return list(result.all()) if result.returns_rows else []


async def _state(env) -> dict:
    """Everything a sale touches."""
    (stock,), (owed,), (wallet,) = [(await _sql(env, q))[0] for q in (
        "SELECT COALESCE(SUM(qty), 0) FROM stock_balances", "SELECT SUM(balance) FROM customers", "SELECT SUM(balance) FROM payment_wallets")]
    counts = [(await _sql(env, f"SELECT count(*) FROM {t}"))[0][0] for t in  # noqa: S608
              ("sales", "sale_items", "sale_payments", "stock_movements", "archived_documents", "drawer_transactions")]
    return {"stock": stock, "owed": owed, "wallet": wallet, "rows": counts, "drawer": await _expected_cash(env["shift_id"])}


async def _product(env, price="100", cost="0", kind="stocked", **kw) -> uuid.UUID:
    pid = uuid.uuid4()

    async def work(s):
        s.add(Product(id=pid, tenant_id=env["tenant_id"], name=kw.get("name", "قطعة"), code=f"X-{pid.hex[:6]}", retail_price=D(price),
                      cost_price=D(cost), kind=kind, stock_status="untracked", is_active=True))
    await _in_shop(env, work)
    return pid


async def _put_on_ticket(env, product_id, qty="1") -> uuid.UUID:
    """The part leaves the shelf when it goes on the ticket, before any invoice."""
    async def work(s):
        mv, _ = await apply_movement(s, product_id=product_id, warehouse_id=env["warehouse_id"], movement_type=MovementType.sale,
                                     qty=D(qty), created_by=env["cashier_id"], ref_id=uuid.uuid4(), ref_type="repair_ticket")
        return mv.id
    return await _in_shop(env, work)


async def _another_user(env, *permissions: str) -> uuid.UUID:
    uid = uuid.uuid4()

    async def work(s):
        s.add(User(id=uid, tenant_id=env["tenant_id"], username=f"u_{uid.hex[:8]}", full_name="زميل", role="cashier",
                   password_hash=hash_password("Pass123!"), permissions=list(permissions), is_active=True))
        await give_roles(s)
    await _in_shop(env, work)
    return uid


async def _close_shift(env) -> None:
    await _sql(env, "UPDATE shifts SET status = 'closed', closed_at = now() WHERE id = :id", id=env["shift_id"])


# ── One sale per record ──────────────────────────────────────────────────────────────────────────

async def test_the_same_press_twice_at_once_is_one_sale():
    env = await _env()
    press = {"source": _ticket(), "request": uuid.uuid4()}
    one, two = await asyncio.gather(_record(env, **press), _record(env, **press, payments=[Payment("wallet", wallet_id=env["wallet_id"])]))
    assert one.sale.id == two.sale.id and {one.new, two.new} == {True, False} and one.payments == two.payments
    state = await _state(env)
    assert (state["stock"], state["rows"][0]) == (D("48"), 1)
    # The first one's payment is what was taken; the second took nothing.
    assert (state["drawer"] - 1000) + state["wallet"] == D("200")


async def test_two_devices_billing_one_record_make_one_sale_and_the_second_is_told():
    env = await _env()
    ticket = _ticket()
    both = await asyncio.gather(*(_record(env, source=ticket) for _ in range(2)), return_exceptions=True)
    refused = next(r for r in both if isinstance(r, AlreadyBilled))
    made = next(r for r in both if not isinstance(r, AlreadyBilled))
    assert (refused.status_code, refused.sale.id, refused.payments) == (409, made.sale.id, [Payment("cash", D("200.00"))])
    assert made.sale.invoice_number in refused.detail and "كاش 200.00" in refused.detail and "Cash 200.00" in refused.en
    assert (await _state(env))["rows"][0] == 1


async def test_a_press_sent_again_with_other_figures_gets_what_was_recorded():
    env = await _env()
    ticket, press = _ticket(), uuid.uuid4()
    first = await _record(env, source=ticket, request=press, payments=[Payment("cash", D("50")), Payment("credit")], customer=env["customer_id"])
    before = await _state(env)
    again = await _record(env, [Line(env["product_id"], D("3"), D("90"))], source=ticket, request=press, payments=[Payment("cash")])
    assert (again.new, again.sale.id, again.sale.net_total) == (False, first.sale.id, 200) and await _state(env) == before
    assert again.payments == [Payment("cash", D("50.00")), Payment("credit", D("150.00"))]
    await _refused(409, first.sale.invoice_number, _record(env, source=ticket))  # another press, the very same figures
    added = await _record(env, [Line(env["product_id"], D("1"), D("100"))], source=Source(ticket.module, ticket.record, "added-1"))
    assert added.new and added.sale.id != first.sale.id


async def test_a_late_retry_gets_its_own_first_answer_even_after_the_record_was_billed_again():
    env = await _env()
    ticket, press = _ticket(), uuid.uuid4()
    first = await _record(env, source=ticket, request=press)
    await _in_shop(env, lambda s: sales_service.return_sale(s, first.sale.id, env["cashier_id"]))
    corrected = await _record(env, source=ticket)
    before = await _state(env)
    late = await _record(env, source=ticket, request=press)
    assert (late.new, late.sale.id, corrected.new) == (False, first.sale.id, True) and await _state(env) == before
    await _refused(409, first.sale.invoice_number, _record(env, request=press))  # another record with the same key
    with pytest.raises(ValueError):
        await _record(env, request=None)


async def test_two_shops_never_see_each_others_records():
    ticket = _ticket()
    a, b = await _env(), await _env()
    press = uuid.uuid4()
    one, two = await _record(a, source=ticket, request=press), await _record(b, source=ticket, request=press)
    assert one.new and two.new and one.sale.id != two.sale.id


async def test_nothing_is_left_when_the_caller_fails_after_the_call():
    env = await _env()
    before = await _state(env)
    lines = [Line(env["product_id"], D("1"), D("100"))]
    lost = await _record(env, lines, commit=False, payments=[Payment("cash", D("40")), Payment("credit")], customer=env["customer_id"])
    assert await _state(env) == before
    kept = await _record(env, lines)
    assert kept.sale.invoice_number == lost.sale.invoice_number, "the number wasn't used up"


@pytest.mark.parametrize(("ends", "sent"), [("commit", 1), ("rollback", 0), ("only the sale is undone", 0)])
async def test_the_webhooks_wait_for_the_callers_commit(monkeypatch, ends, sent):
    env, out = await _env(), []

    async def told(*_a, **_k):
        return ["sale.confirmed"]
    monkeypatch.setattr(sales_service, "_sale_event", told)
    monkeypatch.setattr(sales_service, "_send", out.append)
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        savepoint = await s.begin_nested()
        await record_sale(s, source=_ticket(), request=uuid.uuid4(), user=await s.get(User, env["cashier_id"]), branch=env["warehouse_id"],
                          lines=[Line(env["product_id"], D("1"), D("100"))], payments=CASH)
        await (savepoint.rollback() if ends == "only the sale is undone" else savepoint.commit())
        async with s.begin_nested():
            await s.execute(text("SELECT 1"))
        assert out == []
        await (s.rollback() if ends == "rollback" else s.commit())
    assert len(out) == sent


async def test_a_device_id_is_one_sale_in_the_shop_and_its_cashiers():
    env = await _env()
    other = await _another_user(env, "sales", "pos")
    await _sql(env, "INSERT INTO shifts (id, tenant_id, cashier_id, warehouse_id, status, initial_amount, started_at) "
                    "VALUES (gen_random_uuid(), :t, :u, :w, 'open', 0, now())", t=env["tenant_id"], u=other, w=env["warehouse_id"])
    for u in (env["cashier_id"], other):
        await _sql(env, "INSERT INTO user_warehouses (user_id, warehouse_id) VALUES (:u, :w)", u=u, w=env["warehouse_id"])
    body = {"warehouse_id": str(env["warehouse_id"]), "local_id": str(uuid.uuid4()),
            "items": [{"product_id": str(env["product_id"]), "qty": 1, "unit_price": 100}]}
    async with _client() as c:
        sent = [await c.post("/sales", json=body, headers=_auth(u, env["tenant_id"])) for u in (env["cashier_id"], other)]
    # Someone else who sends it makes no second sale, and is told nothing of the first one.
    assert [r.status_code for r in sent] == [200, 409], [r.text for r in sent]
    assert sent[0].json()["id"] not in sent[1].text
    assert (await _sql(env, "SELECT count(*) FROM sales WHERE tenant_id = :t AND local_id = :l", t=env["tenant_id"], l=body["local_id"]))[0][0] == 1


async def test_the_till_is_told_a_sale_was_recorded_before_and_how_it_was_paid():
    """Its first answer was lost, and the cashier paid it another way: it was told "done" about a payment nobody kept."""
    env = await _env()
    await _sql(env, "INSERT INTO user_warehouses (user_id, warehouse_id) VALUES (:u, :w)", u=env["cashier_id"], w=env["warehouse_id"])
    body = {"warehouse_id": str(env["warehouse_id"]), "local_id": str(uuid.uuid4()),
            "items": [{"product_id": str(env["product_id"]), "qty": 2, "unit_price": 100}]}
    async with _client() as c:
        first, again = [(await c.post("/sales", json={**body, **how}, headers=_auth(env["cashier_id"], env["tenant_id"]))).json()
                        for how in ({}, {"payment_method": "bank"})]
    assert (first["already_recorded"], again["already_recorded"], again["id"]) == (False, True, first["id"])
    for told in (first, again):
        assert [(p["method"], D(p["amount"]), p["wallet_id"]) for p in told["payments"]] == [("cash", D("200"), None)]


# ── Stock ────────────────────────────────────────────────────────────────────────────────────────

async def test_goods_that_left_before_the_invoice_do_not_leave_twice():
    env = await _env()
    part = await _put_on_ticket(env, env["product_id"])
    before = await _state(env)
    assert before["stock"] == D("49")
    lines = [Line(env["product_id"], D("1"), D("100"), left=part)]
    sale = (await _record(env, lines)).sale
    assert ((await _state(env))["stock"], sale.items[0].unit_cost) == (D("49"), D("60"))
    assert await _sql(env, "SELECT sale_id FROM stock_movements WHERE id = :id", id=part) == [(sale.id,)]
    await _refused(409, "فاتورة قبل كده", _record(env, lines))
    with pytest.raises(ValueError):
        await _record(env, [Line(env["product_id"], D("2"), D("100"), left=await _put_on_ticket(env, env["product_id"]))])


@pytest.mark.parametrize("cost_comes", ["before the invoice", "after it"])
async def test_a_cost_written_late_reaches_goods_that_left_before_their_invoice(cost_comes):
    env = await _env()
    pid = await _product(env)
    part = await _put_on_ticket(env, pid)
    found = lambda: _in_shop(env, lambda s: first_costs(s, {pid: D("35")}, env["cashier_id"]))  # noqa: E731
    if cost_comes == "before the invoice":
        await found()
    sale = (await _record(env, [Line(pid, D("1"), D("100"), left=part)])).sale
    if cost_comes == "after it":
        assert sale.items[0].unit_cost == 0
        await found()
    assert await _sql(env, "SELECT unit_cost FROM sale_items WHERE sale_id = :s", s=sale.id) == [(D("35.00"),)]


async def test_two_lines_of_one_product_share_what_is_on_the_shelf():
    env = await _env(stock=D("5"))
    lines = [Line(env["product_id"], D("3"), D("100"), note="كبير"), Line(env["product_id"], D("3"), D("80"))]
    await _refused(400, "المتاح 5", _record(env, lines))
    sale = (await _record(env, [Line(env["product_id"], D("3"), D("100"), note="كبير"), Line(env["product_id"], D("2"), D("80"))])).sale
    assert {(i.qty, i.unit_price, i.note) for i in sale.items} == {(3, 100, "كبير"), (2, 80, None)}


# ── Money ────────────────────────────────────────────────────────────────────────────────────────

async def test_paid_part_now_and_the_rest_on_the_customers_account():
    env = await _env()
    sale = (await _record(env, payments=[Payment("cash", D("50")), Payment("credit")], customer=env["customer_id"])).sale
    state = await _state(env)
    assert (sale.net_total, sale.paid_amount, sale.is_credit) == (200, 50, True)
    assert (state["drawer"], state["owed"]) == (1050, 150)
    await _refused(400, "أكبر من إجمالي الفاتورة", _record(env, payments=[Payment("cash", D("250")), Payment("credit")], customer=env["customer_id"]))
    await _refused(400, "اختيار عميل", _record(env, payments=[Payment("credit")]))
    await _refused(400, "هيدفع إزاي", _record(env, payments=[]))


async def test_money_taken_before_the_bill_is_not_a_way_to_pay_yet():
    with pytest.raises(ValueError):
        Payment("held", D("50"))


async def test_a_buyer_who_is_not_a_customer_is_on_the_sale_its_return_and_its_paper():
    env = await _env()
    ticket = _ticket()
    lines = [Line(env["product_id"], D("1"), D("100"), note="شاشة أصلية")]
    sale = (await _record(env, lines, source=ticket, buyer=Buyer("مشتري عابر", "01000000000", "29001010000000"))).sale
    seller = _auth(await _another_user(env, "sales", "supervise"), env["tenant_id"])
    async with _client() as c:
        one = (await c.get(f"/sales/{sale.id}", headers=seller)).json()
        found = (await c.get("/sales", params={"search": "عابر"}, headers=seller)).json()
    assert (one["customer_name"], one["buyer_phone"], one["from_module"], one["from_record"]) == (
        "مشتري عابر", "01000000000", "repairs", str(ticket.record))
    assert [(s["customer_name"], s["from_record"]) for s in found] == [("مشتري عابر", str(ticket.record))]
    assert "29001010000000" not in str(found)
    ret = await _in_shop(env, lambda s: sales_service.return_sale(s, sale.id, env["cashier_id"]))
    assert await _sql(env, "SELECT buyer_name FROM sales WHERE id = CAST(:id AS uuid)", id=ret["sale_id"]) == [("مشتري عابر",)]
    for document in (sale.id, uuid.UUID(ret["sale_id"])):
        paper = await _in_shop(env, lambda s, document=document: papers.read(s, document))
        assert (paper.customer, paper.phone, paper.lines[0].note) == ("مشتري عابر", "01000000000", "شاشة أصلية")


async def test_an_open_shift_is_needed_only_when_money_is_taken():
    env = await _env()
    await _close_shift(env)
    on_account = (await _record(env, payments=[Payment("credit")], customer=env["customer_id"])).sale
    assert on_account.shift_id is None
    await _refused(400, "وردية", _record(env))
    await _refused(400, "وردية", _record(env, payments=[Payment("wallet", wallet_id=env["wallet_id"])]))


async def test_a_free_repair_is_an_invoice_of_zero_that_keeps_its_cost():
    env = await _env()
    await _close_shift(env)
    lines = [Line(env["product_id"], D("1"), D("0"), list_price=D("100"))]
    before = await _state(env)
    sale = (await _record(env, lines, payments=[], agreed=Agreed("ضمان", datetime.now(UTC)))).sale
    assert (sale.net_total, sale.paid_amount, sale.items[0].unit_cost, sale.items[0].list_price) == (0, 0, 60, 100)
    after = await _state(env)
    assert (after["drawer"], after["rows"][2], after["rows"][5]) == (before["drawer"], before["rows"][2], before["rows"][5])


async def test_the_credit_limit_refuses_before_the_work_and_warns_after_it():
    env = await _env()
    await _sql(env, "UPDATE customers SET credit_limit = 150 WHERE id = :id", id=env["customer_id"])
    owed = {"payments": [Payment("credit")], "customer": env["customer_id"]}
    await _refused(400, "حد الائتمان", _record(env, **owed))
    assert (await _record(env, **owed, work_done=True)).sale.over_credit_limit == D("50")
    assert (await _state(env))["owed"] == 200


async def test_a_lowered_price_is_the_sellers_discount_unless_the_customer_agreed_to_it():
    env = await _env()
    seller = await _another_user(env, "sales", "pos")
    lines = [Line(env["product_id"], D("1"), D("40"), list_price=D("100"))]
    owed = {"payments": [Payment("credit")], "customer": env["customer_id"], "who": "seller"}
    await _refused(400, "الخصم", _record({**env, "seller": seller}, lines, **owed))
    sale = (await _record({**env, "seller": seller}, lines, **owed, agreed=Agreed("سارة", datetime.now(UTC)))).sale
    assert (sale.net_total, sale.discount_amount) == (40, 0)
    ((details, branch),) = await _sql(env, "SELECT details, branch_id FROM audit_log WHERE entity_id = :id AND action_type = 'create'", id=sale.id)
    assert branch == env["warehouse_id"] and [(p["from"], p["to"]) for p in json.loads(details)["other_prices"]] == [("100", "40")]
    assert json.loads(details)["price_agreed_by"] == "سارة"


async def test_an_agreed_price_has_its_vat_inside_whatever_the_shops_setting():
    env = await _books(inclusive=False)
    lines = [Line(env["product_id"], D("1"), D("114"))]
    assert (await _record(env, lines)).sale.net_total == D("129.96")  # the shop adds VAT on top
    sale = (await _record(env, lines, prices_include_vat=True)).sale
    assert (sale.net_total, sale.tax_amount) == (D("114.00"), D("14.00"))


async def test_a_closed_month_takes_no_sale_from_a_module():
    env = await _env()
    from app.platform.tenancy.clock import current_month

    await _sql(env, "INSERT INTO accounting_periods (id, tenant_id, month, status) VALUES (gen_random_uuid(), :t, :m, 'closed')",
               t=env["tenant_id"], m=current_month())
    await _refused(400, "مغلق", _record(env))


# ── Returns ──────────────────────────────────────────────────────────────────────────────────────

async def test_a_return_names_the_line_so_each_is_refunded_at_its_own_price():
    env = await _env()
    sale = (await _record(env, [Line(env["product_id"], D("2"), D("100")), Line(env["product_id"], D("2"), D("30"))])).sale
    cheap = next(i for i in sale.items if i.unit_price == 30)
    dear = next(i for i in sale.items if i.unit_price == 100)

    def back(**item):
        return _in_shop(env, lambda s: sales_service.partial_return_sale(s, sale.id, {"items": [item]}, env["cashier_id"]))

    assert (await back(line_id=cheap.id, qty=1))["total"] == 30
    await _refused(400, "المتبقي القابل للإرجاع (1)", back(line_id=cheap.id, qty=2))
    assert (await back(product_id=env["product_id"], qty=2))["total"] in (130, 200)  # by product: from whichever lines
    owner = await _another_user(env, "sales", "sales:return", "supervise")
    async with _client() as c:
        items = (await c.get(f"/sales/{sale.id}", headers=_auth(owner, env["tenant_id"]))).json()["items"]
    assert sum(i["returned_qty"] for i in items) == 3 and all(i["returned_qty"] <= i["qty"] for i in items)
    # A return from before lines were named counts all the same: the last one takes back what is left.
    await _sql(env, "UPDATE sale_items SET return_of_item_id = NULL WHERE tenant_id = :t AND return_of_item_id = :id", t=env["tenant_id"], id=dear.id)
    assert (await _in_shop(env, lambda s: sales_service.return_sale(s, sale.id, env["cashier_id"])))["amount"] in (30, 100)
    assert (await _state(env))["stock"] == 50


async def test_a_sale_returned_in_full_leaves_its_record_free_for_the_corrected_one():
    env = await _env()
    ticket = _ticket()
    wrong = (await _record(env, source=ticket)).sale
    right = [Line(env["product_id"], D("1"), D("90"))]
    await _refused(400, "اعملها مرتجع", _in_shop(env, lambda s: sales_service.cancel_sale(s, wrong.id, env["cashier_id"])))
    one = [{"product_id": env["product_id"], "qty": 1}]
    await _in_shop(env, lambda s: sales_service.partial_return_sale(s, wrong.id, {"items": one}, env["cashier_id"]))
    await _refused(409, wrong.invoice_number, _record(env, right, source=ticket))
    await _in_shop(env, lambda s: sales_service.return_sale(s, wrong.id, env["cashier_id"]))
    corrected = await _record(env, right, source=ticket)
    assert corrected.new and (await _state(env))["drawer"] == 1090


async def test_who_made_a_sale_may_undo_it_while_his_shift_is_open_and_nothing_started():
    env = await _env()
    env["other"] = await _another_user(env, "sales", "pos")
    env["manager"] = await _another_user(env, "sales", "sales:return")
    before = await _state(env)

    async def undo(source, who="cashier_id", started=False):
        async def work(s):
            return await undo_sale(s, source, user=await s.get(User, env[who]), reason="العميل غيّر رأيه", work_started=started)
        return await _in_shop(env, work)

    ticket = _ticket()
    await _record(env, source=ticket)
    await _refused(403, "صلاحية المرتجعات", undo(ticket, started=True))
    await _refused(403, "صلاحية المرتجعات", undo(ticket, who="other"))
    ret = await undo(ticket)
    after = await _state(env)
    assert "العميل غيّر رأيه" in ret.notes and (after["stock"], after["drawer"]) == (before["stock"], before["drawer"])
    await _refused(404, "مفيش فاتورة", undo(ticket))

    late = _ticket()
    await _record(env, source=late, payments=[Payment("wallet", wallet_id=env["wallet_id"])])
    await _close_shift(env)
    await _refused(403, "صلاحية المرتجعات", undo(late))
    assert (await undo(late, who="manager", started=True)).return_of


# ── A whole day, with the books on and off ───────────────────────────────────────────────────────

@pytest.mark.parametrize("books", [True, False])
async def test_a_day_of_a_repair_agrees_everywhere(books):
    env = await _books()
    if not books:
        await _sql(env, "UPDATE tenants SET active_modules = active_modules - 'accounting' WHERE id = :t", t=env["tenant_id"])
    labour = await _product(env, kind="service", name="مصنعية")
    part = await _put_on_ticket(env, env["product_id"])
    lines = [Line(env["product_id"], D("1"), D("114"), left=part), Line(labour, D("1"), D("228"))]
    sale = (await _record(env, lines, prices_include_vat=True, customer=env["customer_id"],
                          payments=[Payment("cash", D("300")), Payment("credit")])).sale
    assert (sale.net_total, sale.tax_amount, sum(i.unit_cost for i in sale.items)) == (342, 42, 60)
    await _in_shop(env, lambda s: sales_service.partial_return_sale(
        s, sale.id, {"items": [{"line_id": next(i.id for i in sale.items if i.product_id == labour), "qty": 1}]}, env["cashier_id"]))

    ((owed,),) = await _sql(env, "SELECT balance FROM customers WHERE id = :id", id=env["customer_id"])
    drawer = await _expected_cash(env["shift_id"]) - 1000
    assert drawer + owed == 114
    assert await _sql(env, "SELECT qty FROM stock_balances WHERE product_id = :p", p=env["product_id"]) == [(D("49.000"),)]
    async with _client() as c:
        today = clock.today().isoformat()
        r = await c.get("/reports/profit", params={"from_date": today, "to_date": today}, headers=_auth(env["cashier_id"], env["tenant_id"]))
    assert r.status_code == 200, r.text
    assert (D(str(r.json()["net_revenue"])), D(str(r.json()["gross_profit"]))) == (100, 40)
    if books:
        balances = dict(await _sql(env, "SELECT a.role, SUM(l.debit - l.credit) FROM acc_lines l JOIN acc_accounts a ON a.id = l.account_id "
                                        "JOIN acc_entries e ON e.id = l.entry_id WHERE e.source_type IN ('sale', 'sale_return') GROUP BY a.role"))
        assert (balances["cogs"], balances["inventory"], balances["receivables"]) == (60, -60, owed)
        assert balances["sales"] + balances["sales_returns"] == -100


async def _told(env) -> dict:
    """What a shop's only sale says of itself, and what it did to the shelf, the drawer and the books."""
    sale = await _sql(env, "SELECT status, total, discount_amount, net_total, tax_amount, paid_amount, payment_method, is_credit, shift_id = :s, "
                           "warehouse_id = :w, left(invoice_number, 4), (created_at AT TIME ZONE 'Africa/Cairo')::date FROM sales",
                      s=env["shift_id"], w=env["warehouse_id"])
    return {"sale": sale, "drawer": await _expected_cash(env["shift_id"]),
            "lines": await _sql(env, "SELECT qty, unit_price, unit_cost, discount, net_amount, tax_amount FROM sale_items"),
            "payments": await _sql(env, "SELECT method, amount FROM sale_payments"),
            "stock": await _sql(env, "SELECT qty FROM stock_balances WHERE product_id = :p", p=env["product_id"]),
            "books": await _sql(env, "SELECT a.role, SUM(l.debit - l.credit) FROM acc_lines l JOIN acc_accounts a ON a.id = l.account_id "
                                     "JOIN acc_entries e ON e.id = l.entry_id WHERE e.source_type = 'sale' GROUP BY a.role ORDER BY a.role")}


@pytest.mark.parametrize("began", ["quotation", "draft"])
async def test_a_quotation_or_a_draft_confirmed_is_the_sale_record_sale_makes(began):
    """They become a sale in their own functions, which keep their record and its lines, from the same parts as
    record_sale: whatever is changed there has to hold for them too."""
    at_once, later = await _books(), await _books()
    ((price,),) = await _sql(at_once, "SELECT retail_price FROM products WHERE id = :p", p=at_once["product_id"])
    await _record(at_once, [Line(at_once["product_id"], D("2"), price)])

    async def confirmed(s):
        items = [SaleItemCreate(product_id=later["product_id"], qty=D("2"), unit_price=price)]
        data, who = SaleCreate(warehouse_id=later["warehouse_id"], items=items), later["cashier_id"]
        if began == "draft":
            return await sales_service.confirm_draft_sale(s, (await sales_service.create_draft_sale(s, data, who)).id, who)
        return await sales_service.confirm_quotation(s, (await sales_service.create_quotation(s, data, who)).id, who)
    await _in_shop(later, confirmed)

    told = await _told(later)
    assert told == await _told(at_once)
    assert len(told["sale"]) == 1 and told["sale"][0][0] == "confirmed" and told["books"]
    assert await _sql(later, "SELECT drafted_at IS NOT NULL FROM sales") == [(True,)]
