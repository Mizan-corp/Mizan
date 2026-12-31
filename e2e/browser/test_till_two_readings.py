"""«1,500» of what is weighed: a kilo and a half, or fifteen hundred? It was sold and received as 1500 without a word
(28 Dec 2026). It is asked, with both to tap."""
import uuid
from decimal import Decimal

import pytest
from conftest import erp_sign_in, workspace_url
from playwright.sync_api import Page, expect
from test_till_credit import Till
from test_till_offline import shop  # noqa: F401  (a fixture)

NAME = "جبنة بيضا"


@pytest.fixture
def cheese(shop) -> dict:  # noqa: F811
    api, barcode = shop["api"], f"62{uuid.uuid4().int % 10**11:011d}"
    branch = api.get("/stock/warehouses").json()[0]["id"]
    made = api.post("/products", json={"name": NAME, "unit": "كجم", "retail_price": "120.00", "barcode": barcode})
    made.raise_for_status()
    api.post("/stock/movements", json={"product_id": made.json()["id"], "warehouse_id": branch, "qty": 5000,
                                       "movement_type": "opening_stock", "unit_cost": 80}).raise_for_status()
    return {"id": made.json()["id"], "barcode": barcode, "branch": branch}


def test_the_till_asks_and_the_sale_waits(page: Page, shop, cheese):  # noqa: F811
    till = Till(page, shop)
    box, quantity = page.get_by_label("بحث أو باركود"), page.get_by_label(f"كمية {NAME}")
    half, thousands = page.get_by_role("button", name="1.5 كجم"), page.get_by_role("button", name="1500 كجم")

    # Before the code: nothing is added until it is answered.
    box.fill(f"1,500*{cheese['barcode']}")
    box.press("Enter")
    expect(thousands).to_be_visible()
    expect(quantity).to_have_count(0)
    half.click()
    expect(quantity).to_have_value("1.5")
    expect(half).to_have_count(0)

    # In the line: it stays as it was typed, and paying waits for it.
    quantity.fill("2,250")
    page.keyboard.press("F2")
    expect(page.get_by_role("button", name="2.25 كجم")).to_be_visible()
    expect(quantity).to_have_value("2,250")
    plus, minus = (page.get_by_role("button", name=name).bounding_box() for name in ("زيادة الكمية", "تقليل الكمية"))
    assert plus["y"] == minus["y"]  # the question is under the box, not between its buttons
    expect(till.pay).to_be_hidden()
    page.get_by_role("button", name="2.25 كجم").click()
    expect(quantity).to_have_value("2.25")

    page.keyboard.press("F2")
    expect(till.pay).to_be_visible()
    till.confirm.click()
    page.get_by_role("button", name="فاتورة جديدة").click()
    assert Decimal(shop["api"].get("/sales", params={"product_search": NAME}).json()[0]["net_total"]) == 270


def test_receiving_asks_the_same(page: Page, shop, cheese):  # noqa: F811
    api = shop["api"]
    supplier = api.post("/suppliers", json={"name": "معمل ألبان الدلتا"})  # without one it is paid in full, from a drawer that is empty here
    supplier.raise_for_status()
    order = api.post("/purchases", json={"warehouse_id": cheese["branch"], "supplier_id": supplier.json()["id"], "items": [{"product_id": cheese["id"], "qty": "2000", "unit_cost": "80"}]})
    order.raise_for_status()
    assert erp_sign_in(page, shop).ok
    page.goto(workspace_url(shop["slug"], f"/purchases/{order.json()['id']}"))
    page.get_by_role("button", name="استلام", exact=True).click()
    arrived = page.get_by_label(f"الكمية المستلمة من {NAME}")
    arrived.fill("1,500")
    save = page.get_by_role("dialog").locator("button[type=submit]")
    expect(save).to_be_disabled()
    page.get_by_role("button", name="1.5 كجم").click()
    expect(arrived).to_have_value("1.5")
    with page.expect_response(lambda r: r.url.endswith("/receive") and r.request.method == "POST") as sent:
        save.click()
    assert sent.value.ok
    assert Decimal(sent.value.request.post_data_json["items"][0]["qty_received"]) == Decimal("1.5")


# Is the number drawn left of its unit? In a cell or a button holding one of each.
NUMBER_ON_THE_LEFT = """(el) => {
  const at = {}, texts = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
  while (texts.nextNode()) for (const m of texts.currentNode.data.matchAll(/[0-9.,]+|كجم|kg/g)) {
    const r = document.createRange();
    r.setStart(texts.currentNode, m.index);
    r.setEnd(texts.currentNode, m.index + m[0].length);
    at[/[0-9]/.test(m[0]) ? "number" : "unit"] = r.getBoundingClientRect().left;
  }
  return at.number < at.unit;
}"""


@pytest.mark.parametrize("lang", ["ar", "en"])
def test_a_number_comes_before_its_unit(page: Page, shop, cheese, lang):  # noqa: F811
    """Read from the right in Arabic and from the left in English."""
    order = shop["api"].post("/purchases", json={"warehouse_id": cheese["branch"], "items": [{"product_id": cheese["id"], "qty": "2000", "unit_cost": "80"}]})
    order.raise_for_status()
    page.add_init_script(f"localStorage.setItem('mizan.locale', '{lang}')")
    assert erp_sign_in(page, shop).ok
    page.goto(workspace_url(shop["slug"], f"/purchases/{order.json()['id']}"))
    unit = "kg" if lang == "en" else "كجم"
    ordered, window = page.get_by_role("cell", name=unit), page.get_by_role("dialog")
    expect(ordered).to_have_count(1)
    assert page.evaluate("document.documentElement.dir") == ("ltr" if lang == "en" else "rtl")
    seen = {"ordered": ordered.evaluate(NUMBER_ON_THE_LEFT)}
    page.get_by_role("button", name="Receive" if lang == "en" else "استلام", exact=True).click()
    window.get_by_label(f"{'Quantity received of' if lang == 'en' else 'الكمية المستلمة من'} {NAME}").fill("1,500")
    seen["left to receive"] = window.get_by_role("cell", name=f"2000 {unit}").evaluate(NUMBER_ON_THE_LEFT)
    for choice in (f"1.5 {unit}", f"1500 {unit}"):
        seen[choice] = window.get_by_role("button", name=choice).evaluate(NUMBER_ON_THE_LEFT)
    assert set(seen.values()) == {lang == "en"}, seen
