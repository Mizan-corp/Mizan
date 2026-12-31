"""Money taken for a repair before its invoice, through the API and against the database: the drawer it is in, the invoice
that takes it off, and a ticket that never ends over it in silence."""
import asyncio
import re
import uuid
from datetime import timedelta
from decimal import Decimal as D
from pathlib import Path

from app.activities.general.modules.pos import service as pos_service
from app.activities.general.modules.repairs import bill, deposits, parts, receipt
from app.activities.general.modules.sales.services import held
from app.activities.general.modules.sales.services import sales as sales_service
from app.platform.tenancy import clock
from tests.test_money_flows_sales import cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_record_sale import _another_user, _in_shop, _sql
from tests.test_repairs_bill import DESK, Desk, _off, _shop, _turn
from tests.test_repairs_branch import _branch, _works_in
from tests.test_repairs_inspection import UNREPAIRED, _ask, _electronics, _paper


async def _take(desk, amount, method="cash", **over) -> dict:
    return await desk.ok("POST", f"{desk.ticket}/deposits", **_money(desk, amount, method, **over))


def _money(desk, amount, method="cash", **over) -> dict:
    return {"request_id": str(uuid.uuid4()), "amount": amount, "method": method, "warehouse_id": str(desk.env["warehouse_id"]), **over}


def _back(desk, **over) -> dict:
    return {"request_id": str(uuid.uuid4()), "warehouse_id": str(desk.env["warehouse_id"]), "reason": "العميل طلبها", **over}


async def _shift(env, who="desk") -> dict:
    return await _in_shop(env, lambda s: pos_service.compute_summary(s, env[f"{who}_shift"]))


async def _drawer(env, who="desk") -> D:
    return D((await _shift(env, who))["expected_balance"])


async def _paid_how(desk) -> dict[str, D]:
    rows = await _sql(desk.env, "SELECT p.method, p.amount FROM sale_payments p JOIN sales s ON s.id = p.sale_id WHERE s.from_record = :r",
                      r=uuid.UUID(desk.ticket[1:]))
    return {str(m): D(a) for m, a in rows}


# ── The inspection's money up front ────────────────────────────────────────

async def test_an_inspections_money_comes_off_the_repair_or_stays_on_top_and_is_in_the_drawer_once():
    env = await _electronics()
    drawer = D(0)
    for off, total, left in ((True, "1850.00", "1750.00"), (False, "1950.00", "1850.00")):
        desk = await Desk(env).book()
        await _ask(desk, "100", purpose="inspection")
        inspection = desk.price_id
        paid = (await _take(desk, "100"))["bill"]["held"]
        assert (paid["total"], paid["left"], paid["over"], [p["amount"] for p in paid["payments"]]) == ("100.00", "0.00", None, ["100.00"])
        assert await _drawer(env) == (drawer := drawer + 100), "in the drawer at once"
        # No invoice was made, so the repair is priced as if nothing had happened.
        await _ask(desk, "1850", inspection={"price_id": inspection, "off": off})
        assert (await desk.ok("GET", f"{desk.ticket}/bill"))["held"]["left"] == left
        invoice = (await desk.ok("POST", f"{desk.ticket}/invoice", **desk.bill(stage="delivered")))["bill"]
        assert (invoice["invoice"]["total"], invoice["invoice"]["paid"], invoice["invoice"]["paid_before"]) == (total, total, "100.00")
        assert invoice["held"]["total"] == "0.00" and not invoice["takes_deposit"]
        assert await _paid_how(desk) == {"held": D(100), "cash": D(left)}
        assert await _drawer(env) == (drawer := drawer + D(left))


