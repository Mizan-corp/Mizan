"""The parts put on a repair ticket and its invoice, through the API and against the database: a part leaves the shelf
when it goes on, the invoice is the price the customer approved, and stock, drawer, profit and the books agree at
every step."""
import asyncio
import json
import re
import uuid
from decimal import Decimal as D
from pathlib import Path

from app.activities.general.modules.accounting.posting import common
from app.activities.general.modules.accounting.services import opening
from app.activities.general.modules.accounting.services.posting import today
from app.activities.general.modules.accounting.services.reports import reconciliation
from app.activities.general.modules.inventory.services import ahead
from app.activities.general.modules.inventory.services.stock import first_costs
from app.activities.general.modules.repairs import bill, parts, service, warranty
from app.activities.general.modules.sales.services import sales as sales_service
from app.platform.billing.services.plan_gating import monthly_invoice_count
from tests.test_accounting_vat import _env as _books
from tests.test_money_flows_sales import _expected_cash, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_record_sale import _another_user, _in_shop, _product, _sql
from tests.test_reporting import _auth, _client

DESK = ("repairs:view", "repairs:manage", "repairs:bill", "shifts")
READY = ["diagnosis", "repairing", "ready"]


async def _shop(modules=("repairs",)) -> dict:
    """A VAT-registered shop with its books open. A desk that books, repairs and bills, with an open shift; a boss who
    also prices and gives discounts. 50 of a part priced 114, VAT in, that cost 60."""
    env = await _books()
    await _sql(env, "UPDATE tenants SET active_modules = active_modules || CAST(:m AS jsonb) WHERE id = :t",
               m=str(list(modules)).replace("'", '"'), t=env["tenant_id"])
    env["desk"] = await _another_user(env, *DESK)
    env["boss"] = await _another_user(env, *DESK, "repairs:price", "sales:discount", "sales:override_price", "sales:return", "sales")
    for who in ("desk", "boss"):
        await _sql(env, "INSERT INTO user_warehouses (user_id, warehouse_id) VALUES (:u, :w)", u=env[who], w=env["warehouse_id"])
        env[f"{who}_shift"] = uuid.uuid4()
        await _sql(env, "INSERT INTO shifts (id, tenant_id, cashier_id, warehouse_id, status, initial_amount, started_at) "
                        "VALUES (:id, :t, :u, :w, 'open', 0, now())", id=env[f"{who}_shift"], t=env["tenant_id"], u=env[who], w=env["warehouse_id"])
    return env


class Desk:
    """The ticket's page, as a person at `who`'s screen."""

    def __init__(self, env, who="desk", ticket=None):
        self.env, self.who, self.ticket = env, who, ticket

    async def call(self, method, path, /, **body):
        async with _client() as c:
            return await c.request(method, f"/repairs/tickets{path}", headers=_auth(self.env[self.who], self.env["tenant_id"]),
                                   **({} if method == "GET" else {"json": body}))

    async def ok(self, method, path, /, **body) -> dict:  # a body may have its own `method`: a payment's
        r = await self.call(method, path, **body)
        assert r.status_code == 200, r.text
        return r.json()

    async def no(self, status, says, method, path, /, **body) -> None:
        r = await self.call(method, path, **body)
        assert (r.status_code, says in r.text) == (status, True), r.text

    async def book(self, price=None, approved=True) -> "Desk":
        item = (await self.ok("POST", "", customer_name="منى", customer_phone="01012345678", device_label="لابتوب", fault="الشاشة"))["item"]
        self.ticket = f"/{item['id']}"
        if price:
            await self.price(price, approved)
        return self

    def by(self, who) -> "Desk":
        return Desk(self.env, who, self.ticket)

    async def price(self, amount, approved=True):
        given = (await self.by("boss").ok("POST", f"{self.ticket}/price", amount=amount))["item"]["price"]
        self.price_id = given["id"]
        if approved:
            await self.ok("POST", f"{self.ticket}/price-answer", price_id=given["id"], answer="approved", via="counter")

    def part(self, product=None, qty="1", **over) -> dict:
        return {"id": str(uuid.uuid4()), "product_id": str(product or self.env["product_id"]), "warehouse_id": str(self.env["warehouse_id"]),
                "qty": qty, **over}

    async def add(self, product=None, qty="1", **over) -> dict:
        return await self.ok("POST", f"{self.ticket}/parts", **self.part(product, qty, **over))

    def bill(self, **over) -> dict:
        return {"request_id": str(uuid.uuid4()), "price_id": getattr(self, "price_id", None), "warehouse_id": str(self.env["warehouse_id"]),
                "payments": [{"method": "cash"}], **over}

    async def ready(self):
        for stage in READY:
            await self.ok("POST", f"{self.ticket}/stage", stage=stage)


async def _on_shelf(env, product=None) -> D:
    rows = await _sql(env, "SELECT COALESCE(SUM(qty), 0) FROM stock_balances WHERE product_id = :p", p=product or env["product_id"])
    return rows[0][0]


