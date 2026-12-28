"""A barcode reader at the till, on a computer that can't keep up with it. The bug (28 Dec 2026): a pause of over
50 ms between two keys dropped what came before it, so the server was asked for the end of the code, the box was
cleared, and the cashier was told nothing."""
import time
import uuid
from urllib.parse import unquote

import pytest
from playwright.sync_api import Page, Route, expect
from test_till_offline import _open_till, shop  # noqa: F401  (a fixture)

BOX = "بحث أو باركود"
MISSED = "ما اتضافش: مفيش منتج عليه الباركود ده."
CUT = "الباركود ما اتقراش كله. امسحه تاني."


@pytest.fixture
def goods(shop) -> dict[str, str]:  # noqa: F811
    """Three products: name by barcode."""
    branch = shop["api"].get("/stock/warehouses").json()[0]["id"]
    out = {}
    for name in ("أرز", "سكر", "زيت"):
        code, name = f"62{uuid.uuid4().int % 10**11:011d}", f"{name} {uuid.uuid4().hex[:5]}"
        made = shop["api"].post("/products", json={"name": name, "unit": "قطعة", "retail_price": "10.00", "barcode": code})
        made.raise_for_status()
        shop["api"].post("/stock/movements", json={"product_id": made.json()["id"], "warehouse_id": branch, "qty": 500,
                                                   "movement_type": "opening_stock", "unit_cost": 5}).raise_for_status()
        out[code] = name
    return out


@pytest.fixture
def asked(page: Page, shop) -> list[str]:  # noqa: F811
    """The codes the server is asked for, in order."""
    codes: list[str] = []
    page.on("request", lambda r: codes.append(unquote(r.url.split("/pos/scan/")[1].split("?")[0])) if "/pos/scan/" in r.url else None)
    _open_till(page, shop)
    return codes


def _scan(page: Page, code: str, slow: tuple[int, ...] = ()) -> None:
    """A reader's keys, 5 ms apart; the first of `slow` waits come after the fourth key, one after each."""
    for i, key in enumerate(code):
        page.keyboard.press(key)
        time.sleep(slow[i - 3] / 1000 if 0 <= i - 3 < len(slow) else 0.005)
    page.keyboard.press("Enter")


def _quantity(page: Page, name: str):
    return page.get_by_label(f"كمية {name}")


def test_a_code_is_taken_whole_however_late_its_keys_come(page: Page, goods, asked):
    codes = list(goods)
    waits = [(60,), (150, 60, 90), (70, 140, 110, 80, 60), (2400,), ()]
    # The focus where a cashier leaves it: in the box, on a card just tapped, on the cart's plus.
    places = [lambda: page.get_by_label(BOX).focus(), lambda: page.get_by_role("button", name=goods[codes[0]]).first.focus(),
              lambda: page.get_by_role("button", name="زيادة الكمية").first.focus()]
    _scan(page, codes[0])
    expect(_quantity(page, goods[codes[0]])).to_have_value("1")
    for place in places:
        for slow in waits:
            place()
            _scan(page, codes[1], slow)
    expect(_quantity(page, goods[codes[1]])).to_have_value(str(len(places) * len(waits)))
    assert asked == [codes[0]] + [codes[1]] * len(places) * len(waits)
    expect(_quantity(page, goods[codes[0]])).to_have_value("1")
    expect(page.get_by_role("alert")).to_have_count(0)


def test_scans_in_a_row_are_all_added_while_the_first_is_looked_up(page: Page, goods, asked):
    held: list[Route] = []
    first, second, third = goods
    page.route(f"**/pos/scan/{first}**", lambda route: held.append(route))
    for code in (first, second, third, second, first):
        _scan(page, code)
    expect(_quantity(page, goods[second])).to_have_value("2")
    expect(_quantity(page, goods[third])).to_have_value("1")
    expect(_quantity(page, goods[first])).to_have_count(0)
    page.wait_for_timeout(200)
    assert len(held) == 2 and asked == [first, second, third, second, first]
    for route in held:
        route.continue_()
    expect(_quantity(page, goods[first])).to_have_value("2")


