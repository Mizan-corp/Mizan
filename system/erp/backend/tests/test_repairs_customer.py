"""What a repair ticket gives its customer: the printed intake receipt and the messages the team
sends on WhatsApp. The receipt never prints a sensitive field; the tracking page's address appears
only while a visitor can open it. Runs on a real, migrated Postgres (DATABASE_URL)."""
import html
import json
import os
import re

import pytest
from sqlalchemy import text

from app.activities.general.modules.repairs import messages
from app.activities.general.modules.repairs.models import RepairTicket
from tests.test_repairs_module import BYPASS, TICKET, _client, cleanup_db_connections, shops  # noqa: F401  (fixtures)

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")
DESK = ["repairs:view", "repairs:manage"]
PASSWORD = "Secret-9182"
DEVICE = {"device_type": "laptop", "brand": "Dell", "model": "Latitude", "serial": "SN-77",
          "device_condition": "خدش في الغطا", "accessories": ["charger", "bag"], "device_password": PASSWORD}


async def _sql(tenant, statement: str, **values):
    from app.db.base import engine

    async with engine.begin() as conn:
        await conn.execute(text(BYPASS))
        await conn.execute(text(statement), {"t": tenant, **values})


async def _shop_named(tenant, **settings):
    for key, value in settings.items():
        await _sql(tenant, "INSERT INTO store_settings (tenant_id, key, value) VALUES (:t, :k, :v)", k=key, v=value)


async def _book(c, headers, **over) -> dict:
    r = await c.post("/repairs/tickets", json={**TICKET, **over}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["item"]


async def _receipt(c, ticket: dict, headers: dict, **params):
    token = (await c.post("/auth/print-token", json={}, headers=headers)).json()["token"]
    return await c.get(f"/repairs/tickets/{ticket['id']}/receipt", params={"token": token, **params}, headers={"accept": "text/html"})


def _words(page: str) -> str:
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page[page.index("<body"):])))


async def test_the_receipt_says_what_was_taken_in_and_never_the_password(shops):  # noqa: F811
    t, h = await shops(["core", "repairs"], desk=DESK, owner=[*DESK, "settings", "privacy"])
    await _sql(t, "UPDATE tenants SET sector = 'electronics' WHERE id = :t")
    await _shop_named(t, store_name="وريا <b>", store_address="شارع النصر", store_phone="0225551234")
    async with _client() as c:
        ticket = await _book(c, h["desk"], fault="مش بيفتح\nوبيسخن", extra=DEVICE)
        assert (await c.put("/repairs/settings/receipt", headers=h["owner"], json={
            "terms": " الاستلام خلال 30 يوم ", "terms_en": "Collect within 30 days", "paper": "A5"})).json()["terms"] == "الاستلام خلال 30 يوم"
        for who in ("desk", "owner"):  # the owner may read the password on the screen; paper never has it
            r = await _receipt(c, ticket, h[who])
            assert r.status_code == 200 and PASSWORD not in r.text and "باسورد" not in r.text
        page, words = r.text, _words(r.text)
        for said in (ticket["tracking_code"], "منى", "01012345678", "وريا <b>", "0225551234 · شارع النصر", "حالة الجهاز عند الاستلام خدش في الغطا",
                     "شاحن، شنطة", "SN-77", "مش بيفتح وبيسخن", "الاستلام خلال 30 يوم توقيع العميل توقيع المحل", "كود التتبع"):
            assert said in words, said
        assert "وريا <b>" not in page and "نوع الجهاز" not in words and 'dir="rtl"' in page and "size:A5" in page
        assert "تابع جهازك" not in words and 'class="qr"' not in page, "no site, no address"
        english = _words((await _receipt(c, ticket, h["desk"], lang="en")).text)
        for said in ("Device received", "Charger, Bag", "Device type Laptop", "Collect within 30 days"):
            assert said in english, said