async def _books_agree(env) -> None:
    rec = await _in_shop(env, lambda s: reconciliation(s, env["tenant_id"]))
    assert next(D(str(i["difference"])) for i in rec["items"] if i["key"] == "inventory") == 0, rec["items"]


async def _open_books(env) -> None:
    await _in_shop(env, lambda s: opening.create(s, env["tenant_id"], today(), None))


# ── Parts and the shelf ──────────────────────────────────────────────────────────────────────────

async def test_a_part_leaves_the_shelf_when_put_on_and_comes_back_when_taken_off():
    env = await _shop()
    desk = await Desk(env).book()
    part = desk.part(qty="2")
    for _ in range(2):  # the same request again adds nothing
        bill = await desk.ok("POST", f"{desk.ticket}/parts", **part)
    assert [(p["qty"], p["price"], p["total"]) for p in bill["parts"]] == [("2", "114.00", "228.00")]
    assert await _on_shelf(env) == 48
    off = f"{desk.ticket}/parts/{part['id']}/remove"
    for _ in range(2):
        assert (await desk.ok("POST", off))["parts"] == []
    assert await _on_shelf(env) == 50
    await desk.ok("POST", f"{desk.ticket}/parts", **part)  # a late copy of the first request
    assert await _on_shelf(env) == 50


async def test_the_same_part_sent_twice_at_once_leaves_once():
    env = await _shop()
    desk = await Desk(env).book()
    part = desk.part()
    both = await asyncio.gather(*(desk.call("POST", f"{desk.ticket}/parts", **part) for _ in range(2)))
    assert [r.status_code for r in both] == [200, 200], [r.text for r in both]
    assert await _on_shelf(env) == 49


async def test_a_product_not_counted_yet_can_go_on_and_a_counted_one_only_while_there_is_some():
    env = await _shop()
    uncounted, counted = await _product(env), env["product_id"]
    desk = await Desk(env).book()
    await desk.add(uncounted, "3")
    assert await _on_shelf(env, uncounted) == 0
    await desk.no(400, "50", "POST", f"{desk.ticket}/parts", **desk.part(counted, "51"))
    assert await _on_shelf(env) == 50
    unpriced = await _product(env, price="0", name="من غير سعر")
    await desk.no(409, "من غير سعر", "POST", f"{desk.ticket}/parts", **desk.part(unpriced))


async def test_a_ticket_takes_its_parts_from_one_branch_of_the_persons():
    env = await _shop()
    other = uuid.uuid4()
    await _sql(env, "INSERT INTO warehouses (id, tenant_id, code, name, is_active) VALUES (:id, :t, 'B2', 'فرع تاني', true)", id=other, t=env["tenant_id"])
    desk = await Desk(env).book()
    await desk.no(403, "مش مضاف على فرع تاني", "POST", f"{desk.ticket}/parts", **desk.part(warehouse_id=str(other)))
    await desk.add()
    await _sql(env, "INSERT INTO user_warehouses (user_id, warehouse_id) VALUES (:u, :w)", u=env["desk"], w=other)
    await desk.no(409, "فرع تاني", "POST", f"{desk.ticket}/parts", **desk.part(warehouse_id=str(other)))


async def test_a_branchs_part_is_changed_only_by_who_works_there():
    env = await _shop()
    env["away"] = await _another_user(env, "repairs:view", "repairs:manage", "sales:discount")
    desk = await Desk(env).book("200")
    part = (await desk.add())["parts"][0]
    away, path = desk.by("away"), f"{desk.ticket}/parts/{part['id']}"
    before = await _on_shelf(env)
    await away.no(403, "القطعة دي على", "POST", f"{path}/remove")
    await away.no(403, "القطعة دي على", "POST", f"{path}/price", price="100")
    seen = await away.ok("GET", f"{desk.ticket}/bill")  # the ticket itself is the whole shop's
    assert ([p["price"] for p in seen["parts"]], await _on_shelf(env)) == (["114.00"], before)
    assert (await desk.ok("POST", f"{path}/remove"))["parts"] == []
    assert await _on_shelf(env) == before + 1


async def test_a_parts_price_goes_down_by_who_may_discount_and_never_up():
    env = await _shop()
    desk = await Desk(env).book("200")
    part = (await desk.add())["parts"][0]
    path = f"{desk.ticket}/parts/{part['id']}/price"
    await desk.no(400, "الخصم", "POST", path, price="100")
    await desk.by("boss").no(422, "ما يزيدش", "POST", path, price="115")
    bill = await desk.by("boss").ok("POST", path, price="100")
    assert (bill["parts"][0]["price"], bill["parts"][0]["list_price"], bill["labour"]) == ("100.00", "114.00", "100.00")
    assert (await desk.ok("POST", path, price="114"))["labour"] == "86.00"  # back up to its own price: nobody's discount


# ── The invoice ──────────────────────────────────────────────────────────────────────────────────

