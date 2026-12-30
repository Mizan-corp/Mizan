"""The daily lists on a phone 390 px wide: what each one is read for (a customer's balance, a sale's status) is on
the screen without scrolling sideways, whole and with nothing over it, in Arabic and in English."""
import httpx
import pytest
from playwright.sync_api import Browser

from conftest import API, erp_login, erp_sign_in, workspace_url

NAME = "شركة النصر للمقاولات العمومية والتوريدات الكهربائية وأعمال الصيانة والتركيبات الصناعية بالقاهرة الكبرى"
PERSON = "عبد الرحمن محمد عبد المنعم الشرقاوي أبو العلا الأنصاري"
SUPPLIER = "شركة السويدي للكابلات والمستلزمات الكهربائية والتوريدات العمومية بالعاشر من رمضان ومدن القناة"
PRODUCT = "مولد كهرباء ديزل صامت 20 كيلو فولت أمبير بلوحة تحويل أوتوماتيك"

# For each text in the row of `name`: "" when it can be read there, else why not. Both ends of it are looked at, so a
# column pushed off the side, cut by its box or covered by another fails. Only a name may be cut, at its end.
UNREADABLE = """([name, texts]) => {
  const says = (e, text) => (e.textContent + ' ' + (e.getAttribute('aria-label') ?? '')).includes(text);
  const row = [...document.querySelectorAll('main li, main tr')].find((e) => says(e, name));
  return Object.fromEntries([name, ...texts].map((text) => {
    const e = [...row.querySelectorAll('*')].find((x) => says(x, text) && ![...x.children].some((c) => says(c, text)) && x.getClientRects().length);
    if (!e) return [text, 'not in the row'];
    e.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'instant' });  // the page itself glides
    for (let box = e.parentElement; box; box = box.parentElement) box.scrollLeft = 0;
    let { left, right, top, height } = e.getBoundingClientRect();
    const cut = text === name && e.parentElement.closest('.truncate');
    if (cut) {
      const shown = cut.getBoundingClientRect();
      if (getComputedStyle(cut).direction === 'rtl' ? right > shown.right + 1 : left < shown.left - 1) return [text, 'cut at its start'];
      if (shown.width < 150) return [text, `cut to ${Math.round(shown.width)} px`];
      ({ left, right } = shown);
    }
    if (left < 0 || right > innerWidth) return [text, `off the side: ${Math.round(left)} to ${Math.round(right)}`];
    const seen = [left + 2, right - 2].map((x) => document.elementFromPoint(x, top + height / 2));
    return [text, seen.every((x) => x && row.contains(x)) ? '' : 'cut or covered'];
  }));
}"""


@pytest.fixture()
def shop(workspace) -> dict:
    """A customer with a long name who owes 48,250.75 on one sale, a cashier with a long name, a supplier with a long name we owe
    61,300.50, and an order from it."""
    token = erp_login(workspace["slug"], workspace["login"], workspace["password"]).json()["access_token"]
    with httpx.Client(base_url=API, headers={"Authorization": f"Bearer {token}"}, timeout=60) as api:
        def call(method: str, path: str, **body):
            r = api.request(method, path, **({"json": body} if body else {}))
            assert r.is_success, (path, r.status_code, r.text[:300])
            return r.json()

        place = call("GET", "/stock/warehouses")[0]
        branch = place["id"]
        call("POST", "/users", username="e2e-long", full_name=PERSON, password="E2eLong9!x", role="cashier", warehouse_ids=[branch])
        product = call("POST", "/products", name=PRODUCT, unit="قطعة", retail_price=48250.75, wholesale_price=48250.75,
                       cost_price=10, stock_status="untracked")["id"]
        customer = call("POST", "/customers", name=NAME, phone="01000000031")["id"]
        call("POST", "/shifts/open", warehouse_id=branch, initial_amount=0)
        owed = call("POST", "/sales", warehouse_id=branch, customer_id=customer, is_credit=True, payment_method="credit", paid_amount=0,
                    items=[{"product_id": product, "qty": 1, "unit_price": 48250.75}])
        supplier = call("POST", "/suppliers", name=SUPPLIER, phone="01000000032")["id"]
        call("POST", f"/suppliers/{supplier}/transactions", amount=61300.50, type="debit")
        order = call("POST", "/purchases", warehouse_id=branch, supplier_id=supplier, items=[{"product_id": product, "qty": 1, "unit_cost": 73450.25}])
    return {**workspace, "invoice": owed["invoice_number"], "branch": place["name"], "order": order["po_number"]}


@pytest.mark.parametrize("lang", ["ar", "en"])
@pytest.mark.parametrize("width", [390, 1440])
def test_an_opened_invoice_shows_its_lines_whole(browser: Browser, shop, lang, width):
    context = browser.new_context(viewport={"width": width, "height": 844}, reduced_motion="reduce")
    try:
        context.add_init_script(f"localStorage.setItem('mizan.locale', '{lang}')")
        page = context.new_page()
        assert erp_sign_in(page, shop).ok
        page.goto(workspace_url(shop["slug"], "/sales"))
        page.locator("main").get_by_text(shop["invoice"]).locator("visible=true").first.click(force=True)
        sheet = page.locator("[data-slot=sheet-content]")
        sheet.get_by_role("cell", name=PRODUCT).wait_for()
        page.wait_for_timeout(500)  # the sheet slides into place
        panel, close = sheet.bounding_box(), sheet.locator("[data-slot=sheet-close]").bounding_box()
        for cell in sheet.locator("td, th").all():
            box = cell.bounding_box()
            assert box["x"] >= panel["x"] and box["x"] + box["width"] <= panel["x"] + panel["width"], (cell.inner_text(), box, panel)
        word, number = sheet.locator("[data-slot=sheet-title]").evaluate("""(e) => [e.firstChild, e.querySelector('bdi')].map((n) => {
          const r = document.createRange(); r.selectNodeContents(n); const { left, right } = r.getBoundingClientRect(); return [left, right]; })""")
        assert (word[0] >= number[1] - 1) if lang == "ar" else (word[1] <= number[0] + 1), (word, number)
        assert close["x"] + close["width"] <= number[0] if lang == "ar" else close["x"] >= number[1], (close, number)
    finally:
        context.close()


