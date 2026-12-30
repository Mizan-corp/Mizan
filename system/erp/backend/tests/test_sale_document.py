"""The A4 invoice, quotation and return (sales/services/invoices.py) and the parts every sheet is made of
(platform/printing/sheet.py, amount_words.py): what they say in Arabic and in English."""
import os
import re
import uuid
from decimal import Decimal as D

import pytest

import main  # noqa: F401  (loads every model)
from app.activities.general.modules.contacts.models.party import Customer
from app.activities.general.modules.sales.schemas import SaleCreate, SaleItemCreate, SplitPaymentItem
from app.activities.general.modules.sales.services import sales as sales_service
from app.db.base import AsyncSessionLocal
from app.platform.printing import receipt, sheet
from app.platform.printing.amount_words import in_words
from app.platform.tenancy.context import current_tenant_id
from tests.test_print_receipt import _till, words
from tests.test_reporting import _client, _sql, _token

database = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


@pytest.mark.parametrize("amount, arabic, english", [
    ("1", "جنيه واحد", "One Egyptian pound"),
    ("2", "جنيهان", "Two Egyptian pounds"),
    ("0.50", "خمسون قرشًا", "Fifty piastres"),
    ("0", "صفر جنيه", "Zero Egyptian pounds"),
    ("7", "سبعة جنيهات", "Seven Egyptian pounds"),
    ("11", "أحد عشر جنيهًا", "Eleven Egyptian pounds"),
    ("100", "مائة جنيه", "One hundred Egyptian pounds"),
    ("2267.50", "ألفان ومائتان وسبعة وستون جنيهًا وخمسون قرشًا", "Two thousand two hundred sixty-seven Egyptian pounds and fifty piastres"),
    ("3105.03", "ثلاثة آلاف ومائة وخمسة جنيهات وثلاثة قروش", "Three thousand one hundred five Egyptian pounds and three piastres"),
    ("11500", "أحد عشر ألفًا وخمسمائة جنيه", "Eleven thousand five hundred Egyptian pounds"),
    ("200", "مائتا جنيه", "Two hundred Egyptian pounds"),
    ("2000.50", "ألفا جنيه وخمسون قرشًا", "Two thousand Egyptian pounds and fifty piastres"),
    ("200000", "مائتا ألف جنيه", "Two hundred thousand Egyptian pounds"),
    ("102", "مائة وجنيهان", "One hundred two Egyptian pounds"),
    ("2000500", "مليونان وخمسمائة جنيه", "Two million five hundred Egyptian pounds"),
    ("1000000", "مليون جنيه", "One million Egyptian pounds"),
    ("2003001", "مليونان وثلاثة آلاف وجنيه واحد", "Two million three thousand one Egyptian pounds"),
])
def test_an_amount_in_words(amount, arabic, english):
    assert in_words(D(amount)) == f"فقط {arabic} لا غير"
    assert in_words(D(amount), "en") == f"{english} only"


def test_no_words_for_what_they_cannot_say():
    assert in_words(D("5"), "ar", "SAR") == in_words(D("-1")) == in_words(D(10**12)) == ""


def test_a_discount_says_its_percentage_only_when_it_is_a_whole_one():
    assert sheet.percent("545", "10900") == "5%" and sheet.percent("0.33", "3.33") == "10%"
    assert sheet.percent("15", "90") == "" == sheet.percent("0", "90") == sheet.percent("4", "0")


@pytest.mark.parametrize("color", ["#ffd400", "#B3412A", "oklch(0.9 0.1 100)", "#0B6CF0", "not a colour", None, ""])
def test_the_shops_colour_always_reads_on_paper(color):
    from app.framework.manifest import contrast

    printed = sheet.on_paper(color)
    assert re.fullmatch(r"#[0-9a-f]{6}", printed) and contrast(printed, "#ffffff") >= 4.5


async def test_a_phone_keeps_its_order_and_a_logo_is_only_a_picture_from_the_web_or_the_app():
    assert sheet.code("0100 555 0101") == '<bdi class="m" dir="ltr">0100 555 0101</bdi>'
    shop = sheet.Shop(lang="ar", name="محل <النور>", phone="0100 555 0101", contacts=(("الصيانة", "0100 555 0102"),))
    top = sheet.heading(shop, "فاتورة", "INV-1")
    assert '<bdi class="m" dir="ltr">0100 555 0101</bdi>' in top and '<bdi class="m" dir="ltr">0100 555 0102</bdi>' in top
    assert "محل &lt;النور&gt;" in top
    for url in ("file:///etc/passwd", "javascript:alert(1)", "data:image/png;base64,AA", "//evil.example/x.png", "http://x/y.png", None):
        assert await sheet._logo(None, url) == ""


