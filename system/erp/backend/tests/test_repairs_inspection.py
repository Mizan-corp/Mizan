"""A price for the inspection alone, when nothing is repaired: asked and answered like any price, it starts no repair, and the
invoice, the paper, the message and the tracking page all call it what it is."""
import json
import re
import uuid

from app.activities.general.modules.repairs import tracking
from app.activities.general.modules.sales.services import sales as sales_service
from app.platform.site import render
from tests.test_money_flows_sales import cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_record_sale import _in_shop, _sql
from tests.test_repairs_bill import Desk, _shop
from tests.test_repairs_customer import _words
from tests.test_reporting import _auth, _client

UNREPAIRED = "returned_unrepaired"


async def _electronics() -> dict:
    env = await _shop()
    await _sql(env, "UPDATE tenants SET sector = 'electronics' WHERE id = :t", t=env["tenant_id"])
    return env


async def _ask(desk, amount, answer="approved", **over) -> dict:
    """Priced by the boss, then answered at the counter: the ticket after it."""
    given = (await desk.by("boss").ok("POST", f"{desk.ticket}/price", amount=amount, **over))["item"]
    desk.price_id = given["price"]["id"]
    if answer is None:
        return given
    return (await desk.ok("POST", f"{desk.ticket}/price-answer", price_id=desk.price_id, answer=answer, via="counter"))["item"]


async def _paper(desk, lang="ar") -> str:
    async with _client() as c:
        h = _auth(desk.env["boss"], desk.env["tenant_id"])
        token = (await c.post("/auth/print-token", json={}, headers=h)).json()["token"]
        r = await c.get(f"/repairs/tickets{desk.ticket}/receipt", params={"token": token, "lang": lang}, headers={"accept": "text/html"})
        assert r.status_code == 200, r.text
        return _words(r.text)


async def test_an_inspections_price_is_answered_like_any_and_starts_no_repair():
    desk = await Desk(await _electronics()).book()
    item = await _ask(desk, "1850", "declined", note="تغيير الشاشة")
    assert (item["stage"], item["price"]["purpose"]) == ("declined", "repair"), "a price is a repair's unless said"
    asked = await _ask(desk, "100", None, purpose="inspection")
    assert (asked["stage"], asked["price"]["purpose"], asked["price"]["state"]) == ("declined", "inspection", "asked")
    assert (await _ask(desk, "100", purpose="inspection"))["stage"] == "declined", "his yes is to the inspection, not to a repair"
    # The same amount for the other purpose is another price: he hasn't answered it, and it moves the ticket as a repair's does.
    again = await _ask(desk, "100", None, inspection={"price_id": desk.price_id, "off": True})
    assert (again["stage"], again["price"]["purpose"], again["price"]["state"]) == ("quote_sent", "repair", "asked")
    prices = (await desk.ok("GET", desk.ticket))["prices"]
    assert [(p["purpose"], p["state"]) for p in prices] == [("repair", "asked"), ("inspection", "approved"), ("repair", "declined")]
    await desk.by("boss").no(422, "purpose", "POST", f"{desk.ticket}/price", amount="100", purpose="visit")


