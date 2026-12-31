"""The new till at a counter (/pos/new): scans and names become lines, the money is taken beside them without a
dialog, and no scan and no sale is lost on the way."""
import re
import uuid

import pytest
from conftest import answered, erp_sign_in, workspace_url
from playwright.sync_api import Page, Route, expect
from test_till_offline import shop  # noqa: F401  (a fixture)
from test_till_scanning import _scan

BOX, CASH, PAY = "امسح أو ابحث", "استلمت", re.compile("تم الدفع")


def _barcode() -> str:
    """As printed on goods: its last digit checks the others."""
    d = f"62{uuid.uuid4().int % 10**10:010d}"
    return d + str(-sum(int(x) * (3 if i % 2 else 1) for i, x in enumerate(d)) % 10)


@pytest.fixture
def goods(shop) -> dict[str, str]:  # noqa: F811
    """Names by barcode, at 45.00, 80.00 and 12.50."""
    branch, out = shop["api"].get("/stock/warehouses").json()[0]["id"], {}
    for name, price in (("أرز", "45.00"), ("زيت", "80.00"), ("سكر", "12.50")):
        code, name = _barcode(), f"{name} {uuid.uuid4().hex[:5]}"
        made = shop["api"].post("/products", json={"name": name, "unit": "قطعة", "retail_price": price, "barcode": code})
        made.raise_for_status()
        shop["api"].post("/stock/movements", json={"product_id": made.json()["id"], "warehouse_id": branch, "qty": 500,
                                                   "movement_type": "opening_stock", "unit_cost": 5}).raise_for_status()
        out[code] = name
    return out


@pytest.fixture
def till(page: Page, shop, goods) -> Page:  # noqa: F811
    page.set_viewport_size({"width": 1366, "height": 768})
    assert erp_sign_in(page, shop).ok
    with answered(page, "/api/pos/offline"):  # the catalogue, for a lost connection
        page.goto(workspace_url(shop["slug"], "/pos/new"))
    expect(page.get_by_text(re.compile("الوردية من"))).to_be_visible()
    return page


def _lines(page: Page):
    return page.get_by_role("list", name="الفاتورة").get_by_role("listitem")


def _quantity(page: Page, name: str):
    return page.get_by_label(f"كمية {name}")


def _last_sale(shop: dict) -> dict:
    sale = shop["api"].get("/sales").json()[0]
    return shop["api"].get(f"/sales/{sale['id']}").json()


def test_scans_are_taken_whole_wherever_the_cursor_is(till: Page, goods):
    rice, oil, sugar = goods
    _scan(till, rice)
    expect(_quantity(till, goods[rice])).to_have_value("1")
    waits = [(60,), (150, 60, 90), (70, 140, 110, 80, 60), (2400,), ()]
    places = [lambda: till.get_by_label(BOX).focus(), lambda: till.get_by_role("radio", name="محفظة").focus(),
              lambda: till.get_by_role("button", name="المزيد").focus()]
    for place in places:
        for slow in waits:
            place()
            _scan(till, oil, slow)
    expect(_quantity(till, goods[oil])).to_have_value(str(len(places) * len(waits)))
    expect(_lines(till)).to_have_count(2)

    # Over cash that was being typed: the amount stays, and so does the scan.
    till.get_by_label(CASH).click()
    till.keyboard.type("2000", delay=60)
    _scan(till, sugar, (120, 60))
    expect(_quantity(till, goods[sugar])).to_have_value("1")
    expect(till.get_by_label(CASH)).to_have_value("2000")
    expect(till.get_by_label(BOX)).to_be_focused()


def test_a_sale_with_change_by_the_keyboard_alone(till: Page, shop, goods):  # noqa: F811
    rice, oil, sugar = goods
    _scan(till, rice)
    _scan(till, f"2*{sugar}")
    # A name: the first product found, even when Enter comes before the list does.
    till.get_by_label(BOX).fill(goods[oil])
    till.keyboard.press("Enter")
    expect(_quantity(till, goods[oil])).to_have_value("1")
    expect(_quantity(till, goods[sugar])).to_have_value("2")
    till.keyboard.press("Enter")
    expect(till.get_by_label(CASH)).to_be_focused()
    till.keyboard.type("200,5")
    expect(till.get_by_text("الباقي للعميل").locator("..")).to_contain_text("50.50")
    till.keyboard.press("F2")
    expect(till.get_by_text("ادّي العميل").locator("..")).to_contain_text("50.50", timeout=30_000)
    sale = _last_sale(shop)
    assert (float(sale["net_total"]), float(sale["paid_amount"]), len(sale["items"])) == (150, 150, 3)
    _scan(till, rice)  # the next customer
    expect(_lines(till)).to_have_count(1)
    expect(till.get_by_text("ادّي العميل")).to_be_hidden()
    expect(till.get_by_label(CASH)).to_have_value("")


def test_paying_waits_for_the_scan_before_it(till: Page, shop, goods):  # noqa: F811
    held: list[Route] = []
    rice, oil, _ = goods
    till.route(f"**/pos/scan/{oil}**", lambda route: held.append(route))
    before = shop["sold"]()
    _scan(till, rice)
    expect(_quantity(till, goods[rice])).to_have_value("1")
    _scan(till, oil)
    till.keyboard.press("F2")
    till.keyboard.press("F2")
    till.wait_for_timeout(400)
    expect(_lines(till)).to_have_count(1)
    assert shop["sold"]() == before
    held.pop().continue_()
    expect(till.get_by_text(re.compile("اتباعت"))).to_be_visible(timeout=30_000)
    assert float(_last_sale(shop)["net_total"]) == 125