async def test_a_sheet_of_a4_is_two_copies_and_a_roll_is_one(shops):  # noqa: F811
    t, h = await shops(["core", "repairs"], desk=DESK, owner=[*DESK, "settings"])
    await _shop_named(t, store_phone="0225551234", contact_phones='[{"name": "الصيانة", "phone": "0100 555 0102"}]')
    async with _client() as c:
        ticket = await _book(c, h["desk"])

        async def read(paper: str) -> str:
            await c.put("/repairs/settings/receipt", headers=h["owner"], json={"terms": "الكشف مجاني", "paper": paper})
            return _words((await _receipt(c, ticket, h["desk"])).text)

        sheet, roll = await read("A4"), await read("80mm")
        first, second = sheet.split("قص هنا")
        for copy, whose, signed in ((first, "نسخة العميل", "الكشف مجاني توقيع المحل"), (second, "نسخة المحل", "الكشف مجاني توقيع العميل")):
            assert whose in copy and signed in copy and ticket["tracking_code"] in copy and "منى · 01012345678" in copy
        assert roll.count(ticket["tracking_code"]) == 1 and "نسخة" not in roll and "توقيع العميل توقيع المحل" in roll
        assert "الصيانة 0100 555 0102" in sheet and "الصيانة 0100 555 0102" in roll
        await _sql(t, "UPDATE repair_tickets SET cancelled_at = now() WHERE tenant_id = :t")
        assert (await read("A4")).count("ملغاة") == 2 and "ملغاة" in await read("58mm")


async def test_a_shop_that_wrote_no_conditions_prints_none(shops):  # noqa: F811
    """No words of ours in their place, on the receipt or on the sample beside its settings."""
    t, h = await shops(["core", "repairs"], desk=DESK, owner=[*DESK, "settings"])
    async with _client() as c:
        ticket = await _book(c, h["desk"])

        async def read(terms: str, paper: str, lang: str) -> list[str]:
            await c.put("/repairs/settings/receipt", headers=h["owner"], json={"terms": terms, "paper": paper})
            values = {"repairs.terms": terms, "repairs.paper": paper if paper in ("A5", "A4") else "roll", "printing.roll_width": "80mm" if paper != "58mm" else paper}
            sample = await c.post("/settings/preview", headers=h["owner"], json={"section": "receipts/repairs", "lang": lang, "values": values})
            return [(await _receipt(c, ticket, h["desk"], lang=lang)).text, sample.json()["html"]]

        for paper in ("A4", "A5", "80mm", "58mm"):
            for lang in ("ar", "en"):
                for wrote, nothing in zip(await read("شرط المحل", paper, lang), await read("", paper, lang), strict=True):
                    assert "شرط المحل" in _words(wrote) and 'class="terms"' not in nothing, (paper, lang)
                    without = _words(wrote).replace("شرط المحل", "")
                    # But for the time, which is the sample's own.
                    assert re.sub(r"\d+:\d\d", "", _words(nothing)).split() == re.sub(r"\d+:\d\d", "", without).split(), (paper, lang)


async def _to(c, ticket: dict, headers: dict, stage: str, **notes) -> None:
    r = await c.post(f"/repairs/tickets/{ticket['id']}/stage", json={"stage": stage, **notes}, headers=headers)
    assert r.status_code == 200, r.text


