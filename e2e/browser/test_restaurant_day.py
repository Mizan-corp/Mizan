"""A restaurant's whole day in the browser, from an empty shop opened at sign-up: its menu and tables, the shift, a table
that adds and cancels, a discount, each way of paying, a bill split between two, a takeaway, a return, and closing with the drawer, the stock and the
reports in agreement. Once for each answer to «شغلك شكله إيه؟»: with tables the kitchen has a screen and a printer, and
takeaway only has the printer alone. The activity is offered at sign-up because this passes."""
import re
import uuid
from dataclasses import dataclass, field

import httpx
from conftest import API, OWNER, WEBSITE, erp_login, workspace_url
from playwright.sync_api import Locator, Page, expect

KOSHARY, SOUP, WATER = "كشري", "شوربة عدس", "مياه"
PRICES = {KOSHARY: 60, SOUP: 35, WATER: 10}
FLOAT, STOCKED = 500, 20
WALLET, BANK, CUSTOMER = "محفظة المطعم", "بنك مصر", "شركة النور"
TABLES, TAKEAWAY = "فيه ترابيزات", "تيك أواي بس"
PASSWORD = "Browser-e2e-9!"
SCREEN_AND_PAPER, PAPER = "شاشة وورقة", "ورقة من الطابعة"
# No printer here: what would come out of it is kept on the page, and the page is told it came out.
KEEP_THE_PAPER = """window.print = () => { (window.top.papers ??= []).push(document.body.innerText); window.dispatchEvent(new Event('afterprint')); }"""


@dataclass
class Day:
    page: Page
    db: object
    slug: str = ""
    branch: str = ""
    api: httpx.Client | None = None
    invoices: dict[str, str] = field(default_factory=dict)  # by who paid it
    # What the books should say at the end of the day.
    sold: int = 0
    returned: int = 0
    drawer: int = FLOAT
    owed: int = 0
    water: int = STOCKED

    def go(self, path: str) -> None:
        self.page.goto(workspace_url(self.slug, path))

    def button(self, name) -> Locator:
        return self.page.get_by_role("button", name=name).locator("visible=true").first

    def table(self, name: str) -> Locator:
        return self.page.get_by_role("button", name=re.compile(rf"^ترابيزة {name}،"))

    def panel(self, name) -> Locator:
        return self.page.get_by_role("complementary", name=name)


def sign_up(day: Day, size: str) -> None:
    page, tag = day.page, uuid.uuid4().hex[:8]
    page.goto(f"{WEBSITE}/signup")
    page.locator("#reg-fullname").fill("صاحب المطعم")
    page.locator("#reg-username").fill(f"e2e_rest_{tag}")
    page.locator("#reg-email").fill(f"e2e-rest-{tag}@example.com")
    page.locator("#reg-phone").fill("01001234567")
    page.locator("#reg-password").fill(PASSWORD)
    page.locator("button[type=submit]").click()
    page.get_by_role("button", name=re.compile("مطاعم، كافيهات")).first.click()
    page.get_by_role("button", name="التالي ←").click()
    page.get_by_placeholder(re.compile("مجمع الوادي التجاري")).fill(f"مطعم {tag}")
    expect(page.get_by_role("radio", name=TABLES)).to_be_checked()
    page.get_by_role("radio", name=size).check()
    expect(page.get_by_role("radio", name=re.compile("ابدأ فاضي"))).to_be_checked()
    page.get_by_role("button", name="التالي ←").click()
    page.get_by_role("button", name="التالي ←").click()
    page.get_by_role("button", name=re.compile("أنشئ مساحة عملي الآن")).click()
    page.wait_for_url(f"{OWNER}/**", timeout=90_000)
    page.get_by_role("button", name="افتح النظام").first.click()
    page.wait_for_url(re.compile(r"/c/[a-z0-9-]+"), timeout=60_000)
    expect(page.locator("aside").first).to_contain_text(f"مطعم {tag}", timeout=60_000)
    day.slug = re.search(r"/c/([a-z0-9-]+)", page.url).group(1)
    r = erp_login(day.slug, f"e2e_rest_{tag}", PASSWORD)
    r.raise_for_status()
    day.api = httpx.Client(base_url=API, headers={"Authorization": f"Bearer {r.json()['access_token']}"}, timeout=30)
    day.branch = day.api.get("/stock/warehouses").json()[0]["id"]


