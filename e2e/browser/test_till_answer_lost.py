"""A sale is recorded and its answer never comes, on a device that can't keep it (a private window, a full disk). The
cashier, asked to confirm again, takes it another way: the till said "done" about a payment nobody recorded, and a sale
moved to credit was recorded twice (29 Dec 2026)."""
from decimal import Decimal

import pytest
from playwright.sync_api import Page, Route, expect
from test_till_credit import Till
from test_till_offline import shop  # noqa: F401  (a fixture)

FULL = "() => { IDBObjectStore.prototype.put = () => { throw new DOMException('full', 'QuotaExceededError'); }; }"


@pytest.mark.parametrize("credit", [False, True], ids=["the same way", "on credit"])
def test_a_sale_confirmed_again_is_recorded_once_and_the_cashier_is_told(page: Page, shop, credit):  # noqa: F811
    till = Till(page, shop)
    page.evaluate(FULL)

    def lose_the_answer(route: Route) -> None:
        assert route.fetch().ok
        route.abort()

    before, drawer = shop["sold"](), till.summary()
    till.scan_and_pay()
    page.route("**/api/sales", lose_the_answer, times=1)
    till.confirm.click()
    expect(till.pay.get_by_text("انقطع الاتصال قبل أن يظهر رقم الفاتورة")).to_be_visible(timeout=30_000)
    if credit:
        till.credit.click()
        till.pick_customer()
    till.confirm.click()

    told = page.get_by_role("dialog", name="البيعة دي اتسجّلت قبل كده" if credit else "تم تسجيل البيع بنجاح")
    expect(told).to_be_visible(timeout=30_000)
    sale = till.api.get("/sales", params={"product_search": "صنف الكاشير"}).json()[0]
    expect(told).to_contain_text(sale["invoice_number"])
    if credit:
        expect(told).to_contain_text("كاش")
        expect(told).to_contain_text("45.00")
    expect(page.get_by_role("button", name="حذف الصنف")).to_have_count(0)  # not there to be charged again
    assert (shop["sold"](), till.owes(), till.summary()) == (before + 1, Decimal(0), drawer + 45)