async def test_a_technician_finds_and_adds_parts_sees_no_cost_and_takes_no_money():
    env = await _shop()
    env["tech"] = await _another_user(env, "repairs:view", "repairs:manage")
    await _sql(env, "INSERT INTO user_warehouses (user_id, warehouse_id) VALUES (:u, :w)", u=env["tech"], w=env["warehouse_id"])
    desk = await Desk(env).book("342")
    tech = desk.by("tech")
    (name,), = await _sql(env, "SELECT name FROM products WHERE id = :p", p=env["product_id"])
    where = f"{desk.ticket}/parts/search?warehouse_id={env['warehouse_id']}&search="
    (found,) = await tech.ok("GET", where + name[:6])
    assert (found["id"], found["price"], found["left"], found["service"]) == (str(env["product_id"]), "114.00", "50", False)
    assert set(found) == {"id", "name", "name_en", "code", "unit", "price", "left", "service"}  # nothing says what it cost
    await tech.add(qty="2")
    await _sql(env, "UPDATE products SET name_en = 'Phone screen' WHERE id = :p AND tenant_id = :t", p=env["product_id"], t=env["tenant_id"])
    assert (await tech.ok("GET", where + "screen"))[0]["left"] == "48"  # by its English name too
    await _sql(env, "UPDATE warehouse_product_status SET status = 'untracked' WHERE product_id = :p AND tenant_id = :t",
               p=env["product_id"], t=env["tenant_id"])
    assert (await tech.ok("GET", where + name[:6]))[0]["left"] is None  # not counted: never a zero
    await tech.no(403, "", "POST", f"{desk.ticket}/invoice", **desk.bill())
    assert (await desk.ok("GET", f"{desk.ticket}/bill"))["invoice"] is None


async def test_the_invoice_is_the_approved_price_and_everything_agrees():
    env = await _shop()
    await _open_books(env)
    await _books_agree(env)
    desk = await Desk(env).book("342")
    assert (await desk.add())["labour"] == "228.00"
    await _books_agree(env)  # the part is off the shelf and not sold yet
    await desk.ready()
    out = await desk.ok("POST", f"{desk.ticket}/invoice", **desk.bill(stage="delivered"))
    invoice = out["bill"]["invoice"]
    assert (out["item"]["stage"], invoice["total"], invoice["paid"], out["bill"]["can_change"]) == ("delivered", "342.00", "342.00", False)
    ((net, tax, customer, buyer, module),) = await _sql(
        env, "SELECT net_total, tax_amount, customer_id, buyer_name, from_module FROM sales WHERE id = CAST(:id AS uuid)", id=invoice["id"])
    assert (net, tax, customer, buyer, module) == (342, 42, None, "منى", "repairs")
    lines = await _sql(env, "SELECT p.kind, i.qty, i.unit_price, i.unit_cost FROM sale_items i JOIN products p ON p.id = i.product_id "
                            "WHERE i.sale_id = CAST(:id AS uuid) ORDER BY i.unit_price", id=invoice["id"])
    assert lines == [("stocked", 1, 114, 60), ("service", 1, 228, 0)]
    assert (await _on_shelf(env), await _expected_cash(env["desk_shift"])) == (49, 342)
    await _books_agree(env)


async def _printed(desk, **params):
    async with _client() as c:
        token = (await c.post("/auth/print-token", json={}, headers=_auth(desk.env[desk.who], desk.env["tenant_id"]))).json()["token"]
        return await c.get(f"/repairs/tickets{desk.ticket}/invoice/print", params={"token": token, **params}, headers={"accept": "text/html"})


async def test_whoever_bills_a_repair_prints_its_invoice_on_the_paper_repairs_print_on():
    env = await _shop()
    desk = await Desk(env).book("342")
    assert (await _printed(desk)).status_code == 404  # nothing billed yet
    await desk.add()
    number = (await desk.ok("POST", f"{desk.ticket}/invoice", **desk.bill()))["bill"]["invoice"]["number"]
    roll = await _printed(desk)
    assert (roll.status_code, number in roll.text, "80mm" in roll.text) == (200, True, True), roll.text[:500]
    await _sql(env, "INSERT INTO store_settings (tenant_id, key, value) VALUES (:t, 'repairs.receipt', '{\"paper\": \"A4\"}')", t=env["tenant_id"])
    sheet = await _printed(desk, lang="en")
    assert (sheet.status_code, number in sheet.text, "size:A4" in sheet.text, 'lang="en"' in sheet.text) == (200, True, True, True), sheet.text[:500]
    await _sql(env, "UPDATE tenants SET active_modules = active_modules - 'sales' WHERE id = :t", t=env["tenant_id"])
    assert (await _printed(desk)).status_code == 403


async def test_labour_is_offered_neither_by_the_till_nor_by_the_site():
    env = await _shop()
    for _ in range(2):  # one item for every repair
        desk = await Desk(env).book("100")
        await desk.ok("POST", f"{desk.ticket}/invoice", **desk.bill())
    assert await _sql(env, "SELECT is_active FROM products WHERE kind = 'service'") == [(False,)]


