"""Paying at the till: what the customer owes and what the drawer expects afterwards.

The bugs (28 Dec 2026): a sale switched to credit kept the total in the hidden cash box, so the customer owed
nothing and the drawer expected cash that never came; and 50 typed for a sale of 100 was recorded as 100."""
from decimal import Decimal

import pytest
from playwright.sync_api import Page, expect
from test_till_offline import _open_till, shop  # noqa: F401  (a fixture)

PRICE = Decimal("45")


class Till:
    def __init__(self, page: Page, shop: dict):
        self.page, self.shop, self.api = page, shop, shop["api"]
        self.customer = self.api.post("/customers", json={"name": "عميل آجل"}).json()["id"]
        branch = self.api.get("/stock/warehouses").json()[0]["id"]
        self.shift = self.api.get("/shifts/current", params={"warehouse_id": branch}).json()["id"]
        self.pay = page.get_by_role("dialog", name="إتمام الدفع والمحاسبة")
        self.confirm = self.pay.get_by_role("button", name="تأكيد الفاتورة")
        self.cash, self.credit = self.pay.get_by_role("radio", name="نقدي"), self.pay.get_by_role("radio", name="بيع آجل")
        self.received = self.pay.get_by_placeholder("0.00").first
        self.down = self.pay.get_by_label("المقدّم")
        with page.expect_response(lambda r: "/api/customers" in r.url and r.ok):  # before a test goes offline
            _open_till(page, shop)

    def owes(self) -> Decimal:
        return Decimal(str(next(c for c in self.api.get("/customers").json() if c["id"] == self.customer)["balance"]))

    def summary(self, key: str = "expected_balance") -> Decimal:
        return Decimal(str(self.api.get(f"/shifts/{self.shift}/summary").json()[key]))

    def scan_and_pay(self) -> None:
        box = self.page.get_by_label("بحث أو باركود")
        box.fill(self.shop["barcode"])
        box.press("Enter")
        expect(self.page.get_by_role("button", name="حذف الصنف")).to_be_visible()
        self.page.keyboard.press("F2")
        expect(self.pay).to_be_visible()

    def pick_customer(self) -> None:
        self.pay.get_by_label("العميل المستحق عليه الفاتورة").select_option(self.customer)

    def done(self) -> dict:
        self.confirm.click()
        self.page.get_by_role("button", name="فاتورة جديدة").click()
        expect(self.pay).to_be_hidden()
        return self.api.get("/sales", params={"product_search": "صنف الكاشير"}).json()[0]


@pytest.fixture
def till(page: Page, shop) -> Till:  # noqa: F811
    return Till(page, shop)


def test_switching_to_credit_leaves_nothing_paid(till: Till):
    start = till.summary()

    # The reported steps.
    till.scan_and_pay()
    till.credit.click()
    till.pick_customer()
    expect(till.down).to_have_value("")
    sale = till.done()
    assert sale["is_credit"] and Decimal(sale["paid_amount"]) == 0
    assert till.owes() == PRICE and till.summary() == start

    # What is typed on credit is a down payment. One that covers it all isn't credit.
    till.scan_and_pay()
    till.pay.get_by_role("button", name="+ إضافة دفعة").click()  # a split payment doesn't stay either
    till.credit.click()
    till.pick_customer()
    till.down.fill("45")
    expect(till.pay.get_by_role("alert")).to_contain_text("المقدّم يغطي الفاتورة كلها")
    expect(till.confirm).to_be_disabled()
    till.down.fill("٢٠")
    sale = till.done()
    assert sale["is_credit"] and Decimal(sale["paid_amount"]) == 20
    assert till.owes() == PRICE * 2 - 20 and till.summary() == start + 20

    # Back to cash: the whole total again, and nothing owed for it.
    till.scan_and_pay()
    till.credit.click()
    till.cash.click()
    expect(till.received).to_have_value("45.00")
    sale = till.done()
    assert not sale["is_credit"] and Decimal(sale["paid_amount"]) == PRICE
    assert till.owes() == PRICE * 2 - 20 and till.summary() == start + 20 + PRICE


