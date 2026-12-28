"""A product nobody has priced: the till says so on its card and refuses it on the tap or the scan. It went in the
cart at 0.00 and was refused at the end, when the customer may have paid (28 Dec 2026)."""
import uuid
from decimal import Decimal

import pytest
from playwright.sync_api import Browser, Page, expect
from test_till_offline import _open_till, shop  # noqa: F401  (a fixture)

REFUSED = "لسه من غير سعر، فما ينفعش يتباع"


@pytest.fixture
def new_product(shop) -> dict:  # noqa: F811
    product = {"name": f"صنف جديد {uuid.uuid4().hex[:5]}", "unit": "قطعة", "retail_price": "0",
               "wholesale_price": "85.00", "barcode": f"62{uuid.uuid4().int % 10**11:011d}"}
    made = shop["api"].post("/products", json=product)
    made.raise_for_status()
    branch = shop["api"].get("/stock/warehouses").json()[0]["id"]
    shop["api"].post("/stock/movements", json={"product_id": made.json()["id"], "warehouse_id": branch, "qty": 20,
                                               "movement_type": "opening_stock", "unit_cost": 20}).raise_for_status()
    return product


def _scan(page: Page, code: str) -> None:
    page.get_by_label("بحث أو باركود").fill(code)
    page.keyboard.press("Enter")


def _writes_prices(shop: dict, may: bool) -> None:  # noqa: F811
    shop["api"].post("/modules/pos/settings", json={"settings": {"allow_price_override": may}}).raise_for_status()


def test_it_is_refused_before_it_is_in_the_cart(page: Page, shop, new_product):  # noqa: F811
    _writes_prices(shop, False)
    _open_till(page, shop)
    in_cart = page.get_by_role("button", name="حذف الصنف")
    page.get_by_label("بحث أو باركود").fill(new_product["name"])
    card = page.get_by_role("button", name=new_product["name"])
    expect(card).to_contain_text("من غير سعر")
    card.click()
    expect(page.get_by_text(f"«{new_product['name']}» {REFUSED}").first).to_be_visible()
    _scan(page, new_product["barcode"])
    expect(page.get_by_text(f"«{new_product['name']}» {REFUSED}")).to_have_count(2)
    expect(in_cart).to_have_count(0)

    # It has a wholesale price: it sells at that, and changing the sale back to retail is refused before paying.
    page.get_by_role("button", name="جملة", exact=True).click()
    _scan(page, new_product["barcode"])
    expect(in_cart).to_have_count(1)
    page.get_by_role("button", name="تجزئة", exact=True).click()
    page.keyboard.press("F2")
    expect(page.get_by_text(f"«{new_product['name']}» {REFUSED}").last).to_be_visible()
    expect(page.get_by_role("dialog", name="إتمام الدفع والمحاسبة")).to_have_count(0)


@pytest.mark.parametrize("phone", [False, True], ids=["desktop", "phone"])
def test_whoever_may_change_prices_writes_it_there(browser: Browser, shop, new_product, phone):  # noqa: F811
    _writes_prices(shop, True)
    context = browser.new_context(viewport={"width": 390, "height": 844} if phone else {"width": 1366, "height": 900}, locale="ar-EG",
                                  has_touch=phone, is_mobile=phone)
    context.set_default_timeout(30_000)
    page = context.new_page()
    try:
        _open_till(page, shop)
        _scan(page, new_product["barcode"])
        price = page.get_by_role("textbox", name=f"سعر «{new_product['name']}»")
        expect(price).to_be_focused()
        price.fill("0")
        price.press("Enter")
        expect(page.get_by_text("اكتب سعر أكبر من صفر")).to_be_visible()
        # A code scanned meanwhile is a product, not a price.
        page.keyboard.type(shop["barcode"], delay=5)
        page.keyboard.press("Enter")
        expect(price).to_have_count(0)
        _scan(page, new_product["barcode"])
        price.fill("30")
        price.press("Enter")
        expect(price).to_have_count(0)
        _scan(page, new_product["barcode"])  # one more, at the same price
        page.keyboard.press("F2")
        page.get_by_role("button", name="تأكيد الفاتورة").click()
        expect(page.get_by_role("button", name="فاتورة جديدة")).to_be_visible()
        sale = shop["api"].get("/sales", params={"product_search": new_product["name"]}).json()[0]
        assert Decimal(str(sale["net_total"])) == 45 + 2 * 30
    finally:
        context.close()
        _writes_prices(shop, False)