def test_a_round_discount_reads_as_a_percentage():
    """As the database gives them: Decimal by itself writes 20.00 off 2.000 × 100.00 as «1E+1%»."""
    given = [("20.00", "2.000", "100.00"), ("20.00", "1.000", "20.00"), ("5.00", "2.000", "50.00"), ("15.00", "3.000", "30.00")]
    assert [sheet.percent(D(off), D(qty) * D(price)) for off, qty, price in given] == ["10%", "100%", "5%", ""]


async def _read(env, sale, lang="ar") -> str:
    async with _client() as c:
        r = await c.get(f"/sales/{sale}/document", params={"token": env["print"], "lang": lang})
        assert r.status_code == 200, r.text[:300]
        assert (await c.get(f"/print/sale/{sale}", params={"token": env["print"], "lang": lang})).text == r.text, "its old address"
    assert "window.print()" in r.text
    return words(r.text)


@database
async def test_an_invoice_and_its_return_in_both_languages():
    env = await _till()  # 1.25 kg of rice at 40, 3 of oil at 30 with 15 off, 5 off the invoice; 100 in cash, 20 to a wallet
    ar, en = await _read(env, env["sale"]), await _read(env, env["sale"], "en")
    for said in ("محل النور", "01000000000", "فاتورة INV-7", "28 ديسمبر 2026، 12:34 ص", "· منى", "إلى عميل نقدي", "مدفوعة بالكامل",
                 "أرز 1.25 كجم 40.00 50.00", "3 30.00 −15.00 75.00", "فقط مائة وعشرون جنيهًا لا غير", "المجموع 140.00",
                 "خصم على الأصناف −15.00", "خصم على الفاتورة −5.00", "الإجمالي 120.00 ج.م", "مدفوع كاش 100.00",
                 "مدفوع على محفظة الدرج 20.00"):
        assert said in ar, said
    for said in ("Al Nour", "Invoice INV-7", "28 December 2026, 12:34 AM", "To Walk-in customer", "Paid in full", "Rice 1.25",
                 "One hundred twenty Egyptian pounds only", "Subtotal 140.00", "Line discounts −15.00", "Invoice discount −5.00",
                 "Total 120.00 EGP", "Paid in cash 100.00", "Paid to محفظة الدرج 20.00"):
        assert said in en, said
    # Not registered for VAT: nothing on the paper says tax, and no code looks like a tax receipt's.
    assert "ضريب" not in ar and "VAT" not in en and "QR" not in ar + en

    back = await _read(env, env["return"])
    for said in ("مرتجع RET-7", "من فاتورة INV-7", "إجمالي المرتجع 120.00 ج.م", "اترد كاش 100.00", "اترد على محفظة الدرج 20.00", "توقيع العميل"):
        assert said in back, said
    assert "ملاحظات" not in back, "the note every return is given only repeats the invoice's number"


async def _receipt(env, sale, lang="ar") -> str:
    async with _client() as c:
        return words((await c.get(f"/sales/{sale}/receipt", params={"token": env["print"], "lang": lang})).text)


async def _on_account(env, *, cash: str, customer=None) -> tuple:
    """A sale of 200, `cash` of it paid at the counter and the rest on the customer's account."""
    current_tenant_id.set(env["tenant_id"])
    async with AsyncSessionLocal() as s:
        if not customer:
            customer = uuid.uuid4()
            s.add(Customer(id=customer, tenant_id=env["tenant_id"], name="مركز المنار", phone="0100 555 0177", balance=D("0")))
            await s.commit()
        ways = [("cash", D(cash)), ("credit", 200 - D(cash))]
        return (await sales_service.create_sale(s, SaleCreate(
            warehouse_id=env["warehouse2_id"], customer_id=customer, items=[SaleItemCreate(product_id=env["product_id"], qty=D("5"), unit_price=D("40"))],
            payments=[SplitPaymentItem(method=m, amount=v) for m, v in ways if v]), env["users"]["manager"])).id, customer