async def test_a_repair_after_an_agreed_inspection_says_whether_it_comes_off():
    env = await _electronics()
    desk = await Desk(env).book()
    await _ask(desk, "100", purpose="inspection")
    inspection, price = desk.price_id, f"{desk.ticket}/price"
    await desk.by("boss").no(409, "يتخصم من سعر الإصلاح ولا يتدفع فوقه", "POST", price, amount="1850")
    await desk.by("boss").no(409, "السعر اتغيّر", "POST", price, amount="1850", inspection={"price_id": str(uuid.uuid4()), "off": True})

    async def given(off, amount="1850") -> tuple:
        got = (await _ask(desk, amount, None, inspection={"price_id": inspection, "off": off}))["price"]
        return got["amount"], got["inspection"], got["state"]
    assert await given(True) == ("1850.00", "0.00", "asked")
    assert "ومش هتدفع الكشف فوقه." in (await desk.ok("GET", f"{desk.ticket}/messages"))["items"][0]["text"]
    assert await given(False) == ("1950.00", "100.00", "asked"), "what he is asked for is the whole of what he pays"
    words = (await desk.ok("GET", f"{desk.ticket}/messages"))["items"][0]
    assert "1,950 ج.م. منهم 100 ج.م للكشف." in words["text"] and "1,950 EGP. That includes 100 EGP for the inspection." in words["text_en"]
    shown = (await _in_shop(env, lambda s: tracking.visitor_view(s, uuid.UUID(desk.ticket[1:]))))["price"]
    assert "منها 100 ج.م للكشف" in render._track_price({"price": shown}, None, "ar")
    assert "The inspection is included in this amount" in render._track_price({"price": {**shown, "inspection": 0}}, None, "en")

    # Declined, and back to the inspection alone: his yes to that same one stands. Another amount asks him.
    price_id = (await desk.ok("GET", desk.ticket))["item"]["price"]["id"]
    await desk.ok("POST", f"{desk.ticket}/price-answer", price_id=price_id, answer="declined", via="phone")
    assert (await _ask(desk, "100", None, purpose="inspection"))["price"]["state"] == "approved"
    assert (await _ask(desk, "150", None, purpose="inspection"))["price"]["state"] == "asked"
    # He hasn't agreed to that one, so there is none to take off a repair.
    await desk.by("boss").no(409, "السعر اتغيّر", "POST", price, amount="1850", inspection={"price_id": desk.price_id, "off": True})
    assert (await _ask(desk, "1850", None))["price"]["inspection"] is None


async def test_an_inspection_already_invoiced_says_to_return_it_before_a_repair_is_priced():
    env = await _electronics()
    desk = await Desk(env).book()
    await _ask(desk, "100", purpose="inspection")
    choice = {"price_id": desk.price_id, "off": True}
    invoice = (await desk.ok("POST", f"{desk.ticket}/invoice", **desk.bill()))["bill"]["invoice"]
    await desk.by("boss").no(409, "الكشف اتعمله فاتورة. رجّعها الأول عشان تحدد سعر الإصلاح", "POST", f"{desk.ticket}/price", amount="1850", inspection=choice)
    await _in_shop(env, lambda s: sales_service.return_sale(s, uuid.UUID(invoice["id"]), env["cashier_id"]))
    assert (await _ask(desk, "1850", None, inspection=choice))["price"]["amount"] == "1850.00"


async def test_an_inspection_on_top_of_the_repair_is_its_own_line_and_one_taken_off_is_none():
    env = await _electronics()
    for off, total, labour in ((False, "750.00", "536.00"), (True, "650.00", "536.00")):
        desk = await Desk(env).book()
        await _ask(desk, "100", purpose="inspection")
        await _ask(desk, "650", inspection={"price_id": desk.price_id, "off": off})
        bill = await desk.ok("POST", f"{desk.ticket}/parts", **desk.part())  # 114
        assert (bill["parts_total"], bill["labour"], bill["inspection"], bill["can_bill"]) == ("114.00", labour, None if off else "100.00", True)
        # Parts never eat into the inspection.
        over = await desk.ok("POST", f"{desk.ticket}/parts", **(more := desk.part(qty="5")))
        assert (over["labour"], over["over_by"], over["can_bill"]) == (None, "34.00", False)
        await desk.ok("POST", f"{desk.ticket}/parts/{more['id']}/remove")
        done = await desk.ok("POST", f"{desk.ticket}/invoice", **desk.bill(stage="delivered"))
        assert done["bill"]["invoice"]["total"] == total
        lines = await _sql(env, "SELECT p.name FROM sales s JOIN sale_items i ON i.sale_id = s.id JOIN products p ON p.id = i.product_id "
                                "WHERE s.from_record = :r AND p.kind = 'service'", r=uuid.UUID(desk.ticket[1:]))
        assert sorted(n for [n] in lines) == sorted(["مصنعية صيانة", *([] if off else ["كشف"])])


