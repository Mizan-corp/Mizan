"""The reports' tabs: one row at every width that scrolls inside its own box, with the open report's tab in sight and
a faded edge only on the side where more tabs follow. On a phone, or with touch, each tab is 44 px to touch."""
import pytest
from playwright.sync_api import Browser

from conftest import erp_sign_in, workspace_url

ROW = """() => {
  const list = document.querySelector('main [role=tablist]'), box = list.getBoundingClientRect();
  const tabs = [...list.querySelectorAll('[role=tab]')].map((t) => t.getBoundingClientRect());
  const open = list.querySelector('[aria-selected=true]').getBoundingClientRect();
  const more = [box.left - Math.min(...tabs.map((t) => t.left)) > 1 && 'left', Math.max(...tabs.map((t) => t.right)) - box.right > 1 && 'right'];
  const size = Math.min(...tabs.flatMap((t) => [t.width, t.height]));
  return { size, rows: new Set(tabs.map((t) => Math.round(t.top))).size, inside: box.left >= 0 && box.right <= innerWidth,
           page: document.documentElement.scrollWidth - innerWidth, open: open.left >= box.left - 1 && open.right <= box.right + 1,
           fade: (list.dataset.more ?? '') === more.filter(Boolean).join(' ') };
}"""


@pytest.mark.parametrize("lang", ["ar", "en"])
def test_the_reports_tabs_are_one_row(browser: Browser, workspace, lang):
    for width, touch in ((390, True), (390, False), (768, True), (1024, False), (1440, False)):
        context = browser.new_context(viewport={"width": width, "height": 844}, has_touch=touch, is_mobile=touch, reduced_motion="reduce")
        try:
            context.add_init_script(f"localStorage.setItem('mizan.locale', '{lang}')")
            page = context.new_page()
            assert erp_sign_in(page, workspace).ok
            for tab in ("daily", "overview"):
                page.goto(workspace_url(workspace["slug"], f"/reports?tab={tab}"))
                page.locator("main [role=tab][aria-selected=true]").wait_for()
                page.wait_for_timeout(400)
                row = page.evaluate(ROW)
                size = row.pop("size")
                assert size >= (44 if touch or width < 768 else 36), (width, touch, lang, tab, size)
                assert row == {"rows": 1, "inside": True, "page": 0, "open": True, "fade": True}, (width, lang, tab)
        finally:
            context.close()