def write_the_menu(day: Day) -> None:
    page = day.page
    day.go("/restaurant/setup/menu")
    for dish, price in PRICES.items():
        page.get_by_label("الصنف").fill(dish)
        page.get_by_label("السعر").first.fill(str(price))
        page.get_by_label("القسم").first.fill("مشروبات" if dish == WATER else "أطباق")
        day.button("ضيف").click()
        expect(page.get_by_role("button", name=re.compile(rf"^{dish}"))).to_be_visible()
    page.get_by_role("button", name=re.compile(rf"^{WATER}")).click()
    page.get_by_role("checkbox", name=re.compile("بيتشترى جاهز")).check()
    day.button("احفظ").click()
    expect(page.get_by_role("button", name=re.compile(rf"^{WATER}.*بيتشترى جاهز"))).to_be_visible()


def lay_the_tables(day: Day) -> None:
    page = day.page
    day.button(re.compile("^اللي بعده: الترابيزات")).click()
    page.get_by_role("textbox", name="عدد الترابيزات").fill("5")
    day.button(re.compile("^اعمل 5")).click()
    expect(day.table("5")).to_be_visible()


def tell_the_kitchen(day: Day, how: str) -> Page:
    """How the kitchen gets its orders, and the page beside its printer: a paper to try, then left open."""
    page = day.page
    day.button(re.compile("^اللي بعده: أماكن التجهيز")).click()
    page.get_by_role("radio", name=re.compile(how)).check()
    day.button("احفظ").click()
    expect(page.get_by_text("افتح الصفحة دي على الجهاز الموصول بالطابعة")).to_be_visible()
    printer = page.context.new_page()
    printer.add_init_script(KEEP_THE_PAPER)
    printer.goto(workspace_url(day.slug, "/print"))
    printer.get_by_role("button", name="اطبع ورقة تجربة").click()
    came_out(printer)
    printer.get_by_role("button", name="أيوه، طلعت").click()
    expect(printer.get_by_text("الورق بيطلع من الجهاز ده")).to_be_visible()
    return printer


def came_out(printer: Page, *words: str) -> None:
    """One paper with all of these on it."""
    printer.wait_for_function("words => (window.papers ?? []).some((paper) => words.every((w) => paper.includes(w)))", arg=list(words), timeout=30_000)


def stock_and_accounts(day: Day) -> None:
    """The water bought, a wallet and a bank account: other modules' screens, with tests of their own."""
    water = next(p for p in day.api.get("/products", params={"search": WATER}).json()["items"] if p["name"] == WATER)
    day.api.post("/stock/movements", json={"product_id": water["id"], "warehouse_id": day.branch, "qty": STOCKED,
                                           "movement_type": "opening_stock", "unit_cost": 5}).raise_for_status()
    day.api.post("/wallets", json={"name": WALLET, "type": "vodafone_cash", "phone": "01001234567"}).raise_for_status()
    day.api.post("/safes", json={"name": BANK, "safe_type": "bank"}).raise_for_status()


def open_the_shift(day: Day) -> None:
    day.go("/shifts")
    day.page.locator("#open-amount").fill(str(FLOAT))
    day.button("فتح الوردية").click()
    expect(day.page.get_by_text("وردية مفتوحة", exact=True).first).to_be_visible()


def order(day: Day, table: str, dishes: dict[str, int], people: int | None = None) -> None:
    page = day.page
    if not page.url.endswith("/restaurant/tables"):
        day.go("/restaurant/tables")
    day.table(table).click()
    if people:
        page.get_by_role("radio", name=str(people), exact=True).click()
    day.button(re.compile("^(افتح الطلب|ضيف للطلب)$")).click()
    put(day, dishes)
    day.button("ابعت للمطبخ").click()
    page.wait_for_url(re.compile("/restaurant/tables$"))


def put(day: Day, dishes: dict[str, int]) -> None:
    find = day.page.get_by_placeholder("دوّر على صنف")
    for dish, many in dishes.items():
        find.fill(dish)
        for _ in range(many):
            day.page.locator("main li button").filter(has_text=dish).locator("visible=true").first.click()
    find.fill("")
    day.water -= dishes.get(WATER, 0)