async def test_in_a_shop_that_hid_that_stage_its_invoice_hands_the_device_over_as_delivered():
    env = await _shop()
    await _sql(env, "INSERT INTO workspace_stages (tenant_id, record, stage_id, name, hidden, customer_sees) "
                    "VALUES (:t, 'repair_ticket', :s, 'رجع من غير إصلاح', true, true)", t=env["tenant_id"], s=UNREPAIRED)
    desk = await Desk(env).book()
    await _ask(desk, "100", purpose="inspection")
    await desk.no(409, "مخفية", "POST", f"{desk.ticket}/invoice", **desk.bill(stage=UNREPAIRED))
    ticket = await desk.ok("GET", desk.ticket)
    assert ticket["item"]["stage"] == "received" and UNREPAIRED not in [m["id"] for m in ticket["item"]["moves"]]
    assert await _sql(env, "SELECT 1 FROM sales WHERE from_record = :r", r=uuid.UUID(desk.ticket[1:])) == [], "nothing was sold either"
    done = await desk.ok("POST", f"{desk.ticket}/invoice", **desk.bill(stage="delivered"))
    assert done["item"]["stage"] == "delivered" and done["bill"]["invoice"]["total"] == "100.00"


async def test_its_invoice_and_its_paper_say_inspection_and_agree():
    env = await _electronics()
    desk = await Desk(env).book()
    await _ask(desk, "100", purpose="inspection")
    await desk.no(409, "not_billed", "POST", f"{desk.ticket}/stage", stage=UNREPAIRED)
    done = await desk.ok("POST", f"{desk.ticket}/invoice", **desk.bill(stage=UNREPAIRED))
    assert done["item"]["stage"] == UNREPAIRED and done["bill"]["invoice"]["total"] == "100.00"
    [sale] = await _sql(env, "SELECT s.id, s.notes, p.name, p.name_en, p.is_active FROM sales s JOIN sale_items i ON i.sale_id = s.id JOIN products p "
                             "ON p.id = i.product_id WHERE s.tenant_id = :t AND s.from_record = :r", t=env["tenant_id"], r=uuid.UUID(desk.ticket[1:]))
    assert sale[1].startswith("كشف على لابتوب") and tuple(sale[2:]) == ("كشف", "Inspection", False)
    # Nobody added the item it is sold as: the activity log leaves it out of «المهم».
    [made] = await _sql(env, "SELECT details FROM audit_log WHERE tenant_id = :t AND entity_type = 'product' AND action_type = 'create' AND details LIKE :n",
                        t=env["tenant_id"], n="%كشف%")
    assert json.loads(made[0])["by_itself"] is True
    page = await _paper(desk)
    assert "النتيجة تم التسليم دون إصلاح" in page and re.search(r"الكشف 100 ج\.م", page) and "السعر" not in page
    assert re.search(r"Inspection 100 EGP", await _paper(desk, "en"))
    # A repair billed after it is labour, as before.
    other = await Desk(env).book("650")
    await other.ok("POST", f"{other.ticket}/invoice", **other.bill(stage="delivered"))
    names = await _sql(env, "SELECT p.name FROM sales s JOIN sale_items i ON i.sale_id = s.id JOIN products p ON p.id = i.product_id "
                            "WHERE s.from_record = :r", r=uuid.UUID(other.ticket[1:]))
    assert [n for [n] in names] == ["مصنعية صيانة"]
    page = await _paper(other)
    assert re.search(r"السعر 650 ج\.م", page) and "الكشف" not in page