def test_paying_waits_for_the_scans_before_it(page: Page, goods, asked):
    """F2 right behind the last scan took the money without it, and put it in the next customer's cart."""
    held: list[Route] = []
    first, second, third = goods
    for code in (second, third):
        page.route(f"**/pos/scan/{code}**", lambda route: held.append(route))
    pay = page.get_by_role("dialog", name="إتمام الدفع والمحاسبة")
    _scan(page, first)
    expect(_quantity(page, goods[first])).to_have_value("1")
    _scan(page, second)
    page.keyboard.press("F2")
    page.keyboard.press("F2")
    page.wait_for_timeout(300)
    expect(pay).to_be_hidden()
    held.pop().continue_()
    expect(pay).to_be_visible()
    expect(pay.get_by_placeholder("0.00").first).to_have_value("20.00")
    page.keyboard.press("Escape")
    expect(pay).to_be_hidden()

    # Holding the bill waits too: the product stays with its own customer.
    page.get_by_label(BOX).focus()
    _scan(page, third)
    page.keyboard.press("F4")
    page.wait_for_timeout(300)
    expect(_quantity(page, goods[first])).to_have_count(1)
    held.pop().continue_()
    expect(page.get_by_role("button", name="حذف الصنف")).to_have_count(0)
    page.keyboard.press("F4")
    expect(page.get_by_role("dialog", name="الفواتير المعلقة")).to_contain_text("3 أصناف")


def test_nothing_lands_in_a_cart_that_was_cleared(page: Page, goods, asked):
    held: list[Route] = []
    first, second, _ = goods
    page.route(f"**/pos/scan/{second}**", lambda route: held.append(route))
    _scan(page, first)
    expect(_quantity(page, goods[first])).to_have_value("1")
    _scan(page, second)
    page.keyboard.press("F9")
    page.get_by_role("dialog", name="تفريغ الفاتورة").get_by_role("button", name="تفريغ السلة").click()
    in_cart = page.get_by_role("button", name="حذف الصنف")
    expect(in_cart).to_have_count(0)
    with page.expect_response(lambda r: f"/pos/scan/{second}" in r.url):
        held.pop().continue_()
    page.wait_for_timeout(500)
    expect(in_cart).to_have_count(0)
    page.get_by_label(BOX).focus()
    _scan(page, first)
    expect(_quantity(page, goods[first])).to_have_value("1")
    expect(in_cart).to_have_count(1)


def test_a_code_no_product_has_stays_on_screen_until_it_is_read(page: Page, goods, asked):
    code, name = next(iter(goods.items()))
    unknown = ["6299999000014", "SKU-404"]
    for missing in unknown:
        _scan(page, missing)
    _scan(page, code)  # the next one works at once, and doesn't hide them
    expect(_quantity(page, name)).to_have_value("1")
    said = page.get_by_role("listitem").filter(has_text=MISSED)
    expect(said).to_have_count(2)
    for missing in unknown:
        expect(said.filter(has_text=missing)).to_be_visible()
        page.get_by_role("button", name=f"شيل {missing} من هنا").click()
    expect(said).to_have_count(0)
    assert asked == [*unknown, code]

    # A name typed in the search and Enter isn't a scan: it stays, with what it found.
    page.get_by_label(BOX).fill("سكر")
    page.keyboard.press("Enter")
    expect(page.get_by_label(BOX)).to_have_value("سكر")
    expect(said).to_have_count(0)


def test_a_code_no_product_has_with_a_long_pause_in_it_is_to_be_scanned_again(page: Page, goods, asked):
    code, name = next(iter(goods.items()))
    _scan(page, code[2:], (1500,))  # its first two digits never came
    said = page.get_by_role("listitem").filter(has_text=CUT)
    expect(said).to_contain_text(code[2:])
    expect(_quantity(page, name)).to_have_count(0)
    _scan(page, code)
    expect(_quantity(page, name)).to_have_value("1")
    expect(said).to_have_count(0)
    assert asked == [code[2:], code]


def test_a_code_scanned_in_a_quantity_is_a_product(page: Page, goods, asked):
    first, second, _ = goods
    _scan(page, first)
    quantity = _quantity(page, goods[first])
    quantity.click()
    _scan(page, second, (120, 80))
    expect(_quantity(page, goods[second])).to_have_value("1")
    expect(quantity).to_have_value("1")
    quantity.click()
    _scan(page, "12")
    expect(quantity).to_have_value("12")
    assert asked == [first, second]

    # With the cursor behind the number that is there, too.
    quantity.focus()
    page.keyboard.press("End")
    _scan(page, second)
    expect(_quantity(page, goods[second])).to_have_value("2")
    expect(quantity).to_have_value("12")