async def test_a_repair_declined_leaves_the_inspection_paid_and_its_invoice_takes_nothing_more():
    env = await _electronics()
    desk = await Desk(env).book()
    await _ask(desk, "100", purpose="inspection")
    inspection = desk.price_id
    await _take(desk, "100")
    await _ask(desk, "1850", "declined", inspection={"price_id": inspection, "off": True})
    bill_now = await desk.ok("GET", f"{desk.ticket}/bill")
    assert bill_now["agreed_inspection"] == {"id": inspection, "amount": "100.00"} and bill_now["held"]["left"] is None
    # No money changes hands, so no open shift is asked for.
    await _sql(env, "UPDATE shifts SET status = 'closed', closed_at = now() WHERE id = :s", s=env["desk_shift"])
    body = desk.bill(price_id=inspection, inspection_only=True, payments=[], stage=UNREPAIRED)
    for again in (False, True):
        done = await desk.ok("POST", f"{desk.ticket}/invoice", **body)
        assert (done["already_recorded"], done["item"]["stage"], done["item"]["price"]["purpose"]) == (again, UNREPAIRED, "inspection")
    assert (done["bill"]["invoice"]["total"], done["bill"]["invoice"]["paid_before"], done["bill"]["held"]["total"]) == ("100.00", "100.00", "0.00")
    assert await _paid_how(desk) == {"held": D(100)}
    assert "الكشف 100 ج.م" in await _paper(desk)


async def test_only_an_inspection_the_customer_agreed_to_is_billed_alone():
    desk = await Desk(await _electronics()).book("1850")
    await desk.no(409, bill.NO_INSPECTION, "POST", f"{desk.ticket}/invoice", **desk.bill(inspection_only=True, payments=[]))
    other = await Desk(desk.env).book()
    await _ask(other, "100", purpose="inspection")
    agreed = other.price_id
    await _ask(other, "1850", inspection={"price_id": agreed, "off": True})
    await other.no(409, "السعر اتغيّر", "POST", f"{other.ticket}/invoice", **other.bill(inspection_only=True))  # the repair's id
    assert (await other.ok("GET", other.ticket))["item"]["price"]["purpose"] == "repair", "a refusal changes no price"


# ── Taking it ──────────────────────────────────────────────────────────────

async def test_the_same_press_twice_at_once_is_one_payment():
    env = await _shop()
    desk = await Desk(env).book("650")
    body = _money(desk, "200")
    both = await asyncio.gather(*(desk.call("POST", f"{desk.ticket}/deposits", **body) for _ in range(2)))
    assert [r.status_code for r in both] == [200, 200], [r.text for r in both]
    assert len({r.json()["payment_id"] for r in both}) == 1 and await _drawer(env) == 200
    # Sent once more after the invoice: still the first answer.
    await desk.ok("POST", f"{desk.ticket}/invoice", **desk.bill(stage="delivered"))
    assert (await desk.ok("POST", f"{desk.ticket}/deposits", **body))["payment_id"] == both[0].json()["payment_id"]
    assert await _drawer(env) == 650
    await desk.no(409, "ليها فاتورة", "POST", f"{desk.ticket}/deposits", **_money(desk, "10"))


async def test_never_more_than_the_price_and_any_amount_before_there_is_one():
    env = await _shop()
    desk = await Desk(env).book()
    paid = (await _take(desk, "500"))["bill"]["held"]
    assert (paid["total"], paid["left"], paid["over"]) == ("500.00", None, None)
    await desk.price("650")
    await desk.no(409, "قلّل المبلغ", "POST", f"{desk.ticket}/deposits", **_money(desk, "150.01"))
    assert await _drawer(env) == 500, "nothing of a refused one stays"
    done = (await _take(desk, "150"))["bill"]
    assert (done["held"]["left"], len(done["held"]["payments"]), done["takes_deposit"]) == ("0.00", 2, False)
    # The price goes down after it: what will be over is said.
    await desk.price("400")
    assert (await desk.ok("GET", f"{desk.ticket}/bill"))["held"]["over"] == "250.00"


async def test_a_wrong_amount_is_put_right_by_who_took_it():
    env = await _shop()
    desk = await Desk(env).book("650")
    wrong = (await _take(desk, "300"))["payment_id"]
    fix = {"request_id": str(uuid.uuid4()), "amount": "200", "method": "cash", "reason": "كتبت 300 بدل 200"}
    await desk.by("boss").no(403, "اللي استلم الدفعة", "POST", f"{desk.ticket}/deposits/{wrong}/correct", **fix)
    for _ in range(2):
        paid = (await desk.ok("POST", f"{desk.ticket}/deposits/{wrong}/correct", **fix))["bill"]["held"]
        assert (paid["total"], [p["amount"] for p in paid["payments"]]) == ("200.00", ["200.00"])
    assert await _drawer(env) == 200
    right = paid["payments"][0]["id"]
    await desk.no(409, "قلّل المبلغ", "POST", f"{desk.ticket}/deposits/{right}/correct", **{**fix, "request_id": str(uuid.uuid4()), "amount": "651"})
    assert await _drawer(env) == 200


