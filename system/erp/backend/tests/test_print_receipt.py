"""The till's receipt (/sales/{id}/receipt): the roll's width from the printer settings, a sale and its return,
in Arabic and English. The page a browser really prints is measured in e2e/browser/test_receipt.py."""
import json
import os
import re
import uuid
from datetime import UTC, datetime
from decimal import Decimal as D
from pathlib import Path

import pytest

from app.activities.general.modules.finance.models.payment_wallet import PaymentWallet
from app.activities.general.modules.inventory.models.product import Product
from app.activities.general.modules.sales.schemas import SaleCreate, SaleItemCreate, SplitPaymentItem
from app.activities.general.modules.sales.services import numbers, papers
from app.activities.general.modules.sales.services import sales as sales_service
from app.db.base import AsyncSessionLocal
from app.platform.printing import receipt as roll_parts
from app.platform.printing.sheet import Html, Line, Shop, h
from app.platform.tenancy.context import current_tenant_id
from tests.test_reporting import _client, _scenario, _sql, _token

CASES = json.loads((Path(__file__).parent / "receipt_cases.json").read_text(encoding="utf-8"))
pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


def words(page: str) -> str:
    """What the receipt says, in order, with one space between pieces."""
    body = re.sub(r"<style.*?</style>|<script.*?</script>", "", page[page.index("<body"):], flags=re.S)
    return " ".join(re.sub(r"<[^>]+>", " ", body).split())


async def _till() -> dict:
    """The reports' scenario with a sale at the second branch by the manager: 1.25 kg of rice at 40 and
    3 bottles of oil at 30 with 15 off, 5 off the invoice (120), and its full return."""
    env = await _scenario()
    t, wh, manager = env["tenant_id"], env["warehouse2_id"], env["users"]["manager"]
    rice, oil, wallet = env["product_id"], uuid.uuid4(), uuid.uuid4()
    await _sql(env, "UPDATE products SET name = 'أرز', name_en = 'Rice', unit = 'كجم', retail_price = 40 WHERE id = :id", id=rice)
    await _sql(env, "UPDATE users SET full_name = 'منى' WHERE id = :id", id=manager)
    for key, value in (("store_name", "محل النور"), ("company_name_en", "Al Nour"), ("store_phone", "01000000000")):
        await _sql(env, "INSERT INTO store_settings (id, tenant_id, key, value) VALUES (:id, :t, :k, :v) "
                        "ON CONFLICT (tenant_id, key) DO UPDATE SET value = EXCLUDED.value", id=uuid.uuid4(), t=t, k=key, v=value)
    current_tenant_id.set(t)
    async with AsyncSessionLocal() as s:
        s.add(Product(id=oil, tenant_id=t, name="زيت <b>{{ grand_total }}</b>", retail_price=D("30"), wholesale_price=D("30"),
                      cost_price=D("20"), stock_status="untracked"))
        s.add(PaymentWallet(id=wallet, tenant_id=t, name="محفظة الدرج", type="vodafone_cash"))
        await s.commit()
    async with AsyncSessionLocal() as s:
        sale = (await sales_service.create_sale(s, SaleCreate(warehouse_id=wh, discount_amount=D("5"), items=[
            SaleItemCreate(product_id=rice, qty=D("1.25"), unit_price=D("40")),
            SaleItemCreate(product_id=oil, qty=D("3"), unit_price=D("30"), discount=D("15"))],
            payments=[SplitPaymentItem(method="cash", amount=D("100")), SplitPaymentItem(method="wallet", amount=D("20"), wallet_id=wallet)],
        ), manager)).id
    async with AsyncSessionLocal() as s:
        await sales_service.partial_return_sale(s, sale, {"items": [{"product_id": rice, "qty": "1.25"}, {"product_id": oil, "qty": 3}]}, manager)
    ret = (await _sql(env, "SELECT id FROM sales WHERE return_of = :id", id=sale))[0][0]
    await _sql(env, "UPDATE sales SET created_at = :at, invoice_number = 'INV-7' WHERE id = :id", at=datetime(2026, 12, 27, 22, 34, tzinfo=UTC), id=sale)
    await _sql(env, "UPDATE sales SET created_at = :at, invoice_number = 'RET-7' WHERE id = :id", at=datetime(2026, 12, 28, 8, 5, tzinfo=UTC), id=ret)
    return {**env, "sale": sale, "return": ret, "print": _token(manager, t, scope="print"),
            "headers": {"Authorization": f"Bearer {_token(manager, t)}"}}