async def _pays(env, customer, amount: str) -> None:
    """Money taken on the Customers screen, into the drawer: it settles his oldest invoices (contacts/settlements.py)."""
    async with _client() as c:
        r = await c.post(f"/customers/{customer}/payments", json={"amount": amount, "warehouse_id": str(env["warehouse2_id"])}, headers=env["headers"])
        assert r.status_code < 300, r.text


async def _gives_back(env, sale, qty: str) -> None:
    async with AsyncSessionLocal() as s:
        await sales_service.partial_return_sale(s, sale, {"items": [{"product_id": env["product_id"], "qty": D(qty)}]}, env["users"]["manager"])


@database
async def test_a_payment_made_later_is_on_the_invoice_it_settled():
    env = await _till()
    sale, customer = await _on_account(env, cash="50")
    page = await _read(env, sale)
    assert "الدفع باقي 150.00 ج.م" in page and "مدفوع كاش 50.00 الباقي 150.00" in page and "0100 555 0177" in page
    await _pays(env, customer, "30")
    assert "Still owed 120.00 EGP" in (page := await _read(env, sale, "en")) and "Paid in cash 50.00 Paid later 30.00 Still owed 120.00" in page
    await _pays(env, customer, "120")
    page = await _read(env, sale)
    assert "الدفع مدفوعة بالكامل" in page and "مدفوع كاش 50.00 اتدفع بعد كده 150.00" in page and "باقي" not in page
    assert "الدفع مدفوعة بالكامل كاش" not in page  # only 50 of it was cash
    page = await _receipt(env, sale)
    assert "الإجمالي 200.00 ج.م كاش 50.00 اتدفع بعد كده 150.00" in page and "باقي" not in page

    other, _ = await _on_account(env, cash="0", customer=customer)
    await _pays(env, customer, "200")
    assert "Payment Paid in full" in (page := await _read(env, other, "en")) and "Paid later 200.00" in page and "Still owed" not in page
    assert "Total 200.00 EGP Paid later 200.00" in (page := await _receipt(env, other, "en")) and "wed" not in page


@database
async def test_money_he_had_here_already_is_not_a_later_payment():
    env = await _till()
    first, customer = await _on_account(env, cash="200")
    await _pays(env, customer, "90")
    sale, _ = await _on_account(env, cash="50", customer=customer)
    page = await _read(env, sale)
    assert "مدفوع كاش 50.00 مدفوع من رصيده 90.00 الباقي 60.00" in page and "بعد كده" not in page
    assert "كاش 50.00 من رصيده 90.00 باقي على مركز المنار 60.00" in await _receipt(env, sale)
    await _pays(env, customer, "260")
    assert "Paid in cash 50.00 Paid from account credit 90.00 Paid later 60.00" in await _read(env, sale, "en")

    sale, _ = await _on_account(env, cash="0", customer=customer)  # all of it from the 200 left
    assert "الدفع مدفوعة بالكامل من رصيده" in (page := await _read(env, sale)) and "بعد كده" not in page
    await _gives_back(env, sale, "1")
    assert "من رصيده 160.00 مرتجع −40.00" in await _receipt(env, sale)


@database
async def test_what_came_back_and_what_was_given_back_for_it_add_up():
    """100 cash and 100 on account; 80 comes back, half of it in cash: 60 is owed, not 20."""
    env = await _till()
    sale, _ = await _on_account(env, cash="100")
    await _gives_back(env, sale, "2")
    page = await _read(env, sale, "en")
    assert "Still owed 60.00 EGP" in page and "Paid in cash 100.00 Returned −80.00 Refunded in cash 40.00 Still owed 60.00" in page
    assert "Cash 100.00 Returned −80.00 Refunded in cash 40.00 Owed by مركز المنار 60.00" in await _receipt(env, sale, "en")
    await _gives_back(env, sale, "3")
    page = await _read(env, sale)
    assert "الدفع مرتجع" in page and "مدفوعة بالكامل" not in page and "الباقي" not in page