async def test_once_handed_over_the_receipt_says_so_and_what_was_done(shops):  # noqa: F811
    t, h = await shops(["core", "repairs"], desk=DESK, owner=[*DESK, "repairs:price", "settings"])
    await _sql(t, "UPDATE tenants SET sector = 'electronics' WHERE id = :t")
    async with _client() as c:
        ticket = await _book(c, h["desk"], extra=DEVICE)
        await c.post(f"/repairs/tickets/{ticket['id']}/price", json={"amount": "1850", "note": "تغيير الشاشة"}, headers=h["owner"])
        await _to(c, ticket, h["desk"], "ready")
        assert "استلام جهاز" in _words((await _receipt(c, ticket, h["desk"])).text), "ready isn't handed over"
        await _to(c, ticket, h["desk"], "delivered")
        # The day is the move's: neither the booking's nor a later note's.
        await _sql(t, "UPDATE record_stage_events SET created_at = '2026-03-01T10:00:00Z' WHERE tenant_id = :t AND to_stage = 'delivered'")
        await _to(c, ticket, h["desk"], "delivered", internal_note="راجع الشاحن")

        async def read(paper: str, **params) -> str:
            await c.put("/repairs/settings/receipt", headers=h["owner"], json={"terms": "الكشف مجاني", "paper": paper})
            r = await _receipt(c, ticket, h["desk"], **params)
            assert r.status_code == 200 and PASSWORD not in r.text and 'class="qr"' not in r.text
            return _words(r.text)

        for paper, day in (("A5", "1 مارس 2026"), ("80mm", "01/03/2026"), ("58mm", "01/03/2026")):
            page = await read(paper)
            for said in ("تسليم جهاز", day, ticket["tracking_code"], "منى", "SN-77", "اللي اتعمل تغيير الشاشة", "1,850", "الكشف مجاني", "توقيع العميل بالاستلام توقيع المحل"):
                assert said in page, (paper, said)
            for gone in ("استلام جهاز", "خدش في الغطا", "شنطة", "راجع الشاحن", "مدفوع", "تابع جهازك"):
                assert gone not in page, (paper, gone)
        first, second = (await read("A4")).split("قص هنا")
        assert "نسخة العميل" in first and "توقيع المحل" in first and "تسليم جهاز" in first
        assert "نسخة المحل" in second and "توقيع العميل بالاستلام" in second and "تسليم جهاز" in second
        english = await read("A5", lang="en")
        for said in ("Device handed over", "What was done", "Price", "Customer’s signature on collection"):
            assert said in english, said

        # Taken back a stage, the shop has the device again.
        await _to(c, ticket, h["desk"], "ready", internal_note="نسي الشاحن")
        assert "استلام جهاز" in await read("A5")


async def test_a_device_handed_over_unrepaired_says_that_and_no_price(shops):  # noqa: F811
    t, h = await shops(["core", "repairs"], desk=[*DESK, "repairs:price", "settings"])
    await _sql(t, "UPDATE tenants SET sector = 'electronics' WHERE id = :t")
    async with _client() as c:
        await c.put("/repairs/settings/receipt", headers=h["desk"], json={"terms": "ضمان التصليح 30 يوم", "paper": "A5"})
        ticket = await _book(c, h["desk"])
        assert "ضمان التصليح" in (await _receipt(c, ticket, h["desk"])).text
        await c.post(f"/repairs/tickets/{ticket['id']}/price", json={"amount": "1850", "note": "تغيير الشاشة"}, headers=h["desk"])
        await _to(c, ticket, h["desk"], "returned_unrepaired")
        page = _words((await _receipt(c, ticket, h["desk"])).text)
        assert "تسليم جهاز" in page and "النتيجة تم التسليم دون إصلاح" in page and "1,850" not in page and "تغيير الشاشة" not in page
        assert "ضمان التصليح" not in page, "nothing was repaired"

        # A price the customer declined isn't on the paper either, also when the device was then delivered.
        other = await _book(c, h["desk"])
        price = (await c.post(f"/repairs/tickets/{other['id']}/price", json={"amount": "1850"}, headers=h["desk"])).json()["item"]["price"]
        await c.post(f"/repairs/tickets/{other['id']}/price-answer", headers=h["desk"], json={"price_id": price["id"], "answer": "declined", "via": "counter"})
        await _to(c, other, h["desk"], "delivered")
        # From before moves were recorded: no day, rather than a wrong one.
        await _sql(t, "DELETE FROM record_stage_events WHERE tenant_id = :t")
        r = await _receipt(c, other, h["desk"])
        assert r.status_code == 200 and "تسليم جهاز" in _words(r.text) and "1,850" not in r.text and "ضمان التصليح" not in r.text