async def test_no_invoice_before_the_customer_agrees_to_that_exact_price():
    env = await _shop()
    desk = await Desk(env).book()
    path = f"{desk.ticket}/invoice"
    await desk.no(409, "ما وافقش", "POST", path, **desk.bill())
    await desk.price("300", approved=False)
    await desk.no(409, "ما وافقش", "POST", path, **desk.bill())
    old = desk.bill()
    await desk.price("300")
    await desk.no(409, "السعر اتغيّر", "POST", path, **{**old, "price_id": str(uuid.uuid4())})
    bill = await desk.add(qty="3")
    assert (bill["over_by"], bill["labour"], bill["can_bill"]) == ("42.00", None, False)
    await desk.no(409, "342", "POST", path, **desk.bill())
    assert await _sql(env, "SELECT count(*) FROM sales") == [(0,)]


async def test_parts_worth_the_whole_price_leave_no_labour_line():
    env = await _shop()
    desk = await Desk(env).book("114")
    await desk.add()
    out = await desk.ok("POST", f"{desk.ticket}/invoice", **desk.bill())
    assert await _sql(env, "SELECT count(*) FROM sale_items WHERE sale_id = CAST(:id AS uuid)", id=out["bill"]["invoice"]["id"]) == [(1,)]


async def test_part_of_a_metre_still_adds_up_to_the_approved_price():
    env = await _shop()
    desk = await Desk(env).book("200")
    bill = await desk.add(qty="0.333")  # 37.962
    assert (bill["parts"][0]["qty"], bill["parts"][0]["total"], bill["labour"]) == ("0.333", "37.96", "162.04")
    out = await desk.ok("POST", f"{desk.ticket}/invoice", **desk.bill())
    assert (out["bill"]["invoice"]["total"], await _expected_cash(env["desk_shift"])) == ("200.00", 200)


async def test_two_people_billing_at_once_make_one_invoice_and_the_second_is_told():
    env = await _shop()
    desk = await Desk(env).book("342")
    await desk.add()
    boss, mine, theirs = desk.by("boss"), desk.bill(), desk.bill()
    both = await asyncio.gather(desk.call("POST", f"{desk.ticket}/invoice", **mine), boss.call("POST", f"{desk.ticket}/invoice", **theirs))
    made, refused = sorted(both, key=lambda r: r.status_code)
    assert (made.status_code, refused.status_code) == (200, 409), [r.text for r in both]
    number = made.json()["bill"]["invoice"]["number"]
    assert number in refused.json()["detail"] and "كاش 342.00" in refused.json()["detail"] and "Cash 342.00" in refused.json()["detail_en"]
    taken = [await _expected_cash(env["desk_shift"]), await _expected_cash(env["boss_shift"])]
    assert sorted(taken) == [0, 342] and await _on_shelf(env) == 49


async def test_on_account_the_customer_owes_it_and_no_shift_is_needed():
    env = await _shop()
    await _sql(env, "UPDATE shifts SET status = 'closed', closed_at = now() WHERE tenant_id = :t AND cashier_id = :u", t=env["tenant_id"], u=env["desk"])
    desk = await Desk(env).book("342")
    await desk.no(400, "وردية", "POST", f"{desk.ticket}/invoice", **desk.bill())
    await desk.no(400, "عميل", "POST", f"{desk.ticket}/invoice", **desk.bill(payments=[{"method": "credit"}]))
    out = await desk.ok("POST", f"{desk.ticket}/invoice", **desk.bill(payments=[{"method": "credit"}], customer_id=str(env["customer_id"])))
    assert out["bill"]["invoice"]["paid"] == "0.00"
    assert await _sql(env, "SELECT balance FROM customers WHERE id = :id", id=env["customer_id"]) == [(342,)]


# ── What a ticket won't let happen ───────────────────────────────────────────────────────────────

async def test_a_ticket_does_not_close_over_parts_nobody_paid_for():
    env = await _shop()
    desk = await Desk(env).book("342")
    part = (await desk.add())["parts"][0]
    await desk.ready()
    await desk.no(409, "من غير فاتورة", "POST", f"{desk.ticket}/stage", stage="delivered")
    await desk.no(409, "من غير فاتورة", "POST", f"{desk.ticket}/cancel")
    await desk.ok("POST", f"{desk.ticket}/parts/{part['id']}/remove")
    await desk.ok("POST", f"{desk.ticket}/cancel")
    await desk.no(409, "خلصت", "POST", f"{desk.ticket}/parts", **desk.part())
    assert await _on_shelf(env) == 50