@database
async def test_vat_a_cancelled_invoice_and_a_quotation_say_so():
    env = await _till()
    sale = env["sale"]
    await _sql(env, "INSERT INTO store_settings (id, tenant_id, key, value) VALUES (:id, :t, 'tax_number', '123456789')", id=uuid.uuid4(), t=env["tenant_id"])
    await _sql(env, "UPDATE sale_items SET tax_code = 'standard', tax_rate = 14, tax_amount = 7 WHERE tenant_id = :t AND sale_id = :id", t=env["tenant_id"], id=sale)
    await _sql(env, "UPDATE sales SET tax_amount = 14, status = 'cancelled' WHERE id = :id", id=sale)
    page = await _read(env, sale)
    for said in ("فاتورة ضريبية INV-7", "رقم التسجيل الضريبي 123-456-789", "ملغاة", "الإجمالي قبل الضريبة 106.00", "ضريبة القيمة المضافة 14% 14.00"):
        assert said in page, said
    assert "مدفوعة بالكامل" not in page and page.count("14%") == 1, "one rate is said once, beside the VAT"
    await _sql(env, "UPDATE sale_items SET tax_code = 'exempt', tax_rate = 0, tax_amount = 0 WHERE tenant_id = :t AND sale_id = :id AND product_id = :p",
               t=env["tenant_id"], id=sale, p=env["product_id"])
    page = await _read(env, sale)
    assert "معفى من الضريبة" in page and "ضريبة 14%" in page and "ضريبة القيمة المضافة 14.00" in page, "each line says its own"
    await _sql(env, "UPDATE sales SET status = 'quotation' WHERE id = :id", id=sale)
    page = await _read(env, sale)
    assert "عرض سعر INV-7" in page and "عشان تأكد الطلب كلمنا على 01000000000 وقول رقم العرض. " in page and "مدفوع" not in page
    assert "تتحجز" not in page and "reserved" not in await _read(env, sale, "en"), "nothing the shop didn't promise"
    await _sql(env, "DELETE FROM store_settings WHERE tenant_id = :t AND key = 'store_phone'", t=env["tenant_id"])
    assert "عشان تأكد" not in await _read(env, sale), "no phone to call"
    await _sql(env, "UPDATE sales SET status = 'draft' WHERE id = :id", id=sale)
    assert "INV-7 مسودة 28 ديسمبر" in await _read(env, sale) and "INV-7 DRAFT" in await _read(env, sale, "en")


@database
async def test_a_secret_field_is_never_printed():
    """A pharmacy sale's patient has a national ID on it: kept, and on neither paper, whoever prints."""
    env = await _till()
    await _sql(env, "UPDATE tenants SET sector = 'pharmacy' WHERE id = :t", t=env["tenant_id"])
    await _sql(env, "UPDATE sales SET extra = CAST(:extra AS jsonb) WHERE id = :id", id=env["sale"],
               extra='{"patient_name": "هالة", "patient_national_id": "29801011234512"}')
    async with _client() as c:
        roll = words((await c.get(f"/sales/{env['sale']}/receipt", params={"token": env["print"]})).text)
    sheet = await _read(env, env["sale"])
    for paper in (roll, sheet):
        assert "29801011234512" not in paper and "القومي" not in paper
    assert "هالة" in sheet


@database
async def test_our_words_on_returns_print_only_once_the_shop_saved_them():
    from app.platform.printing.roll import FOOTER_NOTE, set_roll_width

    env = await _till()
    t, legacy = env["tenant_id"], "UPDATE pos_hardware_profiles SET footer_note = :n, updated_at = created_at WHERE tenant_id = :t"
    boss = {"Authorization": f"Bearer {_token(env['users']['manager'], t)}"}

    async def form(c) -> dict:
        return (await c.get("/settings/pages", headers=boss)).json()

    async def save(c, **values) -> None:
        r = await c.put("/settings/values", headers=boss, json={"values": {k.replace("__", "."): v for k, v in values.items()}})
        assert r.status_code == 200, r.text

    async def papers() -> str:
        async with _client() as c:
            receipt = await c.get(f"/sales/{env['sale']}/receipt", params={"token": env["print"]})
        return await _read(env, env["sale"]) + words(receipt.text)

    assert "ترد وتستبدل" not in await papers(), "no settings yet"
    async with _client() as c:
        start = await form(c)
        assert start["values"]["sales.footer_note"] == "", "new settings start without them"
        offered = next(s["suggest"] for panel in start["sections"] for s in panel["settings"] if s["name"] == "sales.footer_note")
        assert offered == FOOTER_NOTE, "ours to tap, and known to be ours"
        # Settings that were only opened, from when they started with our words.
        await c.put("/sales/receipt/paper", headers=boss, json={"width": "80mm"})
        await _sql(env, legacy, n=FOOTER_NOTE, t=t)
        assert (await form(c))["values"]["sales.footer_note"] == "" and "ترد وتستبدل" not in await papers()
        current_tenant_id.set(t)
        async with AsyncSessionLocal() as s:
            await set_roll_width(s, "58mm")
            await s.commit()
        assert (await form(c))["values"]["printing.roll_width"] == "58mm"
        assert "ترد وتستبدل" not in await papers(), "a new width saves nobody's words"
        await _sql(env, legacy, n=FOOTER_NOTE, t=t)
        await save(c, sales__header_note="أهلًا")
        assert "ترد وتستبدل" not in await papers(), "the form saved for its other line only"
        await save(c, sales__footer_note=offered)
        said = await papers()
        assert said.count("ترد وتستبدل") == 2 and "Goods can be returned" in await _read(env, env["sale"], "en")
        await save(c, sales__footer_note="الاستبدال خلال أسبوع")
        assert (await papers()).count("الاستبدال خلال أسبوع") == 2