async def test_who_may_print_a_receipt(shops):  # noqa: F811
    a, h = await shops(["core", "repairs"], desk=DESK, viewer=["repairs:view"], seller=["sales"])
    _, other = await shops(["core", "repairs"], desk=DESK)
    async with _client() as c:
        ticket = await _book(c, h["desk"])
        path = f"/repairs/tickets/{ticket['id']}/receipt"
        assert (await _receipt(c, ticket, h["viewer"])).status_code == 200
        assert (await _receipt(c, ticket, h["seller"])).status_code == 403
        refused = await _receipt(c, ticket, other["desk"])
        assert refused.status_code == 404 and "التذكرة غير موجودة" in refused.text and "منى" not in refused.text
        session = h["desk"]["Authorization"][7:]
        assert (await c.get(path, params={"token": session})).status_code in (401, 403), "a sign-in is not a print token"
        assert (await c.get(path)).status_code == 401
        # The conditions and the paper are the shop's settings.
        assert (await c.get("/repairs/settings/receipt", headers=h["desk"])).status_code == 403
        assert (await c.put("/repairs/settings/receipt", json={"terms": "x"}, headers=h["desk"])).status_code == 403
        await _sql(a, "UPDATE tenants SET active_modules = '[\"core\", \"sales\"]'::jsonb WHERE id = :t")
        assert (await _receipt(c, ticket, h["desk"])).status_code == 403, "the module is off"


async def test_the_message_follows_the_stage_in_both_languages(shops):  # noqa: F811
    t, h = await shops(["core", "repairs"], desk=DESK, admin=[*DESK, "repairs:price"])
    async with _client() as c:
        ticket = await _book(c, h["desk"])
        path = f"/repairs/tickets/{ticket['id']}"
        # No store name in Settings yet: the workspace's own.
        assert "معاك Repairs." in (await c.get(f"{path}/messages", headers=h["desk"])).json()["items"][0]["text"]
        await _shop_named(t, store_name="وريا")

        async def said() -> dict:
            out = (await c.get(f"{path}/messages", headers=h["desk"])).json()
            return {**out, "items": {i["id"]: i for i in out["items"]}}

        out = await said()
        assert (out["whatsapp"], out["lang"], out["suggested"], list(out["items"])) == ("201012345678", "ar", "repair.received", ["repair.received", "repair.general"])
        code = ticket["tracking_code"]
        assert out["items"]["repair.received"]["text"] == f"أهلاً منى، معاك وريا. استلمنا جهازك لابتوب Dell، وكود التتبع {code}."
        assert out["items"]["repair.received"]["text_en"] == f"Hello منى, this is وريا. We received your device لابتوب Dell. Your tracking code is {code}."

        await c.post(f"{path}/stage", json={"stage": "waiting_parts", "public_note": "القطعة هتوصل الأحد"}, headers=h["desk"])
        out = await said()
        assert out["suggested"] == "repair.update" and "repair.ready" not in out["items"], "never a stage it hasn't reached"
        assert out["items"]["repair.update"]["text"].endswith("دلوقتي: بانتظار قطع غيار. القطعة هتوصل الأحد.")
        await c.post(f"{path}/stage", json={"stage": "ready"}, headers=h["desk"])
        assert "جاهز، تقدر تيجي تستلمه" in (await said())["items"]["repair.ready"]["text"]
        listed = (await c.get("/repairs/tickets", headers=h["desk"])).json()["stages"]
        assert [s["id"] for s in listed if s["notify"] and not s["hidden"]] == ["ready", "returned_unrepaired"]
        await c.post(f"{path}/stage", json={"stage": "delivered"}, headers=h["desk"])
        assert (await said())["suggested"] == "repair.delivered"

        # He said no: that is what he is told, wherever the ticket stands, until his device is ready to be collected.
        no = await _book(c, h["desk"])
        path = f"/repairs/tickets/{no['id']}"
        price = (await c.post(f"{path}/price", json={"amount": "850"}, headers=h["admin"])).json()["item"]["price"]["id"]
        assert (await c.post(f"{path}/price-answer", json={"price_id": price, "answer": "declined", "via": "counter"}, headers=h["desk"])).status_code == 200
        out = await said()
        assert (out["suggested"], list(out["items"])) == ("repair.declined", ["repair.declined", "repair.received", "repair.general"])
        assert "مش موافق على السعر: 850 ج.م. مش هنصلّحه إلا لو وافقت." in out["items"]["repair.declined"]["text"]
        assert "you declined the price: 850 EGP. We won’t repair it unless you agree." in out["items"]["repair.declined"]["text_en"]
        await c.post(f"{path}/stage", json={"stage": "ready"}, headers=h["desk"])
        assert (await said())["suggested"] == "repair.ready"
        await c.post(f"{path}/stage", json={"stage": "returned_unrepaired"}, headers=h["desk"])
        assert (await said())["suggested"] == "repair.update"

        latin = await _book(c, h["desk"], customer_name="Sara Ali", customer_phone="0227351234")
        out = (await c.get(f"/repairs/tickets/{latin['id']}/messages", headers=h["desk"])).json()
        assert (out["whatsapp"], out["lang"]) == (None, "en")