async def test_an_agreed_price_is_not_handed_over_without_its_invoice_unasked():
    """A repair of labour alone went to its owner with nothing recorded of the money. Now they are asked: the invoice, or
    say why it goes without, which the ticket, the owner's list and the activity log keep with who said so."""
    env = await _shop()
    async def listed():
        return [i["id"] for i in (await Desk(env).by("boss").ok("GET", "?unbilled=true"))["items"]]
    log = "SELECT user_id, details FROM audit_log WHERE entity_id = :i AND tenant_id = :t AND details LIKE '%unbilled_reason%'"
    desk = await Desk(env).book("342")
    await desk.ready()
    r = await desk.call("POST", f"{desk.ticket}/stage", stage="delivered")
    assert (r.status_code, r.json()["code"]) == (409, "not_billed") and "invoice" in r.json()["detail_en"], r.text
    assert (await desk.ok("GET", desk.ticket))["item"]["stage"] == "ready"
    assert "delivered" not in str((await desk.ok("GET", f"{desk.ticket}/history")))
    assert (await desk.call("POST", f"{desk.ticket}/stage", stage="delivered", unbilled_reason="    ")).status_code == 422
    done = (await desk.ok("POST", f"{desk.ticket}/stage", stage="delivered", unbilled_reason=" دفع لصاحب المحل "))["item"]
    assert (done["stage"], done["unbilled"]["reason"]) == ("delivered", "دفع لصاحب المحل") and done["unbilled"]["by"]
    kept = await _sql(env, log, t=env["tenant_id"], i=desk.ticket[1:])
    assert [(str(k[0]), json.loads(k[1])) for k in kept] == [(str(env["desk"]), {"unbilled_reason": "دفع لصاحب المحل", "agreed_price": "342.00"})]
    assert await listed() == [desk.ticket[1:]]
    # Back at the shop it isn't handed over any more; and billed afterwards, there is nothing left to look into.
    back = await desk.ok("POST", f"{desk.ticket}/stage", stage="ready", internal_note="رجع تاني")
    assert back["item"]["unbilled"] is None and await listed() == []
    await desk.ok("POST", f"{desk.ticket}/stage", stage="delivered", unbilled_reason="دفع لصاحب المحل")
    assert await listed() == [desk.ticket[1:]]
    billed = await desk.ok("POST", f"{desk.ticket}/invoice", **desk.bill())
    assert billed["item"]["unbilled"] is None and await listed() == []
    # With an invoice nobody is asked.
    other = await Desk(env).book("342")
    await other.ready()
    await other.ok("POST", f"{other.ticket}/invoice", **other.bill())
    await other.ok("POST", f"{other.ticket}/stage", stage="delivered")
    assert not await _sql(env, log, t=env["tenant_id"], i=other.ticket[1:])


async def test_a_repaired_device_with_no_price_is_not_handed_over_unasked():
    env = await _shop()
    log = "SELECT details FROM audit_log WHERE entity_id = :i AND tenant_id = :t AND action_type = 'hand_over_unbilled'"
    gone = []
    for price in (None, "342"):  # none was ever set, or he hasn't answered it
        desk = await Desk(env).book(price, approved=False)
        await desk.ready()
        r = await desk.call("POST", f"{desk.ticket}/stage", stage="delivered")
        assert (r.status_code, r.json()["code"], r.json()["detail_en"]) == (409, "not_priced", parts.NOT_PRICED_EN), r.text
        done = (await desk.ok("POST", f"{desk.ticket}/stage", stage="delivered", unbilled_reason="مجاملة لزبون قديم"))["item"]
        assert done["unbilled"]["reason"] == "مجاملة لزبون قديم" and done["warranty"], "it was repaired all the same"
        kept, = await _sql(env, log, t=env["tenant_id"], i=desk.ticket[1:])
        assert json.loads(kept[0]) == {"unbilled_reason": "مجاملة لزبون قديم"}, "no price is named: none was agreed"
        gone.append(desk.ticket[1:])
    assert {i["id"] for i in (await Desk(env).by("boss").ok("GET", "?unbilled=true"))["items"]} == set(gone)
    # Returned unrepaired or after a refusal, that is the reason; and a shop that makes no invoices here is never asked.
    back = await Desk(env).book()
    await back.ok("POST", f"{back.ticket}/stage", stage="returned_unrepaired")
    no = await Desk(env).book("342", approved=False)
    await no.ok("POST", f"{no.ticket}/price-answer", price_id=no.price_id, answer="declined", via="counter")
    await no.ok("POST", f"{no.ticket}/stage", stage="delivered")
    await _turn(env, "off")
    off = await Desk(env).book()
    await off.ok("POST", f"{off.ticket}/stage", stage="delivered")


