"""Money typed at the till. The bugs (28 Dec 2026): 33,5 was read as 335 in what the customer pays, a line's price
that couldn't be read became the product's own, the opening cash answered "[DecimalError] Invalid argument", and a
space after the cash counted kept «إغلاق الوردية» off without a word."""
import uuid
from decimal import Decimal

import pytest
from conftest import workspace_url
from playwright.sync_api import Page, expect
from test_till_credit import PRICE, Till
from test_till_offline import _open_till, shop  # noqa: F401  (a fixture)

UNREAD = "اكتبه بالأرقام، 33.50 مثلًا."


@pytest.fixture
def till(page: Page, shop) -> Till:  # noqa: F811
    if not _bank(shop["api"]):
        shop["api"].post("/safes", json={"name": "بنك مصر", "safe_type": "bank"}).raise_for_status()
    return Till(page, shop)


def _bank(api) -> dict | None:
    """The shop's one bank account, where the till's transfers go."""
    return next((s for s in api.get("/safes").json() if s["safe_type"] == "bank"), None)


def _refused(page: Page, box, typed: str) -> None:
    """The box keeps what was typed, and says under it that it can't be read."""
    expect(box).to_have_value(typed)
    expect(box).to_have_attribute("aria-invalid", "true")
    expect(page.locator(f"#{box.get_attribute('aria-describedby')}")).to_have_text(UNREAD)


@pytest.mark.parametrize("typed", ["60,5", "٦٠٫٥", " 60.5 "])
def test_what_the_customer_pays_is_what_was_typed(till: Till, typed):
    till.scan_and_pay()
    till.received.fill(typed)
    expect(till.received).to_have_value(typed)
    expect(till.pay).to_contain_text("15.50")  # the change
    with till.page.expect_request(lambda r: r.method == "POST" and r.url.endswith("/api/sales")) as sent:
        sale = till.done()
    assert Decimal(sent.value.post_data_json["paid_amount"]) == Decimal("60.5")  # handed over, the change included
    assert Decimal(sale["paid_amount"]) == PRICE


def test_an_amount_that_cannot_be_read_stops_the_sale_and_stays(till: Till):
    before = till.summary()
    till.scan_and_pay()
    for typed in ("60x", "-60", "60.505"):
        till.received.fill(typed)
        _refused(till.page, till.received, typed)
        expect(till.confirm).to_be_disabled()
        till.page.keyboard.press("F2")
    expect(till.pay).to_be_visible()
    assert till.summary() == before

    # In parts, each box by itself: 24.50 in cash and 20.50 by the bank.
    till.received.fill("24,5")
    till.pay.get_by_role("button", name="+ إضافة دفعة").click()
    till.pay.get_by_role("combobox").first.select_option("bank")
    part = till.pay.get_by_role("textbox", name="المبلغ")
    part.fill("20,5x")
    _refused(till.page, part, "20,5x")
    expect(till.confirm).to_be_disabled()
    part.fill("20,5")
    had = Decimal(str(_bank(till.api)["balance"]))
    sale = till.done()
    assert Decimal(sale["paid_amount"]) == 45 and till.summary() == before + Decimal("24.5")
    assert Decimal(str(_bank(till.api)["balance"])) == had + Decimal("20.5")


def test_what_the_till_filled_is_never_change(till: Till):
    """The bug (31 Dec 2026): the cash box opens with the whole amount, and 45 more by the bank read «الباقي للعميل: 45.00»."""
    before = till.summary()
    till.scan_and_pay()
    expect(till.received).to_have_value("45.00")
    till.pay.get_by_role("button", name="+ إضافة دفعة").click()
    till.pay.get_by_role("combobox").first.select_option("bank")
    part = till.pay.get_by_role("textbox", name="المبلغ")
    part.fill("20.5")
    expect(till.received).to_have_value("24.50")
    part.fill("45")
    expect(till.received).to_have_value("")
    expect(till.pay.get_by_text("الباقي للعميل")).to_have_count(0)
    with till.page.expect_request(lambda r: r.method == "POST" and r.url.endswith("/api/sales")) as sent:
        sale = till.done()
    assert Decimal(sent.value.post_data_json["paid_amount"]) == PRICE  # what was handed over, no change in it
    assert Decimal(sale["paid_amount"]) == PRICE and till.summary() == before