def test_a_message_never_names_a_stage_the_customer_does_not_see():
    def stage(id_, public, kind="active"):
        return {"id": id_, "name": id_, "name_en": id_, "kind": kind, "public": public, "hidden": False}

    stages = [stage("received", 1, "open"), stage("bench", None), stage("testing", 2), stage("margin_check", None),
              stage("ready", 3), stage("delivered", 4, "done"), stage("cancelled", None, "cancelled")]
    at = {s["id"]: messages.suggested(stages, s["id"]) for s in stages}
    assert {k: (kind, shown and shown["id"]) for k, (kind, shown) in at.items()} == {
        "received": ("repair.received", "received"), "bench": ("repair.received", "received"), "testing": ("repair.update", "testing"),
        "margin_check": ("repair.update", "testing"), "ready": ("repair.ready", "ready"), "delivered": ("repair.delivered", "delivered"),
        "cancelled": ("repair.general", None)}


async def test_the_tracking_address_appears_only_while_a_visitor_can_open_the_page(shops, monkeypatch):  # noqa: F811
    from app.core.config import settings

    monkeypatch.setattr(settings, "PUBLIC_SITE_HOST", "{slug}.example.test")
    t, h = await shops(["core", "repairs"], desk=DESK)
    slug = f"rep-{t.hex[:8]}"
    async with _client() as c:
        ticket = await _book(c, h["desk"])

        async def told() -> tuple[bool, bool]:
            out = (await c.get(f"/repairs/tickets/{ticket['id']}/messages", headers=h["desk"])).json()
            return f"https://{slug}.example.test/track" in out["items"][0]["text"], f"{slug}.example.test/track" in (page := (await _receipt(c, ticket, h["desk"])).text) and 'class="qr"' in page and "كود التتبع" in page

        assert await told() == (False, False)
        tree = {"type": "page", "children": [{"type": "section", "children": [{"type": "maintenance_track", "id": "n1"}]}]}
        await _sql(t, "INSERT INTO site_pages (id, tenant_id, slug, titles, draft_tree, published_tree, status) VALUES"
                      " (gen_random_uuid(), :t, 'track', '{\"en\": \"Track\", \"ar\": \"تتبع\"}', CAST(:d AS jsonb), CAST(:d AS jsonb), 'published')", d=json.dumps(tree))
        assert await told() == (False, False), "published, but no address opens it"
        await _sql(t, "INSERT INTO site_activation (tenant_id, host, slug, page_path, enabled) VALUES (:t, :h, :s, 'track', true)", h=f"{slug}.example.test", s=slug)
        assert await told() == (True, True)
        first = (await c.get(f"/repairs/tickets/{ticket['id']}/messages", headers=h["desk"])).json()["items"][0]
        assert first["text_en"].endswith(f"https://{slug}.example.test/en/track"), "in the message's own language"
        await _sql(t, "UPDATE site_activation SET enabled = false WHERE tenant_id = :t")
        assert await told() == (False, False)
        await _sql(t, "UPDATE site_activation SET enabled = true WHERE tenant_id = :t")
        await _sql(t, "UPDATE site_pages SET published_tree = '{\"type\": \"page\", \"children\": []}' WHERE tenant_id = :t")
        assert await told() == (False, False), "the page no longer has the block"


