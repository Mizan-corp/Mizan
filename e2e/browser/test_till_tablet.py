"""The new till on an upright tablet: the keypad changes the chosen line at once, and then takes the money."""
import re

import pytest
from conftest import erp_sign_in, workspace_url
from playwright.sync_api import Browser, Page, expect
from test_till_counter import BOX, CASH, PAY, _last_sale, _lines, goods  # noqa: F401  (a fixture)
from test_till_offline import shop  # noqa: F401  (a fixture)
from test_till_scanning import _scan


@pytest.fixture
def till(browser: Browser, shop, goods):  # noqa: F811
    context = browser.new_context(viewport={"width": 820, "height": 1180}, has_touch=True, is_mobile=True, locale="ar-EG")
    page = context.new_page()
    assert erp_sign_in(page, shop).ok
    with page.expect_response(lambda r: "/api/pos/offline" in r.url and r.ok) as kept:
        page.goto(workspace_url(shop["slug"], "/pos/new"))
    kept.value.finished()
    expect(page.get_by_label(BOX)).to_be_visible()
    page.wait_for_load_state("networkidle")
    yield page
    context.close()


def _type(page: Page, keys: str) -> None:
    for k in keys:
        page.get_by_role("button", name=k, exact=True).tap()


def _line(page: Page, name: str):
    return _lines(page).filter(has_text=name).get_by_role("button")


def test_a_sale_with_the_keypad(till: Page, shop, goods):  # noqa: F811
    rice, oil, _ = goods
    _scan(till, rice)
    _scan(till, oil)
    expect(_lines(till)).to_have_count(2)
    _type(till, "12")
    expect(_line(till, goods[oil])).to_contain_text("960.00")
    _scan(till, oil)  # one more: it is typed anew after
    expect(_line(till, goods[oil])).to_contain_text("1,040.00")
    _type(till, "2")
    expect(_line(till, goods[oil])).to_contain_text("160.00")

    till.get_by_role("button", name="ادفع").tap()
    _type(till, "250")  # the cash box, with no need to press it
    expect(till.get_by_text("الباقي للعميل").locator("..")).to_contain_text("45.00")
    till.get_by_role("button", name=PAY).tap()
    expect(till.get_by_text("ادّي العميل").locator("..")).to_contain_text("45.00", timeout=30_000)
    sale = _last_sale(shop)
    assert (float(sale["net_total"]), float(sale["paid_amount"]), len(sale["items"])) == (205, 205, 2)


def test_what_cannot_be_kept_changes_nothing(till: Page, goods):  # noqa: F811
    rice, oil, _ = goods
    _scan(till, rice)
    _scan(till, oil)
    _line(till, goods[rice]).tap()
    _type(till, "3")
    expect(_line(till, goods[rice])).to_contain_text("135.00")
    till.get_by_role("tab", name="الخصم").tap()
    _type(till, "10")
    expect(_line(till, goods[rice])).to_contain_text("121.50")
    _type(till, "0")
    expect(_line(till, goods[rice])).to_contain_text("0.00")  # all of it: his role may
    _type(till, "0")  # 1000%: nothing, not the 100% on the way to it
    expect(till.get_by_text(re.compile("اكتب خصمًا صحيحًا"))).to_be_visible()
    expect(_line(till, goods[rice])).to_contain_text("135.00")
    till.get_by_role("tab", name="الكمية").tap()
    _type(till, "2.5")  # sold by the piece
    expect(till.get_by_text(re.compile("يُباع بالعدد الصحيح"))).to_be_visible()
    expect(_line(till, goods[rice])).to_contain_text("135.00")
    till.get_by_role("button", name="شيل الصنف المختار").tap()
    expect(_lines(till)).to_have_count(1)


def test_every_way_to_pay_is_in_sight_when_the_payment_is_split(till: Page, goods):  # noqa: F811
    till.route("**/api/wallets*", lambda r: r.fulfill(json=[{"id": f"{n}" * 8 + "-0000-4000-8000-" + f"{n}" * 12, "name": f"فودافون كاش الفرع الرئيسي في وسط البلد رقم {n}",
                                                             "number": None, "type": "vodafone_cash", "is_active": True} for n in (1, 2, 3)]))
    till.route("**/api/safes*", lambda r: r.fulfill(json=[{"id": "9" * 8 + "-0000-4000-8000-" + "9" * 12, "name": "بنك مصر", "safe_type": "bank", "is_active": True}]))
    with till.expect_response(lambda r: "/api/pos/offline" in r.url and r.ok) as kept:
        till.reload()
    kept.value.finished()
    till.wait_for_load_state("networkidle")
    _scan(till, next(iter(goods)))
    expect(_lines(till)).to_have_count(1)
    till.get_by_role("button", name="ادفع").tap()
    pay = till.get_by_role("button", name=PAY)
    was = pay.bounding_box()
    till.get_by_role("button", name="قسّم الدفع").tap()
    expect(till.get_by_role("textbox", name=re.compile("فودافون"))).to_have_count(3)
    keypad = till.get_by_role("button", name="1", exact=True).bounding_box()
    for name in ("كاش", "بنك مصر", "شيك"):
        box = till.get_by_role("textbox", name=name, exact=True).bounding_box()
        assert box["y"] + box["height"] <= keypad["y"], name
    assert pay.bounding_box() == was  # the button stays where the finger knows it


def test_a_line_pressed_while_paying_goes_back_to_it(till: Page, goods):  # noqa: F811
    rice, oil, sugar = goods
    _scan(till, rice)
    _scan(till, oil)
    till.get_by_role("button", name="ادفع").tap()
    _type(till, "300")
    _scan(till, sugar, (120, 60))
    expect(_lines(till)).to_have_count(3)
    expect(till.get_by_label(CASH)).to_have_value("300")
    expect(till.get_by_text(re.compile("المطلوب كان 125.00 .*وبقى 137.50"))).to_be_visible()
    _line(till, goods[rice]).tap()
    _type(till, "2")
    expect(_line(till, goods[rice])).to_contain_text("90.00")
    till.get_by_role("button", name="علّق الفاتورة").tap()
    expect(_lines(till)).to_have_count(0)