def ticket(kitchen: Page, title: str) -> Locator:
    return kitchen.get_by_role("article").filter(has_text=title)


def cooked(kitchen: Page, title: str) -> None:
    done = kitchen.get_by_role("button", name=re.compile(rf"^{title}.* جاهز$"))
    expect(done.first).to_be_visible(timeout=30_000)
    while done.count():
        left = done.count()
        done.first.click()
        expect(done).to_have_count(left - 1, timeout=30_000)


def discount(day: Day, value: int, percent: bool = False) -> None:
    page = day.page
    day.button("خصم على الحساب كله").click()
    box = page.locator("[data-discount-open]").locator("visible=true")
    if percent:
        box.get_by_role("button", name="%").click()
    box.locator("input").fill(str(value))
    box.get_by_role("button", name="تمام").click()
    expect(page.get_by_text("قبل الخصم").locator("visible=true").first).to_be_visible(timeout=30_000)


def taken(day: Day, who: str, total: int, way: str) -> None:
    """The money is in: what the panel says, and the invoice it became."""
    said = day.page.get_by_role("status").filter(has_text="اتدفع")
    expect(said).to_be_visible(timeout=30_000)
    day.invoices[who] = said.locator("bdi").first.inner_text()
    sale = next(s for s in day.api.get("/sales").json() if s["invoice_number"] == day.invoices[who])
    assert float(sale["net_total"]) == total
    day.sold += total
    day.drawer += {"cash": total, "split": 20}.get(way, 0)
    day.owed += total if way == "credit" else 0
    day.button("تمام").click()


def pay(day: Day, who: str, total: int, way: str, percent_off: int = 0) -> None:
    page = day.page
    day.button(re.compile(rf"^ادفع\s*{total}")).click()
    if percent_off:
        discount(day, percent_off, percent=True)
        total -= total * percent_off // 100
    if way == "cash":
        page.get_by_label("استلمت").fill("250")
        expect(page.get_by_text("الباقي للعميل")).to_be_visible()
        day.button("تم الدفع").click()
    elif way == "split":
        day.button("قسّم الدفع").click()
        page.get_by_label("كاش", exact=True).fill("20")
        day.button(BANK).click()
        day.button("تم الدفع").click()
    elif way == "credit":
        page.get_by_role("radio", name="آجل").click()
        day.button("ضيف عميل جديد").click()
        page.get_by_label("الاسم", exact=True).fill(CUSTOMER)
        day.button("ضيفه واختاره").click()
        day.button("سجّل على الحساب").click()
    else:
        page.get_by_role("radio", name={"wallet": "محفظة", "bank": "بنك"}[way]).click()
        day.button("التحويل وصل").click()
    taken(day, who, total, way)


def pay_table(day: Day, table: str, total: int, way: str, off: int = 0) -> None:
    if not day.page.url.endswith("/restaurant/tables"):
        day.go("/restaurant/tables")
    day.table(table).click()
    if off:
        discount(day, off)
    pay(day, table, total - off, way)


def first_table(day: Day, kitchen: Page, printer: Page) -> None:
    """Two koshary, a soup and two waters; one koshary more; the soup is cancelled: 200."""
    page = day.page
    order(day, "1", {KOSHARY: 2, SOUP: 1, WATER: 2}, people=3)
    first = ticket(kitchen, "ترابيزة 1")
    expect(first).to_have_count(1, timeout=30_000)
    expect(first).to_contain_text(SOUP)
    came_out(printer, "ترابيزة 1", KOSHARY, SOUP)
    order(day, "1", {KOSHARY: 1})
    expect(ticket(kitchen, "زيادة على الطلب")).to_have_count(1, timeout=30_000)
    came_out(printer, "زيادة على الطلب", "ترابيزة 1", KOSHARY)
    day.table("1").click()
    page.get_by_role("button", name=f"إلغاء {SOUP}").click()
    page.get_by_role("dialog").get_by_placeholder("أو اكتب السبب").fill("الزبون غيّر رأيه")
    page.get_by_role("dialog").get_by_role("button", name="الغيه").click()
    expect(page.get_by_role("dialog")).to_be_hidden()
    expect(first.filter(has_text="اتلغى")).to_have_count(1, timeout=30_000)
    came_out(printer, "إلغاء", "ترابيزة 1", SOUP)
    cooked(kitchen, "ترابيزة 1")