async def test_a_card_or_a_transfer_goes_into_the_bank_account_named_and_comes_back_out_of_it():
    env = await _shop()
    bank, other = uuid.uuid4(), uuid.uuid4()
    for i, name, kind in ((bank, "بنك مصر", "bank"), (other, "خزنة", "permanent")):
        await _sql(env, "INSERT INTO safes (id, tenant_id, name, safe_type, balance) VALUES (:i, :t, :n, :k, 0)", i=i, t=env["tenant_id"], n=name, k=kind)

    async def holds() -> D:
        return (await _sql(env, "SELECT balance FROM safes WHERE id = :i", i=bank))[0][0]
    desk = await Desk(env).book("650")
    for wrong in ({}, {"safe_id": str(other)}, {"safe_id": str(uuid.uuid4())}):
        r = await desk.call("POST", f"{desk.ticket}/deposits", **_money(desk, "200", "card", **wrong))
        assert r.status_code in (400, 404) and "safe_id" in r.text, r.text
    held = (await _take(desk, "200", "card", safe_id=str(bank)))["bill"]["held"]["payments"][0]
    assert (held["method"], held["place"], held["safe_id"]) == ("card", "بنك مصر", str(bank))
    assert (await holds(), await _drawer(env)) == (D(200), D(0)), "not in the drawer"
    await _take(desk, "50", "bank")  # a transfer nobody named an account for is recorded, and moves no account
    await desk.by("boss").ok("POST", f"{desk.ticket}/deposits/give-back", **_back(desk, amount="100"))
    assert await holds() == D(150), "the transfer's 50 first, being the newest, then 50 out of the account the card went into"
    pays = [{"method": "card", "safe_id": str(bank)}]
    done = (await desk.ok("POST", f"{desk.ticket}/invoice", **desk.bill(payments=pays, stage="delivered")))["bill"]
    assert (done["invoice"]["paid"], done["invoice"]["paid_before"]) == ("650.00", "150.00")
    assert await holds() == D(650) and await _paid_how(desk) == {"held": D(150), "card": D(500)}


async def test_who_may_take_it_and_what_a_shop_with_it_off_still_finishes():
    env = await _shop()
    env["tech"] = await _another_user(env, "repairs:view", "repairs:manage")
    desk = await Desk(env).book("650")
    await _take(desk, "200")
    tech = desk.by("tech")
    for path, body in (("deposits", _money(desk, "10")), ("deposits/give-back", _back(desk))):
        assert (await tech.call("POST", f"{desk.ticket}/{path}", **body)).status_code == 403
    body = {"held": "back", "request_id": str(uuid.uuid4()), "warehouse_id": str(env["warehouse_id"])}
    await tech.no(403, deposits.NOT_YOURS, "POST", f"{desk.ticket}/cancel", **body)
    other = Desk(await _shop(), ticket=desk.ticket)
    assert (await other.call("POST", f"{desk.ticket}/deposits", **_money(other, "10"))).status_code == 404
    await _turn(env, "off")
    await _off(desk, "POST", "deposits", **_money(desk, "10"))
    now = await desk.ok("GET", f"{desk.ticket}/bill")
    assert (now["adds"], now["bills"], now["takes_deposit"], now["held"]["total"]) == (False, True, False, "200.00")
    done = await desk.ok("POST", f"{desk.ticket}/invoice", **desk.bill(stage="delivered"))
    assert done["bill"]["invoice"]["paid_before"] == "200.00"


# ── Two branches ───────────────────────────────────────────────────────────

