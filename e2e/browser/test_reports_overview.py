"""The company overview on a small laptop with eight-digit amounts: every amount and its currency on one line, whole inside
its card and its table. The top bar stays on one line too, with a shift open."""
import json

import pytest
from playwright.sync_api import Browser

from conftest import erp_sign_in, workspace_url

BIG = "63308173.66"
OVERVIEW = {
    "period": {"from": "2026-12-01", "to": "2026-12-29"},
    "summary": {"profit_margin": 100, **{k: BIG for k in (
        "total_revenue", "total_profit", "total_stock_cost", "total_stock_retail", "total_customer_debt", "total_supplier_debt",
        "total_cash_in_drawers", "net_capital")}, "total_safes_balance": "0"},
    "branches": [{"id": "1", "name": "الفرع الرئيسي", "invoice_count": 291, **{k: BIG for k in (
        "revenue", "gross_profit", "uncosted_sales", "credit_sales", "cash_sales")}}],
    "stock_per_warehouse": [{"id": "1", "name": "الفرع الرئيسي", "stock_cost_value": BIG, "stock_retail_value": BIG, "total_units": 9, "uncounted": 6}],
    "low_stock": [],
    "customer_debts": [{"id": "1", "name": "شركة السويدي للكابلات والمستلزمات الكهربائية", "phone": "+201005550101", "balance_due": BIG}],
    "supplier_debts": [],
    "cash_drawers": [{"name": "الفرع الرئيسي", "cashier": "أحمد كمال", "initial_amount": BIG, "net_movement": BIG, "expected": BIG}],
}

AMOUNTS = """() => {
  const seen = [], wrong = [], walk = document.createTreeWalker(document.querySelector('main'), NodeFilter.SHOW_TEXT);
  for (let n; (n = walk.nextNode());) {
    const e = n.parentElement;
    if (!n.data.includes('63,308,173.66') || !e.closest('.num') || !e.checkVisibility()) continue;  // the phone's summary is in the page too, hidden
    const r = document.createRange(); r.selectNodeContents(e.closest('.num'));
    const text = r.getBoundingClientRect(), box = (e.closest('table')?.parentElement ?? e.closest('.rounded-xl')).getBoundingClientRect();
    const lines = new Set([...r.getClientRects()].map((x) => Math.round(x.bottom))).size;
    seen.push(e.closest('table') ? 'table' : 'card');
    if (lines > 1 || text.left < box.left || text.right > box.right || box.left < 0 || box.right > innerWidth) wrong.push([n.data, lines, text.left, text.right, box.left, box.right]);
  }
  return { cards: seen.filter((x) => x === 'card').length, cells: seen.filter((x) => x === 'table').length, wrong };
}"""

BAR = """() => {
  const bar = document.querySelector('header'), wrong = [], boxes = [], walk = document.createTreeWalker(bar, NodeFilter.SHOW_TEXT);
  for (let n; (n = walk.nextNode());) {
    const r = document.createRange(); r.selectNodeContents(n);
    if (new Set([...r.getClientRects()].map((x) => Math.round(x.bottom))).size > 1) wrong.push(n.data);
  }
  for (const e of bar.querySelectorAll('a, button')) { const b = e.getBoundingClientRect(); if (b.width) boxes.push([b.left, b.right, e.textContent]); }
  boxes.sort((a, b) => a[0] - b[0]);
  boxes.forEach((b, i) => { if (b[0] < 0 || b[1] > innerWidth || (i && b[0] < boxes[i - 1][1] - 1)) wrong.push(b); });
  return wrong;
}"""


@pytest.mark.parametrize("lang", ["ar", "en"])
def test_amounts_are_whole_and_the_top_bar_is_one_line(browser: Browser, workspace, lang):
    for width in (1024, 1440):
        context = browser.new_context(viewport={"width": width, "height": 844}, reduced_motion="reduce")
        try:
            context.add_init_script(f"localStorage.setItem('mizan.locale', '{lang}')")
            page = context.new_page()
            assert erp_sign_in(page, workspace).ok
            page.route("**/admin/overview?*", lambda route: route.fulfill(content_type="application/json", body=json.dumps(OVERVIEW)))
            page.route("**/shifts/current*", lambda route: route.fulfill(content_type="application/json", body=json.dumps({"id": "1", "started_at": "2026-12-28T16:53:00Z"})))
            page.goto(workspace_url(workspace["slug"], "/reports?tab=overview"))
            page.locator("main table").first.wait_for()
            page.locator("header .animate-pulse").wait_for()
            page.wait_for_timeout(400)
            amounts = page.evaluate(AMOUNTS)
            assert amounts["cards"] == 5 and amounts["cells"] == 9, amounts
            assert amounts["wrong"] == [], (width, lang)
            assert page.evaluate(BAR) == [], (width, lang)
        finally:
            context.close()
