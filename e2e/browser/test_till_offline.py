"""The till with the connection cut: the sale is kept on the device, sent once when it is back, and a
request that arrived but whose answer was lost doesn't sell twice. Nor is a sale lost, or made twice, when
the page is reloaded while it is being recorded.

(Reopening the app without a connection needs the service worker, which only a production build has:
these dev servers don't.)"""
import re
import uuid

import httpx
import pytest
from conftest import API, erp_login, erp_sign_in, workspace_url
from playwright.sync_api import Page, Route, expect

SAVED = "الفاتورة اتحفظت على الجهاز ده"


@pytest.fixture()
def shop(workspace) -> dict:
    """The workspace with an open shift and a product in stock."""
    r = erp_login(workspace["slug"], workspace["login"], workspace["password"])
    r.raise_for_status()
    api = httpx.Client(base_url=API, headers={"Authorization": f"Bearer {r.json()['access_token']}"}, timeout=30)
    branch = api.get("/stock/warehouses").json()
    if not branch:
        branch = [api.post("/stock/warehouses", json={"code": "TILL", "name": "فرع"}).json()]
    barcode = f"62{uuid.uuid4().int % 10**11:011d}"
    product = api.post("/products", json={"name": "صنف الكاشير", "unit": "قطعة", "retail_price": "45.00", "barcode": barcode}).json()
    api.post("/stock/movements", json={"product_id": product["id"], "warehouse_id": branch[0]["id"], "qty": 20,
                                       "movement_type": "opening_stock", "unit_cost": 20}).raise_for_status()
    api.post("/shifts/open", json={"warehouse_id": branch[0]["id"], "initial_amount": "0"}).raise_for_status()

    def sold() -> int:
        return len(api.get("/sales", params={"product_search": "صنف الكاشير"}).json())

    return {**workspace, "barcode": barcode, "sold": sold, "api": api}


def _sell(page: Page, barcode: str) -> None:
    box = page.get_by_label("بحث أو باركود")
    box.fill(barcode)
    box.press("Enter")
    expect(page.get_by_role("button", name="حذف الصنف")).to_be_visible()
    page.keyboard.press("F2")
    page.get_by_role("button", name="تأكيد الفاتورة").click()


def _open_till(page: Page, shop: dict) -> None:
    assert erp_sign_in(page, shop).ok
    # The till keeps the branch's products on the device as soon as it opens.
    with page.expect_response(lambda r: "/api/pos/offline" in r.url and r.ok) as kept:
        page.goto(workspace_url(shop["slug"], "/pos"))
    kept.value.finished()
    expect(page.get_by_text("وردية نشطة").locator("visible=true").first).to_be_visible()  # a phone hides the header's


def test_a_sale_made_offline_is_kept_and_sent_once(page: Page, shop):
    _open_till(page, shop)
    before = shop["sold"]()

    page.context.set_offline(True)
    _sell(page, shop["barcode"])
    expect(page.get_by_role("dialog", name=SAVED)).to_be_visible()
    page.get_by_role("button", name="فاتورة جديدة").click()
    waiting = page.get_by_text("محفوظة على الجهاز، هتتبعت لوحدها: 1")
    expect(waiting).to_be_visible()
    assert shop["sold"]() == before
    page.context.set_offline(False)
    expect(waiting).to_be_hidden(timeout=30_000)
    assert shop["sold"]() == before + 1

    # The request arrives and is recorded; its answer never comes back.
    def lose_the_answer(route: Route) -> None:
        assert route.fetch().ok
        route.abort()

    page.route("**/api/sales", lose_the_answer, times=1)
    _sell(page, shop["barcode"])
    expect(page.get_by_role("dialog", name=SAVED)).to_be_visible()
    page.get_by_role("button", name="فاتورة جديدة").click()
    expect(page.get_by_text("محفوظة على الجهاز، هتتبعت لوحدها")).to_be_hidden(timeout=30_000)
    assert shop["sold"]() == before + 2


