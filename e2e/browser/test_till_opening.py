"""The net goes as the till opens, and the cashier scans at once. The bug (1 Jan 2027): the branch was still being read, so its products were
looked for under no branch, and the till said they were never kept on a device that has them."""
import uuid

import pytest
from conftest import answered, erp_sign_in, workspace_url
from playwright.sync_api import Page, expect
from playwright.sync_api import TimeoutError as PlaywrightTimeout
from test_till_offline import shop  # noqa: F401  (a fixture)

# The device's store answers a second and a half late: on a quick machine the branch is there before any scan.
SLOW_STORE = """() => {
  const open = IDBFactory.prototype.open;
  IDBFactory.prototype.open = function (...args) {
    const asked = open.apply(this, args);
    let told = null;
    Object.defineProperty(asked, "onsuccess", { get: () => told, set: (f) => { told = f; } });
    asked.addEventListener("success", (e) => setTimeout(() => told && told.call(asked, e), 1500));
    return asked;
  };
}"""


@pytest.mark.parametrize("path,label", [("/pos/new", "امسح أو ابحث"), ("/pos", "بحث أو باركود")])
def test_scans_made_as_the_net_goes_while_the_till_opens_are_all_sold(page: Page, shop, path, label):  # noqa: F811
    api = shop["api"]
    branch = api.get("/stock/warehouses").json()[0]["id"]
    codes = []
    for name in ("أول", "تاني"):
        code = f"62{uuid.uuid4().int % 10**11:011d}"
        made = api.post("/products", json={"name": f"صنف {name}", "unit": "قطعة", "retail_price": "10.00", "barcode": code}).json()
        api.post("/stock/movements", json={"product_id": made["id"], "warehouse_id": branch, "qty": 9, "movement_type": "opening_stock", "unit_cost": 5}).raise_for_status()
        codes.append(code)
    page.set_viewport_size({"width": 1366, "height": 768})
    assert erp_sign_in(page, shop).ok
    with answered(page, "/api/pos/offline"):  # its products are on the device
        page.goto(workspace_url(shop["slug"], path))
    page.wait_for_load_state("networkidle")

    page.add_init_script(f"({SLOW_STORE})()")
    page.route("**/api/stock/warehouses*", lambda r: r.abort())  # the net goes before the branches have come, every time
    page.reload(wait_until="commit")
    box = page.get_by_label(label)
    expect(box).to_be_visible(timeout=30_000)
    page.context.set_offline(True)
    for code in (codes[1], codes[0], codes[1]):
        box.press_sequentially(code)
        box.press("Enter")
    # The bill itself: today's till shows every product's name beside it.
    bill = "() => Object.entries(localStorage).filter(([k]) => /cart/i.test(k)).map(([, v]) => JSON.parse(v).bill.cart.map((l) => [l.product.name, l.qty]))[0] ?? []"
    try:
        page.wait_for_function(f"() => ({bill})().reduce((n, [, qty]) => n + Number(qty), 0) === 3", timeout=30_000)
    except PlaywrightTimeout:
        pass  # said below, with what the bill has
    assert page.evaluate(bill) == [["صنف تاني", "2"], ["صنف أول", "1"]]
    expect(page.get_by_text("لم تُحفظ")).to_have_count(0)
    page.context.set_offline(False)