async def test_taken_in_one_branch_and_billed_in_another_neither_shift_counts_it_twice():
    env = await _shop()
    env["other_id"] = await _branch(env, "المعادي")
    env["there"], env["there_shift"] = await _another_user(env, *DESK), uuid.uuid4()
    await _works_in(env, "there", env["other_id"])
    await _sql(env, "INSERT INTO shifts (id, tenant_id, cashier_id, warehouse_id, status, initial_amount, started_at) VALUES (:id, :t, :u, :w, 'open', 0, now())",
               id=env["there_shift"], t=env["tenant_id"], u=env["there"], w=env["other_id"])
    desk = await Desk(env).book("650")
    await _take(desk, "200")
    await desk.ok("POST", f"{desk.ticket}/branch", warehouse_id=str(env["other_id"]))
    there = desk.by("there")
    # A drawer of a branch the person doesn't work in takes nothing.
    assert (await there.call("POST", f"{desk.ticket}/deposits", **_money(desk, "10"))).status_code == 403
    done = await there.ok("POST", f"{desk.ticket}/invoice", **desk.bill(warehouse_id=str(env["other_id"]), stage="delivered"))
    assert (done["bill"]["invoice"]["total"], done["bill"]["invoice"]["paid_before"]) == ("650.00", "200.00")

    took, billed = await _shift(env), await _shift(env, "there")
    assert (D(took["expected_balance"]), D(took["held_taken_total"]), D(took["sales_total"])) == (D(200), D(200), D(0))
    assert (D(billed["expected_balance"]), D(billed["held_taken_total"]), D(billed["sales_total"])) == (D(450), D(0), D(450))  # «مبيعات نقدي»
    assert {p["method"]: D(str(p["total"])) for p in billed["payment_breakdown"]} == {"cash": D(450), "held": D(200)}
    assert D(took["expected_balance"]) + D(billed["expected_balance"]) == 650, "what the customer paid, once"
    said = await _sql(env, "SELECT action_type, branch_id FROM audit_log WHERE tenant_id = :t AND entity_type = 'held_payment'", t=env["tenant_id"])
    assert [tuple(r) for r in said] == [("take", env["warehouse_id"])], "read by the manager of the branch that took it"


async def test_money_given_back_in_another_branch_comes_out_of_its_drawer_and_is_in_its_log():
    env = await _shop()
    env["other_id"] = await _branch(env, "المعادي")
    env["there"], env["there_shift"] = await _another_user(env, *DESK, "sales:return"), uuid.uuid4()
    await _works_in(env, "there", env["other_id"])
    await _sql(env, "INSERT INTO shifts (id, tenant_id, cashier_id, warehouse_id, status, initial_amount, started_at) VALUES (:id, :t, :u, :w, 'open', 500, now())",
               id=env["there_shift"], t=env["tenant_id"], u=env["there"], w=env["other_id"])
    desk = await Desk(env).book("650")
    await _take(desk, "200")
    await desk.ok("POST", f"{desk.ticket}/branch", warehouse_id=str(env["other_id"]))
    await desk.by("there").ok("POST", f"{desk.ticket}/deposits/give-back", **_back(desk, amount="50", warehouse_id=str(env["other_id"])))
    assert (await _drawer(env), await _drawer(env, "there")) == (D(200), D(450))
    said = await _sql(env, "SELECT action_type, branch_id FROM audit_log WHERE tenant_id = :t AND entity_type = 'held_payment' ORDER BY created_at", t=env["tenant_id"])
    assert [tuple(r) for r in said] == [("take", env["warehouse_id"]), ("give_back", env["other_id"])], "each branch's manager reads what happened in it"


# ── A ticket's end ─────────────────────────────────────────────────────────

async def test_cancelling_asks_what_becomes_of_the_money():
    env = await _shop()
    desk = await Desk(env).book("650")
    await _take(desk, "200")
    r = await desk.call("POST", f"{desk.ticket}/cancel")
    assert (r.status_code, r.json()["code"], "Choose first" in r.json()["detail_en"]) == (409, "money_held", True)
    assert not (await desk.ok("GET", desk.ticket))["item"]["cancelled"]
    body = {"held": "back", "request_id": str(uuid.uuid4()), "warehouse_id": str(env["warehouse_id"]), "internal_note": "العميل سافر"}
    for _ in range(2):
        assert (await desk.ok("POST", f"{desk.ticket}/cancel", **body))["item"]["cancelled"]
    assert await _drawer(env) == 0, "given back once"
    [(why,)] = await _sql(env, "SELECT reason FROM held_uses WHERE tenant_id = :t AND kind = 'back'", t=env["tenant_id"])
    assert why == "التذكرة اتلغت — العميل سافر"