def test_a_sale_made_offline_prints_a_temporary_receipt_whose_number_finds_it(page: Page, shop):
    """Drawn on the device: nothing is asked of the server, and it doesn't pass for an invoice."""
    page.context.add_init_script("window.printed = 0; window.print = () => { window.printed++ }")
    with page.expect_response(lambda r: "/sales/receipt/blank" in r.url and r.ok) as kept:
        _open_till(page, shop)
    kept.value.finished()
    page.context.set_offline(True)
    _sell(page, shop["barcode"])
    done = page.get_by_role("dialog", name=SAVED)
    with page.expect_popup() as opened:
        done.get_by_role("button", name="طباعة إيصال مؤقت").click()
    paper = opened.value
    paper.wait_for_function("window.printed === 1")
    said = paper.locator("body").inner_text()
    number = re.search(r"T-[0-9A-F]{4}-[0-9A-F]{4}", said)[0]
    assert all(x in said for x in ("إيصال مؤقت", "مش فاتورة", "صنف الكاشير", "45.00")) and "INV-" not in said
    assert re.match(r"@page\{size:80mm \d+mm;margin:0\}", paper.locator("#page").text_content())
    paper.close()
    expect(done).to_contain_text(number)

    page.get_by_role("button", name="فاتورة جديدة").click()
    page.context.set_offline(False)
    expect(page.get_by_text("محفوظة على الجهاز، هتتبعت لوحدها: 1")).to_be_hidden(timeout=30_000)
    found = shop["api"].get("/sales/page", params={"search": number}).json()["items"]
    assert [i["net_total"] for i in found] == ["45.00"]


def test_a_product_with_only_a_wholesale_price_is_not_sold_for_nothing_offline(page: Page, shop):
    """The till would have kept a retail sale at 0, for the server to refuse after the goods had gone."""
    barcode = f"62{uuid.uuid4().int % 10**11:011d}"
    product = shop["api"].post("/products", json={"name": "صنف جملة", "unit": "قطعة", "retail_price": "0", "wholesale_price": "85.00",
                                                  "barcode": barcode})
    product.raise_for_status()
    branch = shop["api"].get("/stock/warehouses").json()[0]["id"]
    shop["api"].post("/stock/movements", json={"product_id": product.json()["id"], "warehouse_id": branch, "qty": 5,
                                               "movement_type": "opening_stock", "unit_cost": 60}).raise_for_status()
    _open_till(page, shop)
    page.context.set_offline(True)
    box = page.get_by_label("بحث أو باركود")
    box.fill(barcode)
    box.press("Enter")
    expect(page.get_by_text("«صنف جملة» لسه من غير سعر").first).to_be_visible()
    expect(page.get_by_role("button", name="حذف الصنف")).to_have_count(0)
    page.get_by_role("button", name="جملة", exact=True).click()
    _sell(page, barcode)
    expect(page.get_by_role("dialog", name=SAVED)).to_be_visible()


def test_an_unpaid_cart_survives_a_reload(page: Page, shop):
    """A long cart, and the page reloads: it was gone, and everything had to be scanned again."""
    _open_till(page, shop)
    quantity = page.get_by_role("textbox", name="كمية")
    # On a slow line, a code typed before the last one's answer is taken too: the answer wiped it.
    line = page.context.new_cdp_session(page)
    speed = {"offline": False, "downloadThroughput": -1, "uploadThroughput": -1}
    line.send("Network.emulateNetworkConditions", {**speed, "latency": 500})
    page.get_by_label("بحث أو باركود").focus()
    for _ in range(3):
        page.keyboard.type(shop["barcode"], delay=60)
        page.keyboard.press("Enter")
    expect(quantity).to_have_value("3")
    line.send("Network.emulateNetworkConditions", {**speed, "latency": 0})
    page.reload()
    expect(quantity).to_have_value("3")

    # A second tab starts empty: the same goods can't be sold twice.
    other = page.context.new_page()
    other.goto(workspace_url(shop["slug"], "/pos"))
    expect(other.get_by_text("المسودة جاهزة للبدء")).to_be_visible()
    other.wait_for_timeout(1500)
    expect(other.get_by_role("button", name="حذف الصنف")).to_have_count(0)
    other.close()

    # Paid, it doesn't come back.
    page.keyboard.press("F2")
    page.get_by_role("button", name="تأكيد الفاتورة").click()
    page.get_by_role("button", name="فاتورة جديدة").click()
    page.reload()
    expect(page.get_by_text("المسودة جاهزة للبدء")).to_be_visible()
    page.wait_for_timeout(1500)
    expect(page.get_by_role("button", name="حذف الصنف")).to_have_count(0)


