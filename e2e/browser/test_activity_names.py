"""«مين عمل إيه» on a phone 390 px wide: the name of every action any module declares is read whole, in both languages, with
the longest record name in it. A code in it stays on one line, and what changed stays inside the card."""
import ast
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest
from playwright.sync_api import Browser

from conftest import erp_sign_in, workspace_url

APP = Path(__file__).resolve().parents[2] / "system/core/backend/app"
LONGEST = {"ar": "شركة النصر للمقاولات العمومية والتوريدات الكهربائية وأعمال الصيانة والتركيبات الصناعية بالقاهرة الكبرى والدلتا",
           "en": "Al Nasr General Contracting, Electrical Supplies, Maintenance and Industrial Installations of Greater Cairo and the Delta"}
CODE = "MNT-7KQ4X9WP"
PART = {"ar": "الحسابات والميزانية العمومية والتقارير المالية", "en": "Accounting, balance sheets and financial reports"}

# What is wrong with each row: words past the card, cut by their box, or under the change; or the code on two lines.
WRONG = """(code) => [...document.querySelectorAll('main [data-slot=list-row]')].flatMap((row) => {
  const card = row.getBoundingClientRect(), [name, change] = row.firstElementChild.children;
  const lines = (from, to) => { const r = document.createRange(); r.setStart(...from); r.setEnd(...to); return [...r.getClientRects()].filter((x) => x.width); };
  const whole = (e) => lines([e, 0], [e, e.childNodes.length]);
  const wrong = [];
  for (const [what, e] of [['name', name], ['change', change]]) {
    if (whole(e).some((x) => x.left < card.left || x.right > card.right)) wrong.push(`${what} past the card`);
    if ([e, ...e.querySelectorAll('*')].some((x) => getComputedStyle(x).overflow !== 'visible' && (x.scrollWidth > x.clientWidth + 1 || x.scrollHeight > x.clientHeight + 1)))
      wrong.push(`${what} cut`);
  }
  const a = name.getBoundingClientRect(), b = change.getBoundingClientRect();
  if (a.left < b.right - 1 && b.left < a.right - 1 && a.top < b.bottom - 1 && b.top < a.bottom - 1) wrong.push('one over the other');
  const texts = document.createTreeWalker(name, NodeFilter.SHOW_TEXT);
  for (let t; (t = texts.nextNode());) {
    const at = t.data.indexOf(code);
    if (at >= 0 && new Set(lines([t, at], [t, at + code.length]).map((x) => Math.round(x.top))).size > 1) wrong.push('code on two lines');
  }
  return wrong.map((why) => `${why}: ${name.textContent}`);
})"""


def _names(lang: str) -> list[str]:
    """The name in `lang` of every `Action(…)` in the modules' audited.py, whether written there, in a pair of its own
    (`Action(*_PAIR, …)`), or with a word put into it, which is taken at its longest."""
    def said(node) -> str:
        if isinstance(node, ast.JoinedStr):
            return "".join(v.value if isinstance(v, ast.Constant) else {"ar": "مسودة الفاتورة", "en": "the quotation"}[lang] for v in node.values)
        return ast.literal_eval(node)

    names = set()
    for path in APP.rglob("audited.py"):
        code = ast.parse(path.read_text(encoding="utf-8"))
        pairs = {a.targets[0].id: a.value for a in code.body if isinstance(a, ast.Assign) and isinstance(a.targets[0], ast.Name)}
        for call in ast.walk(code):
            if isinstance(call, ast.Call) and getattr(call.func, "id", "") == "Action":
                both = [x for a in call.args for x in (pairs[a.value.id].elts if isinstance(a, ast.Starred) else [a])]
                names.add(said(both[lang == "en"]))
    return sorted(names)


def _filled(name: str, record: str, other: str) -> str:
    """As the server fills it (platform/audit/activity.py, fill): "[a {x}|b]" is a, and each thing filled in is marked."""
    name = re.sub(r"\[([^|\]]*)[^\]]*\]", r"\1", name)
    return re.sub(r"\{(\w+)\}", lambda f: f"\u2068{record if f[1] == 'record' else other}\u2069", name)


@pytest.mark.parametrize("lang", ["ar", "en"])
def test_every_action_is_read_whole_on_a_phone(browser: Browser, workspace, lang):
    names, longest = _names(lang), LONGEST[lang]
    assert len(names) > 200, "the names are declared elsewhere now"
    parts = {"name": None, "was": None, "now": {"text": ("، " if lang == "ar" else ", ").join(f"− {PART[lang]}" for _ in range(3)), "money": False, "bad": False}}
    price = {"name": {"ar": "سعر البيع", "en": "Selling price"}[lang], **{side: {"text": text, "money": True, "bad": False} for side, text in (("was", "48250.75"), ("now", "61300.5"))}}
    rows = [{"id": f"{n}-{i}", "at": datetime.now(timezone.utc).isoformat(), "who": "سيد", "role": None, "what": _filled(name, record, longest), "change": change,
             "branch": None, "details": [], "old": False, "reason": None, "open": None}
            for n, name in enumerate(names) for i, (record, change) in enumerate(((longest, parts), (CODE, price)))]
    context = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True, reduced_motion="reduce")
    try:
        context.add_init_script(f"localStorage.setItem('mizan.locale', '{lang}')")
        page = context.new_page()
        assert erp_sign_in(page, workspace).ok
        page.route("**/audit/activity?*", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(
            {"items": rows, "total": len(rows), "page": 1, "page_size": len(rows)})))
        page.goto(workspace_url(workspace["slug"], "/audit"))
        page.locator("main [data-slot=list-row]").nth(len(rows) - 1).wait_for()
        page.evaluate("document.fonts.ready")
        wrong = page.evaluate(WRONG, CODE)
        assert not wrong, (len(wrong), wrong[:12])
        assert page.evaluate("document.scrollingElement.scrollWidth <= innerWidth")
    finally:
        context.close()