async def test_the_page_is_as_wide_as_the_roll_in_the_printer_settings():
    env = await _till()
    async with _client() as c:
        async def page(doc: str) -> str:
            r = await c.get(f"/sales/{env[doc]}/receipt", params={"token": env["print"]})
            assert r.status_code == 200, r.text[:300]
            return r.text

        for width, mm, printed in ((None, 80, 72), ("58mm", 58, 48), ("80mm", 80, 72)):  # None: nothing saved yet
            if width:
                assert (await c.put("/sales/receipt/paper", headers=env["headers"], json={"width": width})).status_code == 200
            for doc in ("sale", "return"):
                html = await page(doc)
                assert re.findall(r"size:(\d+)mm", html) == [str(mm), str(mm)], (width, doc)  # before and after it measures itself
                assert f"body{{width:{printed}mm" in html  # what the print head reaches
                assert "size:A4" not in html and "window.print()" in html
        assert (await c.put("/sales/receipt/paper", headers=env["headers"], json={"width": "A4"})).status_code == 422


async def test_a_sale_and_its_return_in_arabic_and_english():
    env = await _till()
    async with _client() as c:
        async def read(doc: str, lang: str) -> str:
            r = await c.get(f"/sales/{env[doc]}/receipt", params={"token": env["print"], "lang": lang})
            assert r.status_code == 200 and f'lang="{lang}" dir="{"rtl" if lang == "ar" else "ltr"}"' in r.text
            assert "زيت &lt;b&gt;{{ grand_total }}&lt;/b&gt;" in r.text, "a product's name is text"
            return words(r.text)

        ar, en = await read("sale", "ar"), await read("sale", "en")
        ret_ar, ret_en = await read("return", "ar"), await read("return", "en")
    for said in ("محل النور 01000000000", "فاتورة INV-7 28/12/2026، 12:34 ص · منى", "أرز 1.25 كجم × 40.00 50.00", "3 × 30.00 · خصم 15.00 75.00",
                 "قبل الخصم 140.00 الخصم −20.00 الإجمالي 120.00 ج.م كاش 100.00", "محفظة الدرج 20.00"):
        assert said in ar, said
    for said in ("Al Nour 01000000000", "Receipt INV-7 28/12/2026, 12:34 AM · منى", "Rice 1.25 kg × 40.00 50.00", "3 × 30.00 · less 15.00 75.00",
                 "Before discount 140.00 Discount −20.00 Total 120.00 EGP Cash 100.00", "محفظة الدرج 20.00"):
        assert said in en, said
    for said in ("مرتجع RET-7 28/12/2026، 10:05 ص", "من فاتورة INV-7", "أرز 1.25 كجم × 40.00 50.00", "إجمالي المرتجع 120.00 ج.م", "اترد كاش 100.00",
                 "اترد على محفظة الدرج 20.00"):
        assert said in ret_ar, said
    for said in ("Return RET-7", "From invoice INV-7", "Refund total 120.00 EGP", "Refunded in cash 100.00", "Refunded to محفظة الدرج 20.00"):
        assert said in ret_en, said
    assert "ترد وتستبدل" not in ar + ret_ar and "Goods can be returned" not in en, "words the shop never saved"
    # Mizan's receipt isn't registered with the tax authority: no code that looks as if it were.
    assert "QR" not in ar + en and "ضريب" not in ar and "VAT" not in en


async def test_piastres_let_go_have_a_line_of_their_own():
    env = await _till()
    wh, manager = env["warehouse2_id"], env["users"]["manager"]
    async with AsyncSessionLocal() as s:
        sale = await sales_service.create_sale(s, SaleCreate(
            warehouse_id=wh, discount_amount=D("5"), paid_amount=D("44.25"),
            items=[SaleItemCreate(product_id=env["product_id"], qty=D("1.25"), unit_price=D("40"))]), manager)
    async with _client() as c:
        async def read(path: str, **params) -> str:
            r = await c.get(f"/print/{path}/{sale.id}", params={"token": env["print"], **params})
            assert r.status_code == 200, r.text
            return words(r.text)

        ar, en, page = await read("receipt", lang="ar"), await read("receipt", lang="en"), await read("sale")
    assert "قبل الخصم 50.00 الخصم −5.00 خصم تقريب −0.75 الإجمالي 44.25 ج.م" in ar and "كاش 44.25" in ar
    assert "Before discount 50.00 Discount −5.00 Rounded off −0.75 Total 44.25 EGP" in en
    assert "خصم على الفاتورة −5.00 خصم تقريب −0.75" in page and "44.25" in page


