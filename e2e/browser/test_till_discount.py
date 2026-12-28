"""The discount box of a cart line. The bug (28 Dec 2026): the quantity's minus lay over «ج.م», so choosing
pounds sold one piece less, with no warning."""
import uuid

import pytest
from playwright.sync_api import Browser, Locator, Page, expect
from test_till_offline import _open_till, shop  # noqa: F401  (a fixture)


def _click(page: Page, target: Locator, *at: float) -> None:
    """Where a mouse would, at these parts of its width: Playwright's own click refuses a covered button, and a
    cashier can't tell."""
    box = target.bounding_box()
    for part in at:
        page.mouse.click(box["x"] + 3 + part * (box["width"] - 6), box["y"] + box["height"] / 2)


@pytest.fixture(params=[(1024, False), (1366, False), (1920, False), (1024, True)], ids=["1024", "1366", "1920", "1024-touch"])
def screen(request, browser: Browser) -> Page:
    width, touch = request.param
    context = browser.new_context(viewport={"width": width, "height": 900}, locale="ar-EG", has_touch=touch, is_mobile=touch)
    context.set_default_timeout(30_000)
    yield context.new_page()
    context.close()


def test_choosing_the_discounts_kind_leaves_the_quantity(screen: Page, shop):  # noqa: F811
    page = screen
    api = shop["api"]
    branch = api.get("/stock/warehouses").json()[0]["id"]
    products = []
    # The amounts are long, and so is what stands beside the discount.
    for name, unit, price, qty in (("شاشة كمبيوتر LG", "قطعة", "5450.00", "3"), ("جبنة رومي قديمة", "كيلو", "239.95", "0.333")):
        barcode = f"62{uuid.uuid4().int % 10**11:011d}"
        product = api.post("/products", json={"name": name, "unit": unit, "retail_price": price, "barcode": barcode})
        product.raise_for_status()
        api.post("/stock/movements", json={"product_id": product.json()["id"], "warehouse_id": branch, "qty": 20,
                                           "movement_type": "opening_stock", "unit_cost": 20}).raise_for_status()
        products.append((name, barcode, qty))
    _open_till(page, shop)
    for name, barcode, qty in products:
        page.get_by_label("بحث أو باركود").fill(barcode)
        page.keyboard.press("Enter")
        line = page.get_by_role("listitem").filter(has_text=name)
        quantity = line.get_by_label(f"كمية {name}")
        quantity.fill(qty)
        quantity.press("Enter")

        _click(page, line.get_by_role("button", name=f"خصم على {name}"), 0.5)
        expect(quantity).to_have_value(qty)
        amount = line.get_by_role("textbox", name=f"خصم على {name}")
        _click(page, amount, 0, 0.5, 1)
        page.keyboard.type("5")
        for kind in ("%", "ج.م", "%", "ج.م"):
            button = line.get_by_role("button", name=kind, exact=True)
            _click(page, button, 0, 0.5, 1)
            expect(quantity).to_have_value(qty)
            expect(button).to_have_attribute("aria-pressed", "true")
        amount.press("Enter")
        # And the word that opens it again, now longer: it says how much.
        _click(page, line.get_by_role("button", name=f"خصم على {name}"), 0.5)
        expect(amount).to_have_value("5")
        expect(quantity).to_have_value(qty)
        amount.fill("7")
        page.keyboard.press("F6")  # to the quantity, with the discount kept
        expect(quantity).to_be_focused()
        expect(line.get_by_text("−7.00")).to_be_visible()
        quantity.press("Escape")