def test_a_down_payment_with_a_comma(till: Till):
    till.scan_and_pay()
    till.credit.click()
    till.pick_customer()
    till.down.fill("20,5x")
    _refused(till.page, till.down, "20,5x")
    expect(till.confirm).to_be_disabled()
    till.down.fill("20,5")
    till.done()
    assert till.owes() == Decimal("24.5")


def test_a_line_sells_at_the_price_typed_or_waits_for_one_that_can_be_read(page: Page, shop):  # noqa: F811
    shop["api"].post("/modules/pos/settings", json={"settings": {"allow_price_override": True}}).raise_for_status()
    till = Till(page, shop)
    till.scan_and_pay()
    page.keyboard.press("Escape")
    price, change = page.get_by_role("textbox", name="سعر صنف الكاشير"), page.get_by_role("button", name="تعديل سعر صنف الكاشير")
    change.click()
    price.fill("12,5")
    price.press("Enter")
    expect(change).to_have_text("12.50 ج.م")

    change.click()
    price.fill("abc")
    page.keyboard.press("F2")
    _refused(page, price, "abc")
    expect(price).to_be_focused()
    expect(till.pay).to_be_hidden()
    price.press("Escape")
    expect(change).to_have_text("12.50 ج.م")  # as it was, not the product's 45

    change.click()
    price.fill("١٠")
    page.keyboard.press("F2")  # kept first, so the payment is for it
    expect(till.received).to_have_value("10.00")
    assert Decimal(till.done()["net_total"]) == 10


@pytest.mark.parametrize("half", ["0,500", "٠٬٥٠٠"])
def test_half_a_kilo_is_half_not_500(page: Page, shop, half):  # noqa: F811
    """«0,500» read as 500, as «1,500» is 1500: half a kilo was sold as 500 kilos."""
    api, name = shop["api"], "جبنة بيضا"
    barcode = f"62{uuid.uuid4().int % 10**11:011d}"
    cheese = api.post("/products", json={"name": name, "unit": "كيلو", "retail_price": "120.00", "barcode": barcode})
    cheese.raise_for_status()
    api.post("/stock/movements", json={"product_id": cheese.json()["id"], "warehouse_id": api.get("/stock/warehouses").json()[0]["id"],
                                       "qty": 900, "movement_type": "opening_stock", "unit_cost": 80}).raise_for_status()
    till = Till(page, shop)
    box, quantity = page.get_by_label("بحث أو باركود"), page.get_by_label(f"كمية {name}")
    box.fill(f"{half}*{barcode}")  # before the code
    box.press("Enter")
    expect(quantity).to_have_value("0.5")
    quantity.fill("2")
    quantity.press("Enter")
    quantity.fill(half)  # and in the line
    quantity.press("Enter")
    expect(quantity).to_have_value("0.5")
    page.keyboard.press("F2")
    expect(till.pay).to_be_visible()
    with page.expect_request(lambda r: r.method == "POST" and r.url.endswith("/api/sales")) as sent:
        till.confirm.click()
    assert Decimal(sent.value.post_data_json["items"][0]["qty"]) == Decimal("0.5")
    page.get_by_role("button", name="فاتورة جديدة").click()
    assert Decimal(api.get("/sales", params={"product_search": name}).json()[0]["net_total"]) == 60


def test_a_discount_above_the_price_is_refused_and_stays(till: Till):
    """9999 pounds off made the item free without a word (the tester, on production)."""
    page = till.page
    till.scan_and_pay()
    page.keyboard.press("Escape")
    for what, why in (("صنف الكاشير", "الخصم أكبر من تمن الصنف: 45.00 ج.م"), ("الفاتورة كلها", "الخصم أكبر من الفاتورة كلها: 45.00 ج.م")):
        word, box = page.get_by_role("button", name=f"خصم على {what}"), page.get_by_role("textbox", name=f"خصم على {what}")
        word.click()
        box.fill("9999")
        box.press("Enter")
        expect(page.get_by_text(why)).to_be_visible()
        page.keyboard.press("F2")
        page.get_by_label("بحث أو باركود").click()  # leaving it doesn't drop it either
        expect(box).to_have_value("9999")
        expect(page.get_by_text(why)).to_be_visible()
        expect(till.pay).to_be_hidden()
        box.press("Escape")
        expect(word).to_have_text("خصم")  # nothing was taken off

    # One that fitted two pieces is above the price of one.
    quantity = page.get_by_label("كمية صنف الكاشير")
    quantity.fill("2")
    quantity.press("Enter")
    word, box = page.get_by_role("button", name="خصم على صنف الكاشير"), page.get_by_role("textbox", name="خصم على صنف الكاشير")
    word.click()
    box.fill("50,5")
    box.press("Enter")
    quantity.fill("1")
    quantity.press("Enter")
    page.keyboard.press("F2")
    expect(page.get_by_text("خصم «صنف الكاشير» بقى أكبر من تمنه. عدّله الأول.")).to_be_visible()
    expect(till.pay).to_be_hidden()
    word.click()
    box.fill("45")  # all of it is a gift, and said
    page.keyboard.press("F2")
    expect(till.pay).to_be_visible()
    assert Decimal(till.done()["net_total"]) == 0