@pytest.mark.parametrize("width", [390, 1024, 1280])
def test_a_long_name_never_pushes_collecting_out(browser: Browser, shop, width):
    context = browser.new_context(viewport={"width": width, "height": 844}, reduced_motion="reduce")
    try:
        page = context.new_page()
        assert erp_sign_in(page, shop).ok
        page.goto(workspace_url(shop["slug"], "/customers"))
        button = page.locator("main").locator("tr, li").filter(has_text=NAME).get_by_role("button", name="تحصيل").first
        button.wait_for()
        assert button.evaluate("""(e) => { const { left, right, top, height } = e.getBoundingClientRect();
          return [left + 2, right - 2].every((x) => e.contains(document.elementFromPoint(x, top + height / 2))); }"""), (width, button.bounding_box())
    finally:
        context.close()


@pytest.mark.parametrize("lang", ["ar", "en"])
def test_what_a_list_is_read_for_is_on_the_phone(browser: Browser, shop, lang):
    lists = {
        "/dashboard": [NAME, shop["invoice"], "48,250.75", {"ar": "متبقي", "en": "Unpaid"}[lang]],
        "/customers": [NAME, "48,250.75", {"ar": "تحصيل", "en": "Collect"}[lang]],
        "/sales": [NAME, shop["invoice"], "48,250.75", {"ar": "متبقي", "en": "Unpaid"}[lang]],
        "/products": [PRODUCT, "48,250.75", {"ar": "لسه ما اتجردش", "en": "Not counted yet"}[lang]],
        "/suppliers": [SUPPLIER, "61,300.50", {"ar": "سداد", "en": "Pay"}[lang]],
        "/purchases": [SUPPLIER, shop["order"], "73,450.25", {"ar": "مسودة", "en": "Draft"}[lang]],
        "/inventory": [PRODUCT, {"ar": "لسه ما اتجردش", "en": "Not counted yet"}[lang]],
        "/settings/staff": [PERSON, {"ar": "كاشير", "en": "Cashier"}[lang], shop["branch"]],
    }
    context = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    try:
        context.add_init_script(f"localStorage.setItem('mizan.locale', '{lang}')")
        page = context.new_page()
        assert erp_sign_in(page, shop).ok
        for path, (name, *texts) in lists.items():
            page.goto(workspace_url(shop["slug"], path))
            page.locator("main").get_by_text(name).first.wait_for()
            for _ in range(40):  # a row draws its name first: what depends on another answer, as the stock's state does, comes after it
                problems = {text: why for text, why in page.evaluate(UNREADABLE, [name, texts]).items() if why}
                if "not in the row" not in problems.values():
                    break
                page.wait_for_timeout(250)
            assert not problems, (path, lang, problems)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (path, lang, "the page scrolls sideways")
    finally:
        context.close()


EXPENSE = "صيانة وتجديد واجهة المحل ولوحة الإعلانات المضيئة وتركيب كشافات جديدة للشارع الرئيسي"


@pytest.mark.parametrize("lang", ["ar", "en"])
def test_an_expense_shows_its_amount_and_status_on_the_phone(browser: Browser, workspace, lang):
    token = erp_login(workspace["slug"], workspace["login"], workspace["password"]).json()["access_token"]
    made = httpx.post(f"{API}/expenses", headers={"Authorization": f"Bearer {token}"}, timeout=60, json={"description": EXPENSE, "amount": "48250.75"})
    assert made.is_success, made.text[:300]
    context = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    try:
        context.add_init_script(f"localStorage.setItem('mizan.locale', '{lang}')")
        page = context.new_page()
        assert erp_sign_in(page, workspace).ok
        page.goto(workspace_url(workspace["slug"], "/finance"))
        page.get_by_role("button", name={"ar": "مصادقات وسجل المصروفات", "en": "Expenses"}[lang]).first.click()
        page.locator("main li").get_by_text(EXPENSE).first.wait_for()
        # The page's tabs are one row, and the open one is in sight.
        row = page.locator("main nav:has([aria-current=page])").bounding_box()
        tab = page.locator("main nav [aria-current=page]").bounding_box()
        assert row["height"] < 60 and tab["x"] >= 0 and tab["x"] + tab["width"] <= 390, (lang, row, tab)
        texts = ["48,250.75", {"ar": "مسودة بانتظار الاعتماد", "en": "Draft"}[lang]]
        problems = {text: why for text, why in page.evaluate(UNREADABLE, [EXPENSE, texts]).items() if why}
        assert not problems, (lang, problems)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (lang, "the page scrolls sideways")
    finally:
        context.close()