@pytest.mark.parametrize("arrives", [False, True], ids=["dead-line", "answer-lost"])
def test_a_page_reloaded_while_paying_loses_nothing(page: Page, shop, arrives: bool):
    """The bug: the sale was kept only once its request had failed. Reloaded before that, it was nowhere,
    or on the server with the cashier none the wiser."""
    _open_till(page, shop)
    before = shop["sold"]()
    asked: list[bool] = []

    def no_answer(route: Route) -> None:
        asked.append(route.fetch().ok if arrives else True)

    page.route("**/api/sales", no_answer)
    _sell(page, shop["barcode"])
    page.wait_for_function("() => document.querySelector('[role=dialog] button:disabled .animate-spin')")
    for _ in range(100):
        if asked:
            break
        page.wait_for_timeout(100)
    assert asked == [True]
    assert shop["sold"]() == before + arrives

    page.unroute("**/api/sales")
    page.reload()
    told = page.get_by_role("dialog", name="البيعة اتسجّلت")
    expect(told).to_be_visible(timeout=30_000)
    expect(told).to_contain_text("INV-")
    told.get_by_role("button", name="فهمت").click()
    expect(told).to_be_hidden()
    assert shop["sold"]() == before + 1

    page.reload()
    expect(page.get_by_label("بحث أو باركود")).to_be_visible()
    page.wait_for_timeout(1500)
    expect(page.get_by_role("dialog")).to_have_count(0)
    assert shop["sold"]() == before + 1


# The next sale's save runs out of the time the till gives it: while it is being committed, or before it is written.
SLOW = """(committing) => {
  const { transaction } = IDBDatabase.prototype, { put } = IDBObjectStore.prototype, later = window.setTimeout;
  let timer, next = false;
  IDBDatabase.prototype.transaction = function (store, mode, ...o) { next = store === 'sale_queue' && mode === 'readwrite'; return transaction.call(this, store, mode, ...o); };
  window.setTimeout = (f, ...a) => { if (next) { next = false; timer = f; return 0; } return later(f, ...a); };
  IDBObjectStore.prototype.put = function (...a) {
    const r = put.apply(this, a), out = timer; timer = undefined;
    if (out && !committing) out();
    if (out && committing) r.addEventListener('success', () => { const c = new MessageChannel(); c.port1.onmessage = out; c.port2.postMessage(0); });
    return r;
  };
}"""
ON_DEVICE = """() => new Promise((done) => { const o = indexedDB.open('mizan'); o.onsuccess = () => {
  const n = o.result.transaction('sale_queue').objectStore('sale_queue').count(); n.onsuccess = () => { o.result.close(); done(n.result); }; }; })"""


@pytest.mark.parametrize("committing", [True, False], ids=["committing", "not-written"])
def test_a_slow_device_says_rightly_whether_it_kept_the_sale(page: Page, shop, committing):
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    _open_till(page, shop)
    page.evaluate(SLOW, committing)
    page.context.set_offline(True)
    _sell(page, shop["barcode"])
    if committing:
        expect(page.get_by_role("dialog", name=SAVED)).to_be_visible()
    else:
        expect(page.get_by_text("لا تسلّم البضاعة قبل عودة الاتصال").first).to_be_visible()
    assert page.evaluate(ON_DEVICE) == committing
    assert errors == []