async def test_after_the_invoice_parts_and_price_stay_until_it_is_returned():
    env = await _shop()
    await _open_books(env)
    desk = await Desk(env).book("342")
    part = (await desk.add())["parts"][0]
    first_press = desk.bill()
    first = (await desk.ok("POST", f"{desk.ticket}/invoice", **first_press))["bill"]["invoice"]
    for path, body in (("parts", desk.part()), (f"parts/{part['id']}/remove", {}), (f"parts/{part['id']}/price", {"price": "114"}), ("cancel", {})):
        await desk.no(409, first["number"], "POST", f"{desk.ticket}/{path}", **body)
    await desk.by("boss").no(409, first["number"], "POST", f"{desk.ticket}/price", amount="400")

    await _in_shop(env, lambda s: sales_service.return_sale(s, uuid.UUID(first["id"]), env["cashier_id"]))
    assert await _on_shelf(env) == 50
    await _books_agree(env)
    bill = await desk.ok("GET", f"{desk.ticket}/bill")
    assert (bill["invoice"], bill["can_change"], len(bill["parts"])) == (None, True, 1)
    await desk.price("400")
    late = await desk.ok("POST", f"{desk.ticket}/invoice", **{**first_press, "payments": [{"method": "credit"}]})  # doesn't bill again
    assert (late["already_recorded"], late["payments"]) == (True, [{"method": "cash", "amount": "342.00", "wallet_id": None}])
    assert (await desk.ok("GET", f"{desk.ticket}/bill"))["invoice"] is None
    second = (await desk.ok("POST", f"{desk.ticket}/invoice", **desk.bill()))["bill"]["invoice"]
    assert second["total"] == "400.00" and await _on_shelf(env) == 49  # the part left again, once
    await _books_agree(env)


async def test_a_part_taken_off_after_a_return_does_not_come_back_twice():
    env = await _shop()
    desk = await Desk(env).book("342")
    part = (await desk.add())["parts"][0]
    sale = (await desk.ok("POST", f"{desk.ticket}/invoice", **desk.bill()))["bill"]["invoice"]
    await _in_shop(env, lambda s: sales_service.return_sale(s, uuid.UUID(sale["id"]), env["cashier_id"]))
    await desk.ok("POST", f"{desk.ticket}/parts/{part['id']}/remove")
    assert await _on_shelf(env) == 50


async def test_a_shop_with_only_repairs_works_as_before_the_update():
    """Parts and invoice need stock and sales. A shop that never had them does nothing and loses nothing: its
    open tickets go on to the end, new ones are booked, its menu and its list of modules stay as they were."""
    env = await _shop()
    old = await Desk(env).book("342", approved=False)
    await _sql(env, "UPDATE tenants SET active_modules = '[\"core\", \"repairs\"]' WHERE id = :t", t=env["tenant_id"])

    async def menu():
        async with _client() as c:
            r = await c.get("/settings/screens", headers=_auth(env["desk"], env["tenant_id"]))
        assert r.status_code == 200, r.text
        return r.text
    assert "repairs.tickets" in await menu()

    listed = await old.ok("GET", "")
    assert [f"/{t['id']}" for t in listed["items"]] == [old.ticket]
    opened = await old.ok("GET", old.ticket)
    assert opened["item"]["price"]["amount"] == "342.00"
    for path in ("history", "messages"):
        await old.ok("GET", f"{old.ticket}/{path}")
    await old.ok("POST", f"{old.ticket}/price-answer", price_id=old.price_id, answer="approved", via="counter")
    await old.ready()
    assert (await old.ok("POST", f"{old.ticket}/stage", stage="delivered"))["item"]["stage"] == "delivered"

    new = await Desk(env).book("200")
    assert (await new.ok("POST", f"{new.ticket}/cancel"))["item"]["stage"] == "cancelled"
    # What it doesn't have isn't there for it, as for any module that is off.
    for method, path, body in (("GET", "bill", {}), ("POST", "parts", new.part()), ("POST", "invoice", new.bill())):
        await _off(new, method, path, **body)
    assert (await _sql(env, "SELECT active_modules FROM tenants WHERE id = :t", t=env["tenant_id"]))[0][0] == ["core", "repairs"]


async def _turn(env, value: str) -> None:
    """What the page that turns features on and off will write."""
    await _sql(env, "INSERT INTO workspace_choices (tenant_id, name, place_id, value, source) VALUES (:t, 'repairs.parts_invoice', :t, :v, 'hand') "
                    "ON CONFLICT (tenant_id, name, place_id) DO UPDATE SET value = :v", t=env["tenant_id"], v=value)


async def _off(desk, method, path, /, **body) -> None:
    r = await desk.call(method, f"{desk.ticket}/{path}", **body)
    assert (r.status_code, r.json().get("code")) == (404, "feature_off"), r.text


async def test_a_shop_that_turned_parts_and_invoice_off_isnt_asked_for_one_and_still_reads_those_it_made():
    env = await _shop()
    billed, later = await Desk(env).book("342"), await Desk(env).book("200")
    number = (await billed.ok("POST", f"{billed.ticket}/invoice", **billed.bill()))["bill"]["invoice"]["number"]
    await _turn(env, "off")

    assert (await later.ok("GET", later.ticket))["has_bill"] is False
    for method, path, body in (("GET", "bill", {}), ("POST", "parts", later.part()), ("POST", "invoice", later.bill())):
        await _off(later, method, path, **body)
    await later.ready()
    assert (await later.ok("POST", f"{later.ticket}/stage", stage="delivered"))["item"]["stage"] == "delivered"
    assert (await billed.ok("GET", billed.ticket))["has_bill"] is True
    assert (await billed.ok("GET", f"{billed.ticket}/bill"))["invoice"]["number"] == number
    page = await _printed(billed)
    assert (page.status_code, number in page.text) == (200, True), page.text[:300]


