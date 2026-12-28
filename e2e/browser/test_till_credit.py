"""Paying on credit at the till: what the customer owes and what the drawer expects afterwards.

The bug (28 Dec 2026): pay in cash, then switch to credit. The total stayed in the hidden cash box, so the
sale was on credit and paid in full: the customer owed nothing, and the drawer expected cash that never came."""
from decimal import Decimal

from playwright.sync_api import Page, expect
from test_till_offline import _open_till, shop  # noqa: F401  (a fixture)

PRICE = Decimal("45")


def test_switching_to_credit_leaves_nothing_paid(page: Page, shop):  # noqa: F811
    api = shop["api"]
    customer = api.post("/customers", json={"name": "عميل آجل"}).json()["id"]
    branch = api.get("/stock/warehouses").json()[0]["id"]
    shift = api.get("/shifts/current", params={"warehouse_id": branch}).json()["id"]

    def owes() -> Decimal:
        return Decimal(str(next(c for c in api.get("/customers").json() if c["id"] == customer)["balance"]))

    def drawer() -> Decimal:
        return Decimal(str(api.get(f"/shifts/{shift}/summary").json()["expected_balance"]))

    pay = page.get_by_role("dialog", name="إتمام الدفع والمحاسبة")
    confirm = pay.get_by_role("button", name="تأكيد الفاتورة")
    cash, credit = pay.get_by_role("radio", name="نقدي"), pay.get_by_role("radio", name="بيع آجل")
    down = pay.get_by_label("المقدّم")

    def scan_and_pay() -> None:
        box = page.get_by_label("بحث أو باركود")
        box.fill(shop["barcode"])
        box.press("Enter")
        expect(page.get_by_role("button", name="حذف الصنف")).to_be_visible()
        page.keyboard.press("F2")
        expect(pay).to_be_visible()

    def on_credit() -> None:
        credit.click()
        pay.get_by_role("combobox").select_option(customer)

    def done() -> dict:
        confirm.click()
        page.get_by_role("button", name="فاتورة جديدة").click()
        expect(pay).to_be_hidden()
        return api.get("/sales", params={"product_search": "صنف الكاشير"}).json()[0]

    _open_till(page, shop)
    start = drawer()

    # The reported steps.
    scan_and_pay()
    on_credit()
    expect(down).to_have_value("")
    sale = done()
    assert sale["is_credit"] and Decimal(sale["paid_amount"]) == 0
    assert owes() == PRICE and drawer() == start

    # What is typed on credit is a down payment. One that covers it all isn't credit.
    scan_and_pay()
    pay.get_by_role("button", name="+ إضافة دفعة").click()  # a split payment doesn't stay either
    on_credit()
    down.fill("45")
    expect(pay.get_by_role("alert")).to_contain_text("المقدّم يغطي الفاتورة كلها")
    expect(confirm).to_be_disabled()
    down.fill("٢٠")
    sale = done()
    assert sale["is_credit"] and Decimal(sale["paid_amount"]) == 20
    assert owes() == PRICE * 2 - 20 and drawer() == start + 20

    # Back to cash: the whole total again, and nothing owed for it.
    scan_and_pay()
    on_credit()
    cash.click()
    expect(pay.get_by_placeholder("0.00").first).to_have_value("45.00")
    sale = done()
    assert not sale["is_credit"] and Decimal(sale["paid_amount"]) == PRICE
    assert owes() == PRICE * 2 - 20 and drawer() == start + 20 + PRICE
