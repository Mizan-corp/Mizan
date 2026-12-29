"""A button from the shared kits is at least 44 px each way under a finger, and as small as it was under a mouse."""
import re

import pytest
from conftest import erp_sign_in, workspace_url
from playwright.sync_api import Browser, expect
from test_till_credit import Till
from test_till_offline import shop  # noqa: F401  (a fixture)

# One page per kit (components/kit/button, components/ui), and the ✕ of the dialog the button opens.
SIZES = """() => [...document.querySelectorAll('[role=dialog] button, main button')]
  .filter((e) => e.matches('[data-slot$=close], [data-slot=button], .shrink-0.whitespace-nowrap, [role=dialog] h2 + button') && e.getClientRects().length)
  .map((e) => { const r = e.getBoundingClientRect(); return [(e.ariaLabel || e.textContent).trim(), Math.round(r.width), Math.round(r.height)] })"""


@pytest.mark.parametrize("touch", [True, False], ids=["finger", "mouse"])
def test_shared_buttons_fit_a_finger(browser: Browser, workspace, touch):
    # The mouse is on a wide screen: on a phone's width the pages show only the phone's own buttons.
    context = browser.new_context(viewport={"width": 390 if touch else 1280, "height": 844}, is_mobile=touch, has_touch=touch, reduced_motion="reduce")
    try:
        page = context.new_page()
        assert erp_sign_in(page, workspace).ok
        for path, opens in (("/sales", None), ("/products", "صنف جديد")):
            page.goto(workspace_url(workspace["slug"], path))
            if opens:
                page.locator("main button:visible", has_text=opens).first.click()
                page.locator("[role=dialog]").wait_for()
                page.wait_for_timeout(600)  # the dialog grows into place
            else:
                page.locator("main [data-slot=button]:visible").first.wait_for()  # the first one may be for wider screens
            sizes = page.evaluate(SIZES)
            assert sizes, path
            small = [s for s in sizes if min(s[1:]) < 44]
            assert not small if touch else small, (path, sizes)
    finally:
        context.close()


QUICK = ["مسح", "استلام المبلغ بالكامل", "20", "50", "100", "200", "500", "لأقرب 50"]


@pytest.mark.parametrize("width,height,touch", [(390, 844, True), (1024, 768, True), (1280, 844, False)], ids=["phone", "tablet", "mouse"])
def test_the_amounts_in_the_payment_window_fit_a_finger(browser: Browser, shop, width, height, touch):  # noqa: F811
    """They were 26 px high, and the two beside the box 16 (28 Dec 2026)."""
    context = browser.new_context(viewport={"width": width, "height": height}, is_mobile=touch, has_touch=touch, locale="ar-EG", reduced_motion="reduce")
    context.set_default_timeout(30_000)
    try:
        page = context.new_page()
        till = Till(page, shop)
        box = page.get_by_label("بحث أو باركود")
        box.fill(shop["barcode"])
        box.press("Enter")
        page.get_by_role("button", name="إتمام الدفع").click()  # by hand: a phone doesn't show the cart scan_and_pay looks for
        till.received.fill("100")
        expect(till.pay).to_have_css("transform", re.compile(r"^(none|matrix\(1, 0, 0, 1, 0, 0\))$"))  # the window has finished growing
        boxes = {name: till.pay.get_by_role("button", name=name, exact=True).bounding_box() for name in QUICK}
        window, confirm = till.pay.bounding_box(), till.confirm.bounding_box()
        small = {name: (b["width"], b["height"]) for name, b in boxes.items() if min(b["width"], b["height"]) < 44}
        if touch:
            assert not small
            last = till.pay.get_by_role("button", name="0", exact=True).bounding_box()
            assert last["y"] + last["height"] <= confirm["y"]  # the number keys too, down to the last row
        else:
            assert max(b["height"] for b in boxes.values()) < 30
        assert all(b["x"] >= window["x"] and b["x"] + b["width"] <= window["x"] + window["width"] for b in boxes.values())
        assert confirm["y"] + confirm["height"] <= height  # without scrolling
        assert all(b["y"] + b["height"] <= confirm["y"] for b in boxes.values())
        till.pay.get_by_role("button", name="50", exact=True).click()
        expect(till.received).to_have_value("50.00")
    finally:
        context.close()
