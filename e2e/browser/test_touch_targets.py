"""A button from the shared kits is at least 44 px each way under a finger, and as small as it was under a mouse."""
import pytest
from playwright.sync_api import Browser

from conftest import erp_sign_in, workspace_url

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