async def test_a_shop_without_invoices_prints_the_price_he_was_asked_for_and_nothing_he_was_not_charged():
    env = await _electronics()
    await _sql(env, "UPDATE tenants SET active_modules = '[\"core\", \"repairs\"]'::jsonb WHERE id = :t", t=env["tenant_id"])

    async def handed(*prices) -> str:
        desk = await Desk(env).book()
        for amount, answer, over in prices:
            await _ask(desk, amount, answer, **over)
        await desk.ok("POST", f"{desk.ticket}/stage", stage=UNREPAIRED)
        return await _paper(desk)
    inspection, repair = {"purpose": "inspection"}, {"note": "تغيير الشاشة"}
    assert re.search(r"الكشف 100 ج\.م", await handed(("1850", "declined", repair), ("100", "approved", inspection)))
    for nothing in ([], [("1850", "approved", repair)], [("100", "declined", inspection)]):
        page = await handed(*nothing)
        assert "النتيجة تم التسليم دون إصلاح" in page and "ج.م" not in page, nothing


async def test_what_he_reads_after_refusing_the_repair_follows_the_inspection():
    env = await _electronics()
    desk = await Desk(env).book()

    async def reads() -> tuple[list, str, str, str]:
        said = (await desk.ok("GET", f"{desk.ticket}/messages"))["items"]
        view = await _in_shop(env, lambda s: tracking.visitor_view(s, uuid.UUID(desk.ticket[1:])))
        return [m["id"] for m in said], said[0]["text"], said[0]["text_en"], f"{view['step_name']} / {view['step_name_en']}"
    await _ask(desk, "1850", "declined", note="تغيير الشاشة")
    assert (await reads())[3] == "تم رفض التكلفة / Cost declined"
    await _ask(desk, "100", None, purpose="inspection")
    assert (await reads())[3] == "بانتظار موافقتك على تكلفة الكشف / Waiting for your answer on the inspection cost"
    await desk.ok("POST", f"{desk.ticket}/price-answer", price_id=desk.price_id, answer="approved", via="counter")
    ids, text, text_en, step = await reads()
    assert step == "وافقت على تكلفة الكشف / You agreed to the inspection cost"
    assert ids[0] == "repair.inspection_agreed" and "repair.update" not in ids, "the refusal is not what he is told"
    assert "، وافقت على تكلفة الكشف: 100 ج.م." in text and "you agreed to the inspection cost: 100 EGP." in text_en
    # Where the device goes from there is said as ever.
    await desk.ok("POST", f"{desk.ticket}/stage", stage=UNREPAIRED, unbilled_reason="دفع لصاحب المحل")
    ids, _, _, step = await reads()
    assert "repair.inspection_agreed" not in ids and step.startswith("تم التسليم دون إصلاح")


async def test_the_message_and_the_tracking_page_ask_about_the_inspection():
    env = await _electronics()
    desk = await Desk(env).book()
    await _ask(desk, "100", None, purpose="inspection", note="فحص الجهاز")
    said = await desk.ok("GET", f"{desk.ticket}/messages")
    words = next(m for m in said["items"] if m["id"] == "repair.inspection")
    assert said["suggested"] == "repair.inspection" and "repair.price" not in [m["id"] for m in said["items"]]
    assert "تكلفة الكشف على جهازك لابتوب" in words["text"] and "100 ج.م" in words["text"] and "نبدأ" not in words["text"]
    assert "The inspection of your device لابتوب" in words["text_en"] and "100 EGP" in words["text_en"]
    price = (await _in_shop(env, lambda s: tracking.visitor_view(s, uuid.UUID(desk.ticket[1:]))))["price"]
    assert price["purpose"] == "inspection"
    for lang, label in (("ar", "تكلفة الكشف"), ("en", "Inspection cost")):
        assert f"{label}: <bdi>" in render._track_price({"price": price}, None, lang)
    assert "تكلفة الإصلاح: <bdi>" in render._track_price({"price": {**price, "purpose": "repair"}}, None, "ar")
