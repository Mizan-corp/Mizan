"""The new till on a phone: found, changed and paid for by touch, with no scan lost whatever is open over the sale."""
import re

import pytest
from conftest import erp_sign_in, workspace_url
from playwright.sync_api import Browser, Page, expect
from test_till_counter import BOX, CASH, PAY, _last_sale, _lines, goods  # noqa: F401  (a fixture)
from test_till_offline import shop  # noqa: F401  (a fixture)
from test_till_scanning import _scan


@pytest.fixture
def till(browser: Browser, shop, goods):  # noqa: F811
    context = browser.new_context(viewport={"width": 390, "height": 760}, has_touch=True, is_mobile=True, locale="ar-EG")
    page = context.new_page()
    assert erp_sign_in(page, shop).ok
    with page.expect_response(lambda r: "/api/pos/offline" in r.url and r.ok) as kept:
        page.goto(workspace_url(shop["slug"], "/pos/new"))
    kept.value.finished()
    expect(page.get_by_label(BOX)).to_be_visible()
    page.wait_for_load_state("networkidle")
    yield page
    context.close()


def _type(page: Page, digits: str) -> None:
    """On the till's own keypad."""
    for d in digits:
        page.get_by_role("dialog").get_by_role("button", name=d, exact=True).tap()


def _line(page: Page, name: str):
    return _lines(page).filter(has_text=name).get_by_role("button")


def test_a_sale_by_touch_alone(till: Page, shop, goods):  # noqa: F811
    rice, oil, _ = goods
    till.get_by_label(BOX).tap()
    till.get_by_label(BOX).fill(goods[rice])
    till.get_by_role("option", name=re.compile(goods[rice])).tap()
    expect(till.get_by_label(BOX)).not_to_be_focused()  # the phone's keyboard goes
    till.get_by_label(BOX).tap()
    till.get_by_label(BOX).fill(goods[oil])
    till.get_by_role("option", name=re.compile(goods[oil])).tap()
    expect(_lines(till)).to_have_count(2)

    _line(till, goods[oil]).tap()
    _type(till, "2")
    till.get_by_role("tab", name="الخصم").tap()
    _type(till, "10")
    till.get_by_role("button", name=re.compile("^تمام")).tap()
    expect(_line(till, goods[oil])).to_contain_text("144.00")

    till.get_by_role("button", name=re.compile("^ادفع")).tap()
    till.get_by_label(CASH).tap()
    _type(till, "200")
    expect(till.get_by_text("الباقي للعميل").locator("..")).to_contain_text("11.00")
    # The keypad doesn't move what is under the finger as it goes.
    till.get_by_role("button", name="قسّم الدفع").tap()
    till.get_by_role("button", name="ادفع بطريقة واحدة").tap()
    till.get_by_label(CASH).tap()
    _type(till, "250")
    till.get_by_role("button", name=PAY).tap()
    expect(till.get_by_text("ادّي العميل").locator("..")).to_contain_text("61.00", timeout=30_000)
    sale = _last_sale(shop)
    assert (float(sale["net_total"]), float(sale["paid_amount"]), len(sale["items"])) == (189, 189, 2)
    expect(till.get_by_text("أو امسح أول صنف للعميل اللي بعده.")).to_be_visible()
    till.get_by_role("button", name="بيعة جديدة").tap()
    expect(till.get_by_text("ادّي العميل")).to_have_count(0)
    _scan(till, rice)
    expect(_lines(till)).to_have_count(1)


def test_a_scan_is_added_whatever_is_open_over_the_sale(till: Page, goods):  # noqa: F811
    rice, oil, sugar = goods
    _scan(till, rice)
    expect(_lines(till)).to_have_count(1)
    _line(till, goods[rice]).tap()
    _type(till, "3")
    _scan(till, oil, (120, 60))
    expect(till.get_by_role("dialog").get_by_role("textbox")).to_have_value("3")
    till.get_by_role("button", name=re.compile("^تمام")).tap()
    expect(_lines(till)).to_have_count(2)
    expect(_line(till, goods[rice])).to_contain_text("135.00")

    till.get_by_role("button", name=re.compile("^ادفع")).tap()
    till.get_by_label(CASH).tap()
    _type(till, "500")
    _scan(till, sugar)
    # What was asked for has changed under the money: it is said, and paying waits until it is read.
    expect(till.get_by_text(re.compile("المطلوب كان 215.00 .*وبقى 227.50"))).to_be_visible()
    expect(till.get_by_label(CASH)).to_have_value("500")
    expect(till.get_by_role("button", name=PAY)).to_be_disabled()
    till.get_by_role("alert").get_by_role("button", name="تمام").tap()
    expect(till.get_by_role("button", name=PAY)).to_be_enabled()


def test_a_wrong_quantity_changes_nothing(till: Page, goods):  # noqa: F811
    rice = next(iter(goods))
    _scan(till, rice)
    _line(till, goods[rice]).tap()
    _type(till, "1.5")  # sold by the piece
    till.get_by_role("button", name=re.compile("^تمام")).tap()
    expect(till.get_by_text(re.compile("يُباع بالعدد الصحيح"))).to_be_visible()
    till.get_by_role("dialog").get_by_role("button", name="اقفل").tap()
    expect(till.get_by_role("dialog")).to_be_hidden()
    expect(_line(till, goods[rice])).to_contain_text("45.00")


def test_a_sale_is_held_and_brought_back(till: Page, goods):  # noqa: F811
    rice, oil, _ = goods
    _scan(till, rice)
    expect(_lines(till)).to_have_count(1)
    till.get_by_role("button", name="المزيد").tap()
    till.get_by_role("button", name="علّق الفاتورة").tap()
    expect(_lines(till)).to_have_count(0)
    _scan(till, oil)
    expect(_lines(till)).to_have_count(1)
    till.get_by_role("button", name="المتعلّقة").tap()
    till.get_by_role("dialog").get_by_role("button", name=re.compile(goods[rice])).tap()
    expect(_line(till, goods[rice])).to_be_visible()
    till.get_by_role("button", name="المتعلّقة").tap()
    expect(till.get_by_role("dialog").get_by_role("button", name=re.compile(goods[oil]))).to_be_visible()