def test_credit_is_kept_for_this_cart_and_not_for_the_next(till: Till):
    page = till.page
    finish = page.get_by_role("button", name="إتمام الدفع").last
    till.scan_and_pay()
    till.credit.click()
    till.pick_customer()
    page.keyboard.press("Escape")
    expect(till.pay).to_be_hidden()
    finish.click()
    expect(till.credit).to_be_checked()
    expect(till.down).to_have_value("")
    page.keyboard.press("Escape")
    page.keyboard.press("F2")  # it says «كاش»
    expect(till.cash).to_be_checked()
    till.credit.click()
    page.keyboard.press("Escape")
    expect(till.pay).to_be_hidden()

    page.keyboard.press("F4")  # held: the next cart is someone else's
    box = page.get_by_label("بحث أو باركود")
    box.fill(till.shop["barcode"])
    box.press("Enter")
    expect(page.get_by_role("button", name="حذف الصنف")).to_be_visible()
    finish.click()
    expect(till.cash).to_be_checked()
    expect(till.received).to_have_value("45.00")
    till.done()

    page.keyboard.press("F4")
    held = page.get_by_role("dialog", name="الفواتير المعلقة")
    expect(held).to_contain_text("صنف واحد · تجزئة")


def test_less_than_the_total_is_never_recorded_as_the_total(till: Till):
    drawer, page = till.summary(), till.page

    # Blocked, F2 too, until the cashier says what the rest is: here a debt.
    till.scan_and_pay()
    till.received.fill("20")
    expect(till.confirm).to_be_disabled()
    page.keyboard.press("F2")
    expect(till.pay).to_be_visible()
    till.pay.get_by_role("button", name="سجّل الباقي آجل").click()
    expect(till.down).to_have_value("20")
    expect(till.confirm).to_be_disabled()  # who owes it?
    till.pick_customer()
    sale = till.done()
    assert sale["is_credit"] and Decimal(sale["paid_amount"]) == 20
    assert till.owes() == PRICE - 20 and till.summary() == drawer + 20

    # Or a discount, which can be taken back.
    till.scan_and_pay()
    till.received.fill("40")
    gap = till.pay.get_by_role("button", name="اعمل الفرق خصم")
    gap.click()
    expect(till.confirm).to_be_enabled()
    till.pay.get_by_role("button", name="إلغاء الخصم").click()
    expect(till.confirm).to_be_disabled()
    gap.click()
    sale = till.done()
    assert Decimal(sale["net_total"]) == Decimal(sale["paid_amount"]) == 40
    assert till.summary() == drawer + 60 and till.summary("rounding_total") == 0

    # Piastres are let go, and seen in the shift.
    till.scan_and_pay()
    till.received.fill("44.5")
    expect(till.pay.get_by_text("خصم تقريب")).to_be_visible()
    sale = till.done()
    assert Decimal(sale["net_total"]) == Decimal(sale["paid_amount"]) == Decimal("44.5")
    assert till.summary() == drawer + Decimal("104.5") and till.summary("rounding_total") == Decimal("0.5")

    # Nothing typed is the exact total, as it always was.
    till.scan_and_pay()
    till.received.fill("")
    expect(till.pay.get_by_text("يُسجَّل المطلوب كله نقدًا")).to_be_visible()
    sale = till.done()
    assert Decimal(sale["paid_amount"]) == PRICE and till.summary() == drawer + Decimal("149.5")


def test_without_a_connection_the_same_rules_hold(till: Till):
    """What is kept on the device says what was received, and is recorded so when the line is back."""
    drawer, page = till.summary(), till.page
    page.context.set_offline(True)
    expect(page.get_by_text("مفيش نت، وكمّل بيع عادي.")).to_be_visible()
    till.scan_and_pay()
    till.received.fill("20")
    expect(till.confirm).to_be_disabled()
    till.received.fill("44.5")
    till.confirm.click()
    page.get_by_role("button", name="فاتورة جديدة").click()
    till.scan_and_pay()
    till.received.fill("20")
    till.pay.get_by_role("button", name="سجّل الباقي آجل").click()
    till.pick_customer()
    till.confirm.click()
    page.get_by_role("button", name="فاتورة جديدة").click()
    page.context.set_offline(False)
    expect(page.get_by_text("محفوظة على الجهاز، هتتبعت لوحدها")).to_be_hidden(timeout=30_000)
    assert till.summary() == drawer + Decimal("64.5") and till.owes() == PRICE - 20
    assert till.summary("rounding_total") == Decimal("0.5")
