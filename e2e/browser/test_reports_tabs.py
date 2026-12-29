"""The reports' tabs: one row at every width that scrolls inside its own box, with the open report's tab in sight and
a faded edge only on the side where more tabs follow."""
import pytest
from playwright.sync_api import Browser

from conftest import erp_sign_in, workspace_url

ROW = """() => {
  const list = document.querySelector('main [role=tablist]'), box = list.getBoundingClientRect();
  const tabs = [...list.querySelectorAll('[role=tab]')].map((t) => t.getBoundingClientRect());
  const open = list.querySelector('[aria-selected=true]').getBoundingClientRect();
  const more = [box.left - Math.min(...tabs.map((t) => t.left)) > 1 && 'left', Math.max(...tabs.map((t) => t.right)) - box.right > 1 && 'right'];
  return { rows: new Set(tabs.map((t) => Math.round(t.top))).size, inside: box.left >= 0 && box.right <= innerWidth,
           page: document.documentElement.scrollWidth - innerWidth, open: open.left >= box.left - 1 && open.right <= box.right + 1,
           fade: (list.dataset.more ?? '') === more.filter(Boolean).join(' ') };
}"""


@pytest.mark.parametrize("lang", ["ar", "en"])
def test_the_reports_tabs_are_one_row(browser: Browser, workspace, lang):
    for width in (390, 768, 1024, 1440):
        context = browser.new_context(viewport={"width": width, "height": 844}, reduced_motion="reduce")
        try:
            context.add_init_script(f"localStorage.setItem('mizan.locale', '{lang}')")
            page = context.new_page()
            assert erp_sign_in(page, workspace).ok
            for tab in ("daily", "overview"):
                page.goto(workspace_url(workspace["slug"], f"/reports?tab={tab}"))
                page.locator("main [role=tab][aria-selected=true]").wait_for()
                page.wait_for_timeout(400)
                assert page.evaluate(ROW) == {"rows": 1, "inside": True, "page": 0, "open": True, "fade": True}, (width, lang, tab)
        finally:
            context.close()