async def test_turning_parts_and_invoice_off_loses_no_part_that_is_on_a_ticket():
    """Nothing new is put on a ticket; what is on one is billed or goes back to the shelf, and the books agree all along."""
    env = await _shop()
    await _open_books(env)
    kept, taken_off, waits = [await Desk(env).book("342") for _ in range(3)]
    for desk in (kept, taken_off, waits):
        await desk.add()
    assert await _on_shelf(env) == 47
    await _turn(env, "off")

    for desk in (kept, taken_off, waits):
        assert (await desk.ok("GET", desk.ticket))["has_bill"] is True
        bill = await desk.ok("GET", f"{desk.ticket}/bill")
        assert (len(bill["parts"]), bill["adds"], bill["bills"], bill["can_change"], bill["can_bill"]) == (1, False, True, True, True)
    await _off(kept, "POST", "parts", **kept.part())
    await _off(kept, "GET", f"parts/search?search=ab&warehouse_id={env['warehouse_id']}")
    assert await _on_shelf(env) == 47
    await _books_agree(env)

    # It still doesn't close over a part nobody paid for: billed, or taken off.
    await kept.ready()
    assert (await kept.call("POST", f"{kept.ticket}/stage", stage="delivered")).status_code == 409
    done = await kept.ok("POST", f"{kept.ticket}/invoice", **kept.bill(stage="delivered"))
    assert (done["item"]["stage"], done["bill"]["invoice"]["total"]) == ("delivered", "342.00")

    part, = (await taken_off.ok("GET", f"{taken_off.ticket}/bill"))["parts"]
    left = await taken_off.ok("POST", f"{taken_off.ticket}/parts/{part['id']}/remove")
    assert (left["parts"], left["bills"], await _on_shelf(env)) == ([], False, 48)
    await taken_off.ready()
    assert (await taken_off.ok("POST", f"{taken_off.ticket}/stage", stage="delivered"))["item"]["stage"] == "delivered"
    await _books_agree(env)

    # On again: the ticket nobody touched is as it was, and takes parts.
    await _turn(env, "on")
    assert len((await waits.add())["parts"]) == 2
    assert await _on_shelf(env) == 47
    await _books_agree(env)


async def test_parts_come_off_a_ticket_in_a_shop_that_has_no_sales_any_more():
    env = await _shop()
    desk = await Desk(env).book("342")
    await desk.add()
    await _sql(env, "UPDATE tenants SET active_modules = active_modules - 'sales' WHERE id = :t", t=env["tenant_id"])
    bill = await desk.ok("GET", f"{desk.ticket}/bill")
    assert (len(bill["parts"]), bill["bills"], bill["can_change"], bill["can_bill"]) == (1, False, True, False)
    await _off(desk, "POST", "invoice", **desk.bill())
    await desk.ok("POST", f"{desk.ticket}/parts/{bill['parts'][0]['id']}/remove")
    assert await _on_shelf(env) == 50
    await desk.ready()
    assert (await desk.ok("POST", f"{desk.ticket}/stage", stage="delivered"))["item"]["stage"] == "delivered"


# ── A repair for nothing ─────────────────────────────────────────────────────────────────────────

async def test_a_free_repair_keeps_its_cost_and_is_not_counted_as_a_sale():
    env = await _shop()
    await _open_books(env)
    desk = await Desk(env).book()
    await desk.add()
    free = {**desk.bill(payments=[]), "price_id": None, "free_reason": "ضمان على التصليح اللي فات"}
    await desk.no(403, "بيحدد السعر", "POST", f"{desk.ticket}/invoice", **free)
    out = await desk.by("boss").ok("POST", f"{desk.ticket}/invoice", **free)
    assert out["bill"]["invoice"]["total"] == "0.00"
    assert await _sql(env, "SELECT i.list_price, i.unit_price, i.unit_cost FROM sale_items i") == [(114, 0, 60)]
    assert await _in_shop(env, lambda s: monthly_invoice_count(s, env["tenant_id"])) == 0
    owner = _auth(env["cashier_id"], env["tenant_id"])
    async with _client() as c:
        summary = (await c.get("/sales/summary", headers=owner)).json()
    assert summary["invoice_count"] == 0, summary
    await _books_agree(env)


