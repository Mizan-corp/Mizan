"""An amount reads as its number and then its currency, in both languages: «1,850.00 ج.م» from the right, "1,850.00 EGP"
from the left, below zero and with the piastres apart too. A phone and a document's number stay left to right. Measured
where the browser draws each character, in the app's own number style."""
import pytest
from playwright.sync_api import Browser

from conftest import erp_sign_in, workspace_url

DRAWN = """(html) => {
  const e = document.createElement('div'); e.innerHTML = /class="num">[^<]*<.(p|strong|dd|button)>$/.test(html) ? html : `المبلغ <span class="num">${html}</span>`; document.querySelector('main').append(e);
  const seen = [], walk = document.createTreeWalker(e.querySelector('.num'), NodeFilter.SHOW_TEXT);
  for (let n; (n = walk.nextNode());) for (let i = 0; i < n.data.length; i++) {
    if (/[\\s\\u2066-\\u2069]/.test(n.data[i])) continue;
    const r = document.createRange(); r.setStart(n, i); r.setEnd(n, i + 1); seen.push([r.getBoundingClientRect().left, n.data[i]]);
  }
  e.remove();
  return seen.sort((a, b) => a[0] - b[0]).map((x) => x[1]).join('');
}"""
POUND = "ج.م"[::-1]  # as drawn, from the left


@pytest.mark.parametrize("lang", ["ar", "en"])
def test_the_currency_comes_after_the_number(browser: Browser, workspace, lang):
    context = browser.new_context()
    try:
        context.add_init_script(f"localStorage.setItem('mizan.locale', '{lang}')")
        page = context.new_page()
        assert erp_sign_in(page, workspace).ok
        page.goto(workspace_url(workspace["slug"], "/customers"))
        page.locator("main h1").wait_for()
        for html, drawn in {
            "1,850.00 ج.م": POUND + "1,850.00",
            "\u2066-350.00\u2069 ج.م": POUND + "-350.00",
            "<b>1,850</b><small>.75</small> <small>ج.م</small>": POUND + "1,850.75",
            '<span dir="rtl" class="inline-flex"><span class="num">1,850.00</span><span>ج.م</span></span>': POUND + "1,850.00",
            "1,850.00 EGP": "1,850.00EGP",
            "\u2066-350.00\u2069 EGP": "-350.00EGP",
            "+20 100 555 0101": "+201005550101",
            "INV-2026-0001": "INV-2026-0001",
        }.items():
            assert page.evaluate(DRAWN, html) == drawn, (lang, html)
        # moneyIn's text straight in a `num` element of any kind, as the clinic's screens have it.
        for tag in ("p", "strong", "dd", "button"):
            for text, drawn in {"300.00 ج.م": POUND + "300.00", "دفع 300.00 ج.م": POUND + "300.00" + "دفع"[::-1], "300.00 EGP": "300.00EGP"}.items():
                assert page.evaluate(DRAWN, f'<{tag} class="num">{text}</{tag}>') == drawn, (lang, tag, text)
    finally:
        context.close()


EDGES = """() => {
  const t = document.createElement('table'); t.style.width = '600px';
  t.innerHTML = ['', 'text-end', 'text-center'].map((c) => `<tr><th class="${c || 'text-start'}">الكمية</th></tr>`
    + ['0', '12 قطعة', '1,850.00 ج.م', '1,850.00 EGP', '—'].map((x) => `<tr><td class="num ${c}">${x}</td></tr>`).join('')
    + `<tr><td dir="ltr" class="${c}">INV-1</td></tr>`).join('');
  document.querySelector('main').append(t);
  let heading; const off = [];
  for (const cell of t.querySelectorAll('th, td')) {
    const r = document.createRange(); r.selectNodeContents(cell);
    const text = r.getBoundingClientRect(), box = cell.getBoundingClientRect(), mid = (text.left + text.right - box.left - box.right) / 2;
    const side = Math.abs(mid) < 4 ? 'centre' : mid < 0 ? 'left' : 'right';
    if (cell.tagName === 'TH') heading = side; else if (side !== heading) off.push([cell.textContent, cell.className, side, heading]);
  }
  t.remove();
  return off;
}"""


@pytest.mark.parametrize("lang", ["ar", "en"])
def test_a_number_stands_under_its_heading(browser: Browser, workspace, lang):
    context = browser.new_context()
    try:
        context.add_init_script(f"localStorage.setItem('mizan.locale', '{lang}')")
        page = context.new_page()
        assert erp_sign_in(page, workspace).ok
        page.goto(workspace_url(workspace["slug"], "/customers"))
        page.locator("main h1").wait_for()
        assert page.evaluate(EDGES) == []
    finally:
        context.close()
