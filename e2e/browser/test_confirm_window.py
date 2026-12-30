"""The confirm window (ConfirmDialog, ui.tsx) holds its buttons' words whatever they are: side by side when they
fit, one above the other when they don't, and on more lines past the window's width."""
import json

import pytest
from playwright.sync_api import Browser

from conftest import erp_sign_in, workspace_url

SHORT = "Get 50,000 lines"
LONG = "Download only the newest 50,000 lines"
LONGER = "Download the newest 50,000 lines of this list and leave out the older ones, which a shorter period will bring"
SAID = "The first 50,000 of 60,000 lines. Search by name or phone number to get the rest."

SHOWN = """(window) => {
  const box = (e) => { const { left, right, top, bottom } = e.getBoundingClientRect(); return { left, right, top, bottom }; };
  return { window: box(window), buttons: [...window.querySelectorAll('button')].filter((b) => b.textContent.trim()).map((b) => {
    const words = document.createRange(); words.selectNodeContents(b);
    return { ...box(b), words: box(words) };
  }) };
}"""


def _holds(inner: dict, outer: dict) -> bool:
    return (inner["left"] >= outer["left"] - 1 and inner["right"] <= outer["right"] + 1
            and inner["top"] >= outer["top"] - 1 and inner["bottom"] <= outer["bottom"] + 1)


@pytest.mark.parametrize(("width", "beside"), [(390, {SHORT}), (1280, {SHORT, LONG})])
def test_a_long_label_stays_in_its_button(browser: Browser, workspace, width, beside):
    phone = width < 900
    context = browser.new_context(viewport={"width": width, "height": 844}, has_touch=phone, is_mobile=phone, reduced_motion="reduce")
    try:
        context.add_init_script("localStorage.setItem('mizan.locale', 'en')")
        page = context.new_page()
        assert erp_sign_in(page, workspace).ok
        page.route("**/contacts/customers/export*", lambda r: r.fulfill(
            status=409, content_type="application/json", body=json.dumps({"detail": SAID, "detail_en": SAID, "code": "file_too_long", "rows": 50_000})))
        page.goto(workspace_url(workspace["slug"], "/customers"))
        if phone:
            page.locator("main").get_by_role("button", name="More", exact=True).first.click()
            page.get_by_role("menuitem", name="Download Excel").click()
        else:
            page.locator("main").get_by_role("button", name="Download Excel").click()
        window = page.get_by_role("dialog").filter(has_text=SAID)
        button = window.get_by_role("button", name=SHORT).element_handle()
        page.wait_for_timeout(500)  # the window settles in place
        for label in (SHORT, LONG, LONGER):
            button.evaluate("(b, label) => { b.textContent = label; }", label)
            seen = window.evaluate(SHOWN)
            first, second = seen["buttons"]
            for b in (first, second):
                assert _holds(b["words"], b) and _holds(b, seen["window"]), (label, seen)
            assert (abs(first["top"] - second["top"]) < 1) == (label in beside), (label, seen)
            assert first["bottom"] <= second["top"] or first["right"] <= second["left"], (label, seen)
    finally:
        context.close()