def test_a_code_nothing_has_stays_until_it_is_read(till: Page, goods):
    unknown = _barcode()
    _scan(till, unknown)
    missed = till.get_by_role("alert").filter(has_text=unknown)
    expect(missed).to_be_visible()
    _scan(till, next(iter(goods)))
    expect(_lines(till)).to_have_count(1)
    expect(missed).to_be_visible()
    till.get_by_role("button", name=f"شيل {unknown} من هنا").click()
    expect(missed).to_be_hidden()


def test_the_open_sale_is_the_same_on_any_screen_and_after_a_reload(till: Page, shop, goods):  # noqa: F811
    rice, oil, _ = goods
    _scan(till, rice)
    _scan(till, oil)
    expect(_lines(till)).to_have_count(2)
    till.reload()
    expect(_lines(till)).to_have_count(2, timeout=30_000)
    till.set_viewport_size({"width": 390, "height": 844})
    expect(till.get_by_role("button", name=re.compile("^ادفع"))).to_contain_text("125.00")
    till.set_viewport_size({"width": 800, "height": 1100})
    expect(_lines(till)).to_have_count(2)
    expect(till.get_by_role("button", name="شيل الصنف المختار")).to_be_visible()
    till.goto(workspace_url(shop["slug"], "/pos"))  # today's till
    expect(till.get_by_text("125.00").filter(visible=True).first).to_be_visible()
    till.set_viewport_size({"width": 1366, "height": 768})
    till.goto(workspace_url(shop["slug"], "/pos/new"))
    expect(_lines(till)).to_have_count(2, timeout=30_000)


def test_a_sale_is_kept_offline_and_a_lost_answer_sells_once(till: Page, shop, goods):  # noqa: F811
    rice = next(iter(goods))

    def count() -> int:
        return len(shop["api"].get("/sales", params={"product_search": goods[rice]}).json())

    till.context.set_offline(True)
    _scan(till, rice)
    expect(_lines(till)).to_have_count(1)
    till.keyboard.press("F2")
    expect(till.get_by_text(re.compile("رقمها يظهر لما النت يرجع"))).to_be_visible(timeout=30_000)
    assert count() == 0
    till.context.set_offline(False)
    for _ in range(60):
        if count():
            break
        till.wait_for_timeout(500)
    assert count() == 1

    def lose_the_answer(route: Route) -> None:
        assert route.fetch().ok
        route.abort()

    till.route("**/api/sales", lose_the_answer, times=1)
    _scan(till, rice)
    expect(_lines(till)).to_have_count(1)
    till.keyboard.press("F2")
    expect(_lines(till)).to_have_count(0, timeout=30_000)
    till.wait_for_timeout(8000)
    assert count() == 2


def test_a_held_bill_comes_back_with_its_customer_and_the_open_one_is_held(till: Page, shop, goods):  # noqa: F811
    name = f"عميل {uuid.uuid4().hex[:6]}"
    shop["api"].post("/customers", json={"name": name}).raise_for_status()
    till.reload()
    expect(till.get_by_text(re.compile("الوردية من"))).to_be_visible()
    rice, oil, _ = goods
    _scan(till, rice)
    expect(_lines(till)).to_have_count(1)
    till.keyboard.press("F3")
    till.get_by_role("button", name=re.compile(name)).click()
    expect(till.get_by_text(name)).to_be_visible()
    till.keyboard.press("F4")
    expect(_lines(till)).to_have_count(0)
    _scan(till, oil)
    expect(_lines(till)).to_have_count(1)
    expect(till.get_by_text(name)).to_be_hidden()
    till.keyboard.press("F4")
    till.get_by_role("button", name=re.compile(goods[rice])).click()
    expect(_quantity(till, goods[rice])).to_have_value("1")
    expect(till.get_by_text(name)).to_be_visible()
    expect(till.get_by_role("radio", name="آجل")).to_be_checked()  # as he left it: cash nobody handed over isn't recorded
    expect(till.get_by_role("button", name="سجّل على الحساب")).to_be_visible()


def test_a_customer_the_shop_hasnt_got_is_added_while_paying_and_only_once(till: Page, shop, goods):  # noqa: F811
    rice, oil, _ = goods
    name, phone = f"عم محمد {uuid.uuid4().hex[:5]}", f"010{uuid.uuid4().int % 10**8:08d}"

    def account(typed: str) -> None:
        till.keyboard.press("F3")
        till.get_by_label("اسم العميل أو رقمه").fill(typed)
        till.get_by_role("button", name=re.compile("ضيف عميل جديد")).click()

    _scan(till, rice)
    expect(_lines(till)).to_have_count(1)
    account(name)
    expect(till.get_by_label("الاسم", exact=True)).to_have_value(name)
    till.get_by_label("رقم التليفون (لو معاك)").fill(phone)
    till.keyboard.press("Enter")
    expect(till.get_by_text(name)).to_be_visible()  # chosen at once
    till.get_by_role("button", name="سجّل على الحساب").click()
    expect(till.get_by_text(re.compile("اتباعت")).first).to_be_visible(timeout=30_000)

    # Under another name with the same number, written another way: he is offered, and there is still one of him.
    _scan(till, oil)
    expect(_lines(till)).to_have_count(1)
    account(f"+2{phone}")
    till.get_by_label("الاسم", exact=True).fill("محمد")
    till.keyboard.press("Enter")
    expect(till.get_by_text("الرقم ده متسجّل عندك. اختاره:")).to_be_visible()
    till.get_by_role("button", name=re.compile(name)).click()
    till.get_by_role("button", name="سجّل على الحساب").click()
    expect(till.get_by_text(re.compile("اتباعت")).first).to_be_visible(timeout=30_000)
    one, = shop["api"].get("/customers", params={"search": phone}).json()
    assert (one["name"], one["phone"], float(one["balance"])) == (name, phone, 125.0)