async def test_a_customer_who_is_not_there_finds_it_later():
    env = await _shop()
    desk = await Desk(env).book("650")
    await _take(desk, "200")
    assert (await desk.ok("POST", f"{desk.ticket}/cancel", held="later"))["item"]["cancelled"]
    now = await desk.ok("GET", f"{desk.ticket}/bill")
    assert (now["held"]["total"], now["takes_deposit"]) == ("200.00", False)
    await desk.no(409, "", "POST", f"{desk.ticket}/deposits", **_money(desk, "10"))
    left = await desk.ok("POST", f"{desk.ticket}/deposits/give-back", **_back(desk, amount="50"))
    assert left["held"]["total"] == "150.00"
    assert (await desk.ok("POST", f"{desk.ticket}/deposits/give-back", **_back(desk)))["held"]["total"] == "0.00"
    assert await _drawer(env) == 0


async def test_cancelling_gives_nothing_back_when_it_is_refused():
    env = await _shop()
    desk = await Desk(env).book("650")
    await _take(desk, "200")
    await desk.ok("POST", f"{desk.ticket}/parts", **desk.part())
    body = {"held": "back", "request_id": str(uuid.uuid4()), "warehouse_id": str(env["warehouse_id"])}
    await desk.by("boss").no(409, "فيه قطع على التذكرة", "POST", f"{desk.ticket}/cancel", **body)
    assert (await desk.ok("GET", f"{desk.ticket}/bill"))["held"]["total"] == "200.00"
    assert (await _drawer(env), await _drawer(env, "boss")) == (200, 0)


async def test_an_inspection_done_is_not_given_back_by_the_desk_alone():
    env = await _electronics()
    desk = await Desk(env).book()
    await _ask(desk, "100", purpose="inspection")
    await _take(desk, "100")
    body = {"held": "back", "request_id": str(uuid.uuid4()), "warehouse_id": str(env["warehouse_id"])}
    await _sql(env, "UPDATE repair_tickets SET step = 1 WHERE id = :i", i=uuid.UUID(desk.ticket[1:]))  # inspected
    await desk.no(403, "صلاحية المرتجعات", "POST", f"{desk.ticket}/cancel", **body)
    assert not (await desk.ok("GET", desk.ticket))["item"]["cancelled"]
    assert (await desk.ok("POST", f"{desk.ticket}/cancel", held="later"))["item"]["cancelled"]


async def test_no_device_leaves_with_money_held_and_no_invoice():
    env = await _shop()
    desk = await Desk(env).book("650")
    await _take(desk, "200")
    await desk.ready()
    for reason in ({}, {"unbilled_reason": "دفع لصاحب المحل"}):
        r = await desk.call("POST", f"{desk.ticket}/stage", stage="delivered", **reason)
        assert (r.status_code, r.json()["code"]) == (409, "money_held")
    await desk.by("boss").ok("POST", f"{desk.ticket}/deposits/give-back", **_back(desk))
    assert (await desk.ok("POST", f"{desk.ticket}/stage", stage="delivered", unbilled_reason="دفع لصاحب المحل"))["item"]["unbilled"]


async def test_what_the_invoice_leaves_is_given_back_put_on_his_account_or_kept():
    env = await _shop()
    customer = uuid.uuid4()
    await _sql(env, "INSERT INTO customers (id, tenant_id, name, is_cash) VALUES (:i, :t, 'منى', false)", i=customer, t=env["tenant_id"])

    async def paid_too_much() -> Desk:
        desk = await Desk(env).book("650")
        await _take(desk, "300")
        await desk.price("250")
        return desk
    before = D(0)
    desk = await paid_too_much()
    # The desk may not give it back, and nothing of the invoice stays then; without that it is made, and the rest is kept.
    await desk.no(403, "صلاحية المرتجعات", "POST", f"{desk.ticket}/invoice", **desk.bill(payments=[], rest="back", stage="delivered"))
    done = await desk.ok("POST", f"{desk.ticket}/invoice", **desk.bill(payments=[], stage="delivered"))
    assert (done["item"]["stage"], done["bill"]["held"]["total"], done["bill"]["invoice"]["paid_before"]) == ("delivered", "50.00", "250.00")
    assert await _drawer(env) == (before := before + 300)

    desk = await paid_too_much()
    body = desk.bill(payments=[], rest="back", stage="delivered")
    for _ in range(2):
        assert (await desk.by("boss").ok("POST", f"{desk.ticket}/invoice", **body))["bill"]["held"]["total"] == "0.00"
    assert (await _drawer(env), await _drawer(env, "boss")) == (before := before + 300, -50)

    desk = await paid_too_much()
    await desk.no(400, "اختار العميل", "POST", f"{desk.ticket}/invoice", **desk.bill(payments=[], rest="account"))
    done = await desk.ok("POST", f"{desk.ticket}/invoice", **desk.bill(payments=[], rest="account", customer_id=str(customer)))
    assert done["bill"]["held"]["total"] == "0.00" and await _drawer(env) == before + 300
    [(on_account,)] = await _sql(env, "SELECT SUM(amount) FROM customer_payments WHERE customer_id = :c", c=customer)
    assert D(on_account) == 50