def serve_and_pay(day: Day) -> None:
    day.table("1").click()
    day.button("الأكل وصلهم").click()
    day.button("اطبع الحساب").click()
    expect(day.table("1")).to_have_accessible_name(re.compile("عايزين الحساب"), timeout=30_000)
    pay_table(day, "1", 200, "cash")
    expect(day.table("1")).to_have_accessible_name(re.compile("فاضية"))


def other_tables(day: Day, kitchen: Page) -> None:
    for table, dishes, total, way, off in (("2", {KOSHARY: 1}, 60, "wallet", 10), ("3", {KOSHARY: 1, SOUP: 1}, 95, "bank", 0),
                                           ("4", {KOSHARY: 1}, 60, "credit", 0), ("5", {KOSHARY: 1}, 60, "split", 0)):
        order(day, table, dishes)
        cooked(kitchen, f"ترابيزة {table}")
        day.table(table).click()
        day.button("الأكل وصلهم").click()
        pay_table(day, table, total, way, off)


def split_table(day: Day, kitchen: Page) -> None:
    """Two pay one bill, half each: one invoice of 155. Then one koshary comes back, whole, out of the drawer."""
    page = day.page
    order(day, "2", {KOSHARY: 2, SOUP: 1})
    cooked(kitchen, "ترابيزة 2")
    day.table("2").click()
    day.button("الأكل وصلهم").click()
    day.table("2").click()
    day.button("قسّم الحساب").click()
    day.button(re.compile(r"^الأول يدفع\s*77")).click()
    day.button(re.compile("^تم الدفع")).click()
    day.button("اللي بعده").click()
    expect(day.table("2")).to_have_accessible_name(re.compile("باقي 78، اتدفع 77"))
    day.button(re.compile(r"^الأخير يدفع\s*78")).click()
    day.button(re.compile("^تم الدفع")).click()
    taken(day, "split", 155, "cash")
    expect(day.table("2")).to_have_accessible_name(re.compile("فاضية"))

    start_return(day, "split", KOSHARY)
    where = page.get_by_role("dialog", name="المرتجع يطلع منين؟")
    where.get_by_label("المكان اللي هتطلع منه").select_option("drawer")
    where.get_by_role("button", name="تسجيل المرتجع").click()
    returned(day, 60)


def takeaway(day: Day, kitchen: Page | None, printer: Page, who: str, dishes: dict[str, int], total: int, way: str, percent_off: int = 0) -> None:
    """Paid as it is ordered, made, called out and handed over. On paper alone nobody presses «جاهز»."""
    page = day.page
    day.go("/dashboard")
    start = page.get_by_role("main").get_by_role("link", name=re.compile("^(الصالة والطلبات|طلب تيك أواي)")).first
    in_hall = "الصالة" in start.inner_text()
    start.click()
    if in_hall:
        page.get_by_role("tab", name=re.compile("تيك أواي")).click()
        day.button("طلب تيك أواي").click()
    put(day, dishes)
    page.get_by_label("الاسم أو الموبايل (اختياري)").locator("visible=true").first.fill(who)
    pay(day, who, total, way, percent_off)
    came_out(printer, who, KOSHARY)
    if kitchen:
        expect(ticket(kitchen, who)).to_have_count(1, timeout=30_000)
        ticket(kitchen, who).get_by_role("button", name=re.compile("جاهز$")).click()
    day.go("/restaurant/tables")
    if in_hall:
        page.get_by_role("tab", name=re.compile("تيك أواي")).click()
    page.get_by_role("button", name=re.compile(who)).first.click()
    day.button("اتسلّم").click()
    expect(page.get_by_role("button", name=re.compile(who))).to_have_count(0)


def start_return(day: Day, who: str, *dishes: str) -> None:
    page = day.page
    day.go("/sales")
    page.get_by_text(day.invoices[who]).locator("visible=true").first.click()
    for dish in dishes:
        page.get_by_label(re.compile(rf"^كمية مرتجع {dish}")).first.fill("1")
    day.button("تنفيذ المرتجع الجزئي").click()
    day.button("تسجيل المرتجع").click()