@database
async def test_the_shop_s_own_words_print_as_typed_on_an_english_paper():
    """Only our own sentence, untouched, has an English of ours. One that differs by a word is the shop's: a
    shop that promises 7 days must never hand out a paper that says 14."""
    from app.platform.printing.roll import FOOTER_NOTE, HEADER_NOTE

    env = await _till()
    boss = {"Authorization": f"Bearer {_token(env['users']['manager'], env['tenant_id'])}"}

    async def english(above: str, below: str) -> list[str]:
        """The A4 document, the receipt, and the settings' preview of it before anything is saved."""
        typed = {"sales.header_note": above, "sales.footer_note": below}
        async with _client() as c:
            preview = await c.post("/settings/preview", headers=boss, json={"section": "receipts/sale", "lang": "en", "values": typed})
            assert preview.status_code == 200, preview.text
            assert (await c.put("/settings/values", headers=boss, json={"values": typed})).status_code == 200
            receipt = await c.get(f"/sales/{env['sale']}/receipt", params={"token": env["print"], "lang": "en"})
        return [words(preview.json()["html"]), words(receipt.text), await _read(env, env["sale"], "en")]

    for said in await english(HEADER_NOTE, FOOTER_NOTE):
        assert "Goods can be returned or exchanged within 14 days" in said and "ترد وتستبدل" not in said
    for own in (FOOTER_NOTE.replace("14", "7"), FOOTER_NOTE.replace("يوماً", "يوم"), FOOTER_NOTE + ".", FOOTER_NOTE.replace("ترد وتستبدل", "تستبدل")):
        assert own != FOOTER_NOTE
        for said in await english(HEADER_NOTE.replace("دائماً", "دايمًا"), own):
            assert own in said and "Goods can be" not in said and "14 days" not in said, own
            assert "Welcome" not in said


@database
async def test_a_long_document_takes_two_pages_and_a_short_one_stays_on_one():
    from weasyprint import HTML

    from app.activities.general.modules.sales.services import invoices

    env = await _till()
    current_tenant_id.set(env["tenant_id"])
    item = SaleItemCreate(product_id=env["product_id"], qty=D("1"), unit_price=D("40"))
    async with AsyncSessionLocal() as s:
        long = (await sales_service.create_sale(s, SaleCreate(warehouse_id=env["warehouse2_id"], items=[item] * 32), env["users"]["manager"])).id
    async with AsyncSessionLocal() as s:
        (short_page, _), (long_page, _) = await invoices.document(s, env["sale"]), await invoices.document(s, long, "en")
    # The foot at the bottom of the page, once it is known to be the only one.
    assert len(HTML(string=short_page).render().pages) == len(HTML(string=sheet.on_one_page(short_page)).render().pages) == 1
    assert len(HTML(string=long_page).render().pages) == 2
    assert "window.print()" not in short_page, "the PDF's page opens no dialog of its own"