async def test_vat_credit_and_a_cancelled_sale_say_so():
    env = await _till()
    await _sql(env, "UPDATE sale_items SET tax_code = 'standard', tax_rate = 14, tax_amount = 7 WHERE tenant_id = :t AND sale_id = :id",
               t=env["tenant_id"], id=env["sale"])
    await _sql(env, "UPDATE sales SET tax_amount = 14, paid_amount = 100, returns_total = 0 WHERE id = :id", id=env["sale"])
    await _sql(env, "UPDATE sale_payments SET method = 'credit', wallet_id = NULL WHERE tenant_id = :t AND sale_id = :id AND method = 'wallet'",
               t=env["tenant_id"], id=env["sale"])
    await _sql(env, "INSERT INTO store_settings (id, tenant_id, key, value) VALUES (:id, :t, 'tax_number', '123456789')", id=uuid.uuid4(), t=env["tenant_id"])
    async with _client() as c:
        async def read() -> str:
            return words((await c.get(f"/sales/{env['sale']}/receipt", params={"token": env["print"], "lang": "en"})).text)

        page = await read()
        for said in ("Tax invoice INV-7", "Tax registration no. 123-456-789", "Before VAT 106.00 VAT 14% 14.00 Total 120.00 EGP Cash 100.00 Still owed 20.00"):
            assert said in page, said
        await _sql(env, "UPDATE sales SET status = 'cancelled' WHERE id = :id", id=env["sale"])
        page = await read()
        assert "CANCELLED" in page and "Cash" not in page and "owed" not in page
        assert (await c.get(f"/print/receipt/{env['sale']}", params={"token": env["print"], "lang": "en"})).status_code == 200, "its old address"


async def test_a_receipt_needs_the_sales_permission_and_its_branch():
    env, other = await _till(), await _scenario()
    path = f"/sales/{env['sale']}/receipt"
    async with _client() as c:
        cashier = _token(env["users"]["cashier"], env["tenant_id"], scope="print")  # works in the other branch
        stranger = _token(other["users"]["manager"], other["tenant_id"], scope="print")
        assert (await c.get(path, params={"token": cashier})).status_code == 404
        assert (await c.get(path, params={"token": stranger})).status_code == 404
        assert (await c.get(path, headers=env["headers"])).status_code == 401  # a session token opens nothing (#154)
        assert (await c.get(path, params={"token": env["print"], "lang": "fr"})).status_code == 422


async def test_the_settings_preview_is_the_receipt_before_it_is_saved():
    env = await _till()
    async with _client() as c:
        r = await c.post("/settings/preview", headers=env["headers"], json={
            "section": "receipts/sale", "lang": "en", "values": {"printing.roll_width": "58mm", "sales.header_note": "Open till 11 <PM>"}})
        assert r.status_code == 200, r.text
        saved = (await c.get("/sales/receipt/paper", headers=env["headers"])).json()
    html, said = r.json()["html"], words(r.json()["html"])
    assert (r.json()["width"], r.json()["height"]) == (58, None)
    assert "size:58mm" in html and "<script" not in html, "the settings screen sizes and prints it"
    assert "SAMPLE, not a receipt" in said and "Al Nour 01000000000" in said and "Open till 11 &lt;PM&gt;" in html
    assert saved["width"] == "80mm" and "Open till 11" not in saved["html"], "a preview saves nothing"


async def test_a_quotation_says_how_to_confirm_it_and_the_bars_fit_the_roll():
    from app.platform.printing import receipt, sheet

    env = await _till()
    await _sql(env, "UPDATE sales SET status = 'quotation' WHERE id = :id", id=env["sale"])
    async with _client() as c:
        page = words((await c.get(f"/sales/{env['sale']}/receipt", params={"token": env["print"]})).text)
    assert "عرض سعر INV-7" in page and "كلمنا على 01000000000 وقول رقم العرض" in page and "كاش" not in page
    # 145 modules: three dots of the head each on 80 mm, two on 58; a number too long for the roll prints without bars.
    assert "width:54.375mm" in receipt.foot("", "INV-000214", "80mm") and "width:36.25mm" in receipt.foot("", "INV-000214", "58mm")
    assert "<svg" not in receipt.foot("", "INV-2026-BRANCH-000214", "58mm")
    one = receipt.items([sheet.Line(name="ماوس <b>", qty=1, price=245)], "ar")
    assert words("<body" + one) == "ماوس &lt;b&gt; 245.00", "one piece at its own price is one line"