def test_a_message_reads_well_with_little_to_go_on():
    ticket = RepairTicket(customer_name="منى ", customer_phone="", device_label=" راوتر", tracking_code="MNT-1", public_note="إمتى يناسبك؟")
    stage = {"name": "جارٍ الإصلاح", "name_en": None}
    said = {"ar": messages.values(ticket, "", stage, None, None, "ar", {})}
    assert messages.MESSAGES.get("repair.update").text("ar", said) == "أهلاً منى. جهازك راوتر (كود MNT-1) دلوقتي: جارٍ الإصلاح. إمتى يناسبك؟"


async def test_the_receipt_prints_on_the_shop_s_one_roll(shops):  # noqa: F811
    """The width is the till's printer setting: changed there or in the receipt's own settings, both
    receipts follow; a sheet of paper is the intake receipt's own choice and leaves the roll alone."""
    t, h = await shops(["core", "repairs", "pos"], owner=[*DESK, "settings", "pos"])
    own, till = "/repairs/settings/receipt", "/sales/receipt/paper"

    async def widths(c) -> tuple[str, str]:
        return (await c.get(own, headers=h["owner"])).json()["paper"], (await c.get(till, headers=h["owner"])).json()["width"]

    async with _client() as c:
        ticket = await _book(c, h["owner"])
        assert (await c.put(own, headers=h["owner"], json={"terms": "x", "paper": "58mm"})).json()["paper"] == "58mm"
        assert await widths(c) == ("58mm", "58mm"), "saved before the till had any settings"
        assert "أهلاً وسهلاً بكم" in (await c.get(till, headers=h["owner"])).json()["html"], "the till's other settings start as usual"
        page = (await _receipt(c, ticket, h["owner"])).text
        assert "@page{size:58mm 297mm;margin:0}" in page and "body{width:48mm" in page and "getBoundingClientRect" in page

        await c.put(till, headers=h["owner"], json={"width": "80mm"})
        assert await widths(c) == ("80mm", "80mm")
        assert "@page{size:80mm 297mm;margin:0}" in (await _receipt(c, ticket, h["owner"])).text

        assert (await c.put(own, headers=h["owner"], json={"terms": "x", "paper": "A5"})).json()["paper"] == "A5"
        assert await widths(c) == ("A5", "80mm")
        page = (await _receipt(c, ticket, h["owner"])).text
        assert "@page{size:A5;margin:10mm}" in page and "getBoundingClientRect" not in page
        # A width stored by the first release of this receipt no longer counts: the roll's does.
        await _sql(t, "UPDATE store_settings SET value = :v WHERE tenant_id = :t AND key = 'repairs.receipt'", v='{"terms": "x", "terms_en": "", "paper": "58mm"}')
        assert await widths(c) == ("80mm", "80mm")


async def test_papers_and_messages_name_the_shop_in_their_language(shops):  # noqa: F811
    t, h = await shops(["core", "repairs"], desk=DESK)
    await _shop_named(t, store_name="وريا", company_name_en="Wirya Lab")
    async with _client() as c:
        ticket = await _book(c, h["desk"])
        assert "Wirya Lab" in (await _receipt(c, ticket, h["desk"], lang="en")).text
        assert "وريا" in (await _receipt(c, ticket, h["desk"], lang="ar")).text
        first = (await c.get(f"/repairs/tickets/{ticket['id']}/messages", headers=h["desk"])).json()["items"][0]
        assert "معاك وريا." in first["text"] and "this is Wirya Lab." in first["text_en"]