def test_the_last_line_the_total_and_the_foot_share_a_page():
    """The same in Chrome, which breaks pages by rules of its own: e2e/browser/test_sheet_pages.py."""
    from weasyprint import HTML

    shop, pages = sheet.Shop(lang="ar", name="محل النور"), {}
    for many in (13, 15, 17, 19, 21, 38, 40, 42, 43, 44, 45, 47):
        page = sheet.page(shop, "فاتورة", "INV-1", sheet.heading(shop, "فاتورة", "INV-1"), sheet.party("إلى", "عميل نقدي"),
                          sheet.lines([sheet.Line(name="أرز", qty=1, price=40)] * many, "ar", end=(
                              sheet.sums(shop, [], "الإجمالي", 40 * many), sheet.foot(words="البضاعة المباعة ترد وتستبدل", number="INV-1"))), many=True)
        drawn = [{(box.element_tag, box.element.get("class")) for box in p._page_box.descendants() if box.element is not None} for p in HTML(string=page).render().pages]
        assert {("td", "nm"), ("section", "sum"), ("footer", "foot")} <= drawn[-1], many
        assert not any(("section", "sum") in p for p in drawn[:-1])
        pages[many] = len(drawn)
    assert (pages[13], pages[21], pages[45]) == (1, 2, 3)


@pytest.mark.parametrize("unit, qty, arabic, english", [
    ("قطعة", 20, "قطعة", "pcs"), ("قطعة", 1, "قطعة", "pc"), ("Piece", 3, "قطعة", "pcs"), ("كيلو", "0.333", "كيلو", "kg"), ("م2", 4, "م2", "m²"),
    ("علبة", 3, "علبة", "boxes"), ("كرتونة", 1, "كرتونة", "carton"),
    ("كرتونة 24", 2, "كرتونة 24", "كرتونة 24"), ("عدد", 2, "", ""), ("", 2, "", "")])
def test_our_own_units_are_in_the_papers_language_and_the_shops_as_typed(unit, qty, arabic, english):
    line = sheet.Line(name="س", qty=qty, price=1, unit=unit)
    assert (sheet.unit(line, "ar"), sheet.unit(line, "en")) == (arabic, english)
    for lang, said in (("ar", arabic), ("en", english)):
        shown = "× <bdi>كرتونة 24</bdi>" if said == "كرتونة 24" else said  # the shop's own number isn't read with the count
        assert "<small>" + shown + "<" in sheet.lines([line], lang) if said else "<small>" not in sheet.lines([line], lang)
        assert f"{qty}</bdi> {shown}".rstrip() in receipt.items([line], lang)


@database
async def test_the_uploaded_logo_is_inside_the_page_so_the_pdf_has_it():
    import base64
    from io import BytesIO

    from PIL import Image

    from app.framework import files
    from app.platform.settings.branding import upsert_setting

    env = await _till()
    current_tenant_id.set(env["tenant_id"])
    big = BytesIO()
    Image.new("RGBA", (3000, 900), "#0F5C5C").save(big, "PNG")
    async with AsyncSessionLocal() as s:
        url = await files.store(s, big.getvalue(), kind="logo", filename="logo.png", content_type="image/png")
        await upsert_setting(s, "logo_url", url)
        await s.commit()
    async with AsyncSessionLocal() as s:
        shop = await sheet.shop_on_paper(s, "ar")
        black = (await sheet.shop_on_paper(s, "ar", black=True)).logo.partition(",")[2]
        assert await sheet._logo(s, "https://x/y.png") == "https://x/y.png", "an address nobody uploaded is never read"
        await files.backend().delete([url], db=s)
        await s.commit()
    kind, _, data = shop.logo.partition(",")
    assert kind == "data:image/png;base64" and Image.open(BytesIO(base64.b64decode(data))).size == (600, 180)
    assert Image.open(BytesIO(base64.b64decode(black))).mode == "L", "a receipt printer has no colours"
    async with AsyncSessionLocal() as s:
        assert (await sheet.shop_on_paper(s, "ar")).logo == url, "a lost file stops no document"


@database
async def test_a_document_needs_the_sales_permission_and_its_branch():
    env = await _till()
    async with _client() as c:
        cashier = _token(env["users"]["cashier"], env["tenant_id"], scope="print")  # works in the other branch
        for path in (f"/sales/{env['sale']}/document", f"/sales/{env['sale']}/document/pdf"):
            assert (await c.get(path, params={"token": cashier})).status_code == 404
            assert (await c.get(path, headers=env["headers"])).status_code == 401  # a session token opens nothing (#154)
            assert (await c.get(path, params={"token": env["print"], "lang": "fr"})).status_code == 422