async def test_the_owner_sees_which_repairs_brought_no_money_and_why():
    """One handed over with no invoice said its reason and not the price nobody billed. One made free, of labour alone, was
    an everyday invoice of 0.00, which «المهم» leaves out, and its reason was nowhere in the log."""
    env = await _shop()

    async def said(**asked) -> list:
        async with _client() as c:
            r = await c.get("/audit/activity", params=asked, headers=_auth(env["cashier_id"], env["tenant_id"]))
        assert r.status_code == 200, r.text
        return [(re.sub("[\u2068\u2069]", "", i["what"]), i) for i in r.json()["items"]]

    async def seen(kind, lang="ar") -> list:
        return [(what.split(" MNT-")[0], i["reason"], i["change"] and (i["change"]["name"], D(i["change"]["now"]["text"])))
                for what, i in await said(kind=kind, lang=lang) if "MNT-" in what]

    gone = await Desk(env).book("342")
    await gone.ready()
    await gone.ok("POST", f"{gone.ticket}/stage", stage="delivered", unbilled_reason="دفع لصاحب المحل")
    agreed, unpriced = await Desk(env).book("500"), await Desk(env).book()
    for desk, reason in ((agreed, "نفس العطل رجع"), (unpriced, "هدية لعميل قديم")):
        free = {**desk.bill(payments=[]), "price_id": None, "free_reason": reason}
        for _ in range(2):  # the same press again is no second free repair
            await desk.by("boss").ok("POST", f"{desk.ticket}/invoice", **free)
    for kind in ("main", "look"):
        assert await seen(kind) == [("تسجيل صيانة مجانية", "هدية لعميل قديم", None), ("تسجيل صيانة مجانية", "نفس العطل رجع", ("المتفق عليه", D(500))),
                                    ("تسليم جهاز صيانة من غير فاتورة", "دفع لصاحب المحل", ("المتفق عليه", D(342)))], kind
    assert [what for what, *_ in await seen("look", "en")] == ["Recorded a free repair"] * 2 + ["Handed over a repaired device with no invoice"]
    # The item labour is sold as was added by nobody: it is there only for who asks for everything.
    labour = "إضافة صنف «مصنعية صيانة»"
    assert labour not in [what for what, _ in await said(kind="main")] and [what for what, _ in await said()].count(labour) == 1
    # Each in its ticket's branch, whose manager sees it.
    rows = await _sql(env, "SELECT action_type, branch_id FROM audit_log WHERE tenant_id = :t AND entity_type = 'repair_ticket'", t=env["tenant_id"])
    assert sorted((a, str(b)) for a, b in rows) == sorted((a, str(env["warehouse_id"])) for a in ("free_repair", "free_repair", "hand_over_unbilled"))


# ── The books ────────────────────────────────────────────────────────────────────────────────────

async def test_books_opened_or_a_cost_found_while_a_part_is_out_still_agree():
    env = await _shop()
    late = await _product(env)
    desk = await Desk(env).book("600")
    await desk.add()
    await _open_books(env)  # with one part of 60 on the ticket
    await _books_agree(env)
    await desk.add(late, "2")
    await _in_shop(env, lambda s: first_costs(s, {late: D("35")}, env["cashier_id"]))
    await _books_agree(env)
    await desk.ok("POST", f"{desk.ticket}/invoice", **desk.bill())
    await _books_agree(env)
    assert await _sql(env, "SELECT SUM(l.debit - l.credit) FROM acc_lines l JOIN acc_accounts a ON a.id = l.account_id WHERE a.role = 'cogs'") == [(D("130.00"),)]


def test_whatever_repairs_refuses_is_said_in_english_too():
    system = Path(__file__).resolve().parents[3]
    words = "".join((system / f).read_text(encoding="utf-8") for f in (
        "core/frontend/src/lib/refusals.ts", "erp/frontend/src/activities/general/modules/repairs/repairsStrings.ts"))
    refusals = {k: v for m in (bill, parts, service, warranty) for k, v in vars(m).items() if k.isupper() and isinstance(v, str) and re.search("[\u0600-\u06ff]", v)}
    assert {"OVER_PRICE", "STILL_ON", "PRICE_CHANGED"} <= refusals.keys()
    for own in ("NOT_BILLED", "NOT_PRICED", "HELD_CANCEL", "HELD_DONE"):  # the answer itself brings its English (NOT_BILLED_EN)
        assert getattr(parts, f"{own}_EN") and refusals.pop(own)
    del refusals["REST"]  # why money was given back, kept with it: no refusal
    assert [k for k, v in refusals.items() if '"' + re.sub(r"\{\w+\}", "{}", v) + '": "' not in words] == []


def test_accounting_knows_every_record_goods_leave_for():
    assert common.AHEAD == ahead.RECORDS


async def test_nobody_sees_or_bills_another_shops_ticket():
    a, b = await _shop(), await _shop()
    desk = await Desk(a).book("342")
    stranger = Desk(b, "boss", desk.ticket)
    for method, path, body in (("GET", "bill", {}), ("POST", "parts", stranger.part()), ("POST", "invoice", desk.bill())):
        await stranger.no(404, "غير موجودة", method, f"{desk.ticket}/{path}", **body)
    assert [await _sql(shop, "SELECT count(*) FROM sales") for shop in (a, b)] == [[(0,)], [(0,)]]