async def test_a_returned_invoice_leaves_the_money_held_again():
    env = await _shop()
    desk = await Desk(env).book("650")
    await _take(desk, "200")
    invoice = (await desk.ok("POST", f"{desk.ticket}/invoice", **desk.bill()))["bill"]["invoice"]
    await _in_shop(env, lambda s: sales_service.return_sale(s, uuid.UUID(invoice["id"]), env["boss"]))
    now = await desk.ok("GET", f"{desk.ticket}/bill")
    assert (now["invoice"], now["held"]["total"], now["held"]["left"]) == (None, "200.00", "450.00")


# ── Paper and words ────────────────────────────────────────────────────────

async def test_the_intake_receipt_says_what_was_paid_and_the_handover_one_does_not():
    env = await _shop()
    desk = await Desk(env).book("650")
    assert "مدفوع قبل الفاتورة" not in await _paper(desk)
    await _take(desk, "200")
    assert re.search(r"مدفوع قبل الفاتورة 200 ج\.م", await _paper(desk))
    assert "Paid before the invoice 200 EGP" in await _paper(desk, "en")
    await desk.ok("POST", f"{desk.ticket}/invoice", **desk.bill(stage="delivered"))
    assert "مدفوع قبل" not in await _paper(desk)


# ── Paid before the shop had Mizan ─────────────────────────────────────────

def _old(desk, amount, **over) -> dict:
    return {"request_id": str(uuid.uuid4()), "amount": amount, "paid_on": str(clock.today() - timedelta(days=3)), "warehouse_id": str(desk.env["warehouse_id"]), **over}


async def test_what_was_paid_before_mizan_comes_off_the_bill_and_goes_back_out_of_the_drawer():
    env = await _shop()
    env["owner"] = await _another_user(env, *DESK, "finance", "sales:return")
    await _sql(env, "INSERT INTO user_warehouses (user_id, warehouse_id) VALUES (:u, :w)", u=env["owner"], w=env["warehouse_id"])
    desk = await Desk(env).book("650")
    owner, path = desk.by("owner"), f"{desk.ticket}/deposits/before"
    await desk.no(403, "صلاحية المالية", "POST", path, **_old(desk, "300"))
    await owner.no(400, "قبل النهارده", "POST", path, **_old(desk, "300", paid_on=str(clock.today())))
    await owner.no(409, "قلّل المبلغ", "POST", path, **_old(desk, "651"))
    wrong = (await owner.ok("POST", path, **_old(desk, "500")))["payment_id"]
    fix = {"request_id": str(uuid.uuid4()), "amount": "300", "reason": "كتبت 500 بدل 300"}
    paid = (await owner.ok("POST", f"{path}/{wrong}/correct", **fix))["bill"]["held"]
    old = paid["payments"][0]
    assert (paid["total"], paid["left"], old["method"], old["paid_on"], old["place"]) == ("300.00", "350.00", "before", _old(desk, "1")["paid_on"], None)
    await owner.no(409, "مابيتقلبوش", "POST", f"{desk.ticket}/deposits/{old['id']}/correct", **{**fix, "request_id": str(uuid.uuid4()), "method": "cash"})
    assert "300" in await _paper(desk) and await _drawer(env) == 0
    # The price went down after it, so some of it is his: it leaves a drawer that has it, and only when somebody says so.
    await desk.price("250")
    boss = desk.by("boss")
    body = desk.bill(price_id=desk.price_id, payments=[], rest="back", stage="delivered")
    await boss.no(400, "اختار هترجع منين", "POST", f"{desk.ticket}/invoice", **body)
    assert (await desk.ok("GET", f"{desk.ticket}/bill"))["invoice"] is None, "both or neither"
    await _take(Desk(env, "boss", (await Desk(env).book()).ticket), "80")
    done = await boss.ok("POST", f"{desk.ticket}/invoice", **{**body, "before_from": {"method": "cash"}})
    assert (done["bill"]["invoice"]["paid_before"], done["bill"]["held"]["total"]) == ("250.00", "0.00")
    assert await _paid_how(desk) == {"held": D(250)} and await _drawer(env, "boss") == 30