# ── The temporary receipt of a sale made without a connection ─────────

def _temporary(case: dict) -> str:
    """The sale of `case` written with the receipt's own parts."""
    sold, w, sheet_shop = case["sold"], papers.WORDS[case["lang"]], Shop(lang=case["lang"], name="")
    lines = [Line(name=i["name"], qty=i["qty"], unit=i["unit"], price=i["price"], less=i["less"]) for i in sold["lines"]]
    owed, customer = D(sold["owed"]), sold["customer"]
    at = roll_parts.moment(datetime.fromisoformat(sold["at"]), case["lang"])
    seller = f"<bdi>{h(sold['seller'])}</bdi>" if sold["seller"] else ""
    above = [(name, value) for name, value in ((w["less"], -D(sold["less"])), (w["rounding"], -D(sold["rounding"])), (w["vat"], D(sold["vat"]))) if value]
    if above:
        above.insert(0, (w["gross" if D(sold["less"]) else "subtotal"], sum(D(i["qty"]) * D(i["price"]) for i in sold["lines"])))
    after = [(w["how"][method], value) for method, value in sold["ways"]]
    after += [(w["owed_by"].format(customer=customer), owed, True)] if owed else []
    return (roll_parts.about(w["temporary"], case["number"], (Html(" · ".join(x for x in (at, seller) if x)), sold["branch"],
                                                               f"{w['customer']}: {customer}" if customer and not owed else ""), w["temporary_void"])
            + roll_parts.items(lines, case["lang"]) + roll_parts.sums(sheet_shop, above, w["total"], sold["total"], after))


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_the_till_and_the_server_write_the_same_receipt(case):
    """The till writes its own (pos/temporaryReceipt.ts) and is held to the same cases by temporaryReceipt.test.ts. When a
    part of printing/receipt.py changes, `html` changes here, and then there."""
    assert _temporary(case) == case["html"]


async def test_the_till_keeps_the_shops_receipt_with_no_sale_and_no_tax_number_on_it():
    env = await _till()
    await _sql(env, "INSERT INTO store_settings (id, tenant_id, key, value) VALUES (gen_random_uuid(), :t, 'tax_number', '123-456-789') "
                    "ON CONFLICT (tenant_id, key) DO UPDATE SET value = EXCLUDED.value", t=env["tenant_id"])
    async with _client() as c:
        for lang, name, title in (("ar", "محل النور", "إيصال مؤقت"), ("en", "Al Nour", "Temporary receipt")):
            r = await c.get("/sales/receipt/blank", params={"lang": lang}, headers=env["headers"])
            assert r.status_code == 200, r.text
            blank = r.json()
            assert blank["page"].count("<!--sold-->") == 1 and "<script" not in blank["page"]
            assert name in words(blank["page"]) and "123-456-789" not in blank["page"]
            assert (blank["lang"], blank["width_mm"], blank["words"]["temporary"]) == (lang, 80, title)


async def test_either_number_finds_the_sale():
    env, local = await _till(), uuid.UUID("4f2a91c7-1111-4222-8333-444455556666")
    await _sql(env, "UPDATE sales SET local_id = :l WHERE id = :id", l=local, id=env["sale"])
    assert numbers.temporary_number(local) == "T-4F2A-91C7"
    async with _client() as c:
        for typed, found in (("T-4F2A-91C7", 1), ("t4f2a91c7", 1), (" 4f2a-91c7 ", 1), ("T-4F2A-91C8", 0), ("T-4F2A", 0)):
            r = await c.get("/sales/page", params={"search": typed}, headers=env["headers"])
            assert (r.status_code, [x["id"] for x in r.json()["items"]]) == (200, [str(env["sale"])] * found), typed


async def test_a_unit_with_a_number_in_it_is_not_read_with_the_count():
    from app.platform.printing import receipt, sheet
    own, kilo = (sheet.Line(name="مياه", qty=30, price=96, unit=u) for u in ("كرتونة 24", "كجم"))
    assert "30</bdi> × <bdi>كرتونة 24</bdi> بسعر " in receipt.items([own], "ar")
    assert "30</bdi> × <bdi>كرتونة 24</bdi> at " in receipt.items([own], "en")
    assert "30</bdi> كجم × " in receipt.items([kilo], "ar") and "30</bdi> kg × " in receipt.items([kilo], "en")