def test_the_drawer_says_what_is_missing_and_reads_what_is_typed(page: Page, shop):  # noqa: F811
    api = shop["api"]
    branch = api.get("/stock/warehouses").json()[0]["id"]
    current = lambda: api.get("/shifts/current", params={"warehouse_id": branch}).json()  # noqa: E731
    first = current()["id"]
    _open_till(page, shop)
    page.goto(workspace_url(shop["slug"], "/shifts"))

    amount, add = page.locator("#tx-amount"), page.get_by_role("button", name="إضافة", exact=True)
    page.locator("#tx-type").select_option("deposit")
    add.click()
    expect(page.get_by_text("اكتب مبلغ أكبر من صفر")).to_be_visible()
    expect(amount).to_be_focused()
    amount.fill("33,5x")
    _refused(page, amount, "33,5x")
    page.locator("#tx-method").select_option("wallet")
    amount.fill("33,5")
    add.click()
    expect(page.get_by_text("اختار المحفظة")).to_be_visible()
    page.locator("#tx-method").select_option("cash")
    add.click()
    expect(amount).to_have_value("")
    expect(page.get_by_text("اكتب مبلغ أكبر من صفر")).to_have_count(0)
    assert Decimal(api.get(f"/shifts/{first}/summary").json()["expected_balance"]) == Decimal("33.5")

    page.get_by_role("button", name="إغلاق الوردية").click()
    dialog = page.get_by_role("dialog", name="إغلاق الوردية")
    close = dialog.get_by_role("button", name="إغلاق الوردية")
    close.click()
    expect(dialog.get_by_text("عِدّ اللي في الدرج واكتبه. لو فاضي اكتب 0.")).to_be_visible()
    dialog.locator("#close-counted").fill("33,5 ")
    dialog.locator("#close-keep").fill("٤٠")
    expect(dialog.get_by_text("المبلغ المتروك أكبر من الرصيد المعدود")).to_be_visible()
    dialog.locator("#close-keep").fill("20,5")
    close.click()
    expect(dialog).to_be_hidden()
    closed = next(s for s in api.get("/shifts", params={"warehouse_id": branch}).json() if s["id"] == first)
    assert (Decimal(closed["closing_balance"]), Decimal(closed["next_day_drawer"])) == (Decimal("33.5"), Decimal("20.5"))

    # Opening one here, then at the till.
    opening = page.locator("#open-amount")
    expect(opening).to_have_value("20.50")  # what that shift left
    opening.fill("abc")
    page.get_by_role("button", name="فتح الوردية").click()
    _refused(page, opening, "abc")
    opening.fill("150,5 ")
    page.get_by_role("button", name="فتح الوردية").click()
    expect(page.locator("#tx-amount")).to_be_visible()
    assert Decimal(current()["initial_amount"]) == Decimal("150.5")
    api.post(f"/shifts/{current()['id']}/close", json={"closing_balance": "150.5"}).raise_for_status()

    page.goto(workspace_url(shop["slug"], "/pos"))
    page.get_by_role("button", name="فتح وردية").first.click()
    opening, start = page.locator("#pos-opening"), page.get_by_role("button", name="تأكيد فتح الوردية والبدء")
    expect(opening).to_have_value("150.50")
    opening.fill("abc")
    start.click()
    _refused(page, opening, "abc")
    expect(page.get_by_text("DecimalError")).to_have_count(0)
    opening.fill("٢٠٠٫٥")
    start.click()
    expect(start).to_be_hidden()
    assert Decimal(current()["initial_amount"]) == Decimal("200.5")