def returned(day: Day, amount: int) -> None:
    expect(day.page.get_by_role("heading", name=re.compile("تم تسجيل المرتجع"))).to_be_visible(timeout=30_000)
    day.returned += amount
    day.drawer -= amount


def give_back(day: Day, who: str) -> None:
    """One koshary and one water come back: 70 out of the drawer, the water onto its shelf."""
    start_return(day, who, KOSHARY, WATER)
    returned(day, 70)
    day.water += 1


def close_the_shift(day: Day) -> None:
    page = day.page
    day.go("/shifts")
    shift = day.api.get("/shifts").json()[0]["id"]
    summary = day.api.get(f"/shifts/{shift}/summary").json()
    assert float(summary["expected_balance"]) == day.drawer, summary
    page.get_by_role("button", name="إغلاق الوردية").click()
    page.locator("#close-counted").fill(str(day.drawer))
    page.get_by_role("dialog").get_by_role("button", name="إغلاق الوردية").click()
    expect(page.get_by_text("لا توجد وردية مفتوحة لك في هذا الفرع")).to_be_visible(timeout=30_000)
    closed = day.api.get("/shifts").json()[0]
    assert closed["id"] == shift and closed["status"] == "closed" and float(closed["difference"]) == 0, closed


def the_books_agree(day: Day) -> None:
    summary = day.api.get("/sales/summary").json()
    assert float(summary["returns_total"]) == day.returned, summary
    assert float(summary["net_sales"]) == day.sold - day.returned, summary
    assert float(summary["outstanding"]) == day.owed, summary
    water = next(p for p in day.api.get("/products", params={"search": WATER}).json()["items"] if p["name"] == WATER)
    held = day.db.one("SELECT sum(qty) FROM stock_balances WHERE product_id = %s", (water["id"],))[0]
    assert float(held) == day.water
    owes = next(c for c in day.api.get("/customers").json() if c["name"] == CUSTOMER)
    assert float(owes["balance"]) == day.owed, owes
    report = day.api.get("/admin/overview").json()["summary"]
    assert (float(report["total_revenue"]), float(report["total_customer_debt"])) == (day.sold - day.returned, day.owed), report


def set_up(page: Page, db, size: str, kitchen: str) -> tuple[Day, Page]:
    """From sign-up to an open shift, with the kitchen's printer beside it."""
    page.set_viewport_size({"width": 1366, "height": 768})
    day = Day(page, db)
    sign_up(day, size)
    write_the_menu(day)
    if size == TABLES:
        lay_the_tables(day)
    printer = tell_the_kitchen(day, kitchen)
    stock_and_accounts(day)
    open_the_shift(day)
    return day, printer


def test_a_restaurant_with_tables_opens_and_works_a_whole_day(page: Page, db, created):
    day, printer = set_up(page, db, TABLES, SCREEN_AND_PAPER)
    kitchen = page.context.new_page()
    kitchen.goto(workspace_url(day.slug, "/restaurant/kitchen"))
    first_table(day, kitchen, printer)
    serve_and_pay(day)
    other_tables(day, kitchen)
    split_table(day, kitchen)
    takeaway(day, kitchen, printer, "أم كريم", {KOSHARY: 1, WATER: 1}, 70, "cash")
    give_back(day, "1")
    close_the_shift(day)
    the_books_agree(day)


def test_a_takeaway_only_restaurant_opens_and_works_a_whole_day(page: Page, db, created):
    day, printer = set_up(page, db, TAKEAWAY, PAPER)
    for who, dishes, total, way, percent_off in (("أم كريم", {KOSHARY: 2, WATER: 2}, 140, "cash", 0), ("سامي", {KOSHARY: 1}, 60, "wallet", 10),
                                                 ("منى", {KOSHARY: 1, SOUP: 1}, 95, "bank", 0), ("هدى", {KOSHARY: 1}, 60, "credit", 0),
                                                 ("علي", {KOSHARY: 1}, 60, "split", 0)):
        takeaway(day, None, printer, who, dishes, total, way, percent_off)
    give_back(day, "أم كريم")
    close_the_shift(day)
    the_books_agree(day)