async def test_a_ticket_with_old_money_is_cancelled_and_the_money_comes_from_where_they_say():
    env = await _shop()
    env["owner"] = await _another_user(env, *DESK, "finance", "sales:return")
    await _sql(env, "INSERT INTO user_warehouses (user_id, warehouse_id) VALUES (:u, :w)", u=env["owner"], w=env["warehouse_id"])
    desk = await Desk(env, "owner").book("650")
    safe = uuid.uuid4()
    await _sql(env, "INSERT INTO safes (id, tenant_id, name, safe_type, balance) VALUES (:i, :t, 'خزنة', 'permanent', 500)", i=safe, t=env["tenant_id"])
    never = (await desk.ok("POST", f"{desk.ticket}/deposits/before", **_old(desk, "40")))["payment_id"]
    gone = await desk.ok("POST", f"{desk.ticket}/deposits/before/{never}/correct", request_id=str(uuid.uuid4()), reason="ماكانش دافع")
    assert gone["bill"]["held"]["payments"] == []
    await desk.ok("POST", f"{desk.ticket}/deposits/before", **_old(desk, "300"))
    body = {"held": "back", "request_id": str(uuid.uuid4()), "warehouse_id": str(env["warehouse_id"])}
    await desk.no(400, "اختار هترجع منين", "POST", f"{desk.ticket}/cancel", **body)
    assert not (await desk.ok("GET", desk.ticket))["item"]["cancelled"]
    done = await desk.ok("POST", f"{desk.ticket}/cancel", **body, before_from={"method": "cash", "safe_id": str(safe)})
    assert done["item"]["cancelled"]
    assert (await _sql(env, "SELECT balance FROM safes WHERE id = :i", i=safe))[0][0] == 200


async def test_every_list_calls_it_a_deposit_by_the_same_word():
    env = await _electronics()
    desk = await Desk(env).book()
    await _take(desk, "50")
    await _ask(desk, "100", purpose="inspection")
    await _take(desk, "50")
    code = (await desk.ok("GET", desk.ticket))["item"]["tracking_code"]
    labels = await _sql(env, "SELECT label FROM held_payments WHERE tenant_id = :t ORDER BY created_at", t=env["tenant_id"])
    assert [n for [n] in labels] == [f"مقدم صيانة {code}", f"مقدم كشف {code}"]


def test_nothing_of_repairs_uses_the_word_that_has_a_meaning_in_law():
    """«عربون»: whoever backs out may lose it. Mizan doesn't write a shop's terms."""
    here = Path(__file__).resolve().parents[3]
    for folder in ("core/backend/app/activities/general/modules/repairs", "erp/frontend/src/activities/general/modules/repairs"):
        for path in (here / folder).rglob("*.*"):
            if path.suffix in (".py", ".json", ".ts", ".tsx", ".md"):
                assert "عربون" not in path.read_text(encoding="utf-8"), path.name


def test_whatever_it_refuses_is_said_in_english_too():
    words = (Path(__file__).resolve().parents[3] / "core/frontend/src/lib/refusals.ts").read_text(encoding="utf-8")
    # MoneyHeld brings its own; sales' are the ones these windows can bring up.
    refusals = [deposits.CLOSED_TICKET, deposits.NOT_YOURS, deposits.TOO_MUCH, bill.NO_INSPECTION, held.NO_SHIFT, held.OTHER_FIGURES, held.NEEDS_REASON,
                held.NOT_YOURS, *re.findall(r'(?:ForbiddenError|ConflictError|NotFoundError|BusinessError)\(f?"([^"]+)"\)', Path(held.__file__).read_text(encoding="utf-8"))]
    assert [r for r in refusals if '"' + re.sub(r"\{\w+\}", "{}", r) + '": "' not in words] == []
    assert parts.HELD_CANCEL_EN and parts.HELD_DONE_EN and all(receipt.WORDS["held"])
