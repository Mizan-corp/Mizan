"""The till with the connection cut: the sale is kept on the device, sent once when it is back, and a
request that arrived but whose answer was lost doesn't sell twice.

(Reopening the app without a connection needs the service worker, which only a production build has:
these dev servers don't.)"""
import uuid

import httpx
import pytest
from conftest import API, erp_login, workspace_url
from playwright.sync_api import Page, Route, expect

SAVED = "حُفظت الفاتورة على هذا الجهاز"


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

    return {**workspace, "barcode": barcode, "sold": sold}


def _sell(page: Page, barcode: str) -> None:
    box = page.get_by_label("بحث أو باركود")
    box.fill(barcode)
    box.press("Enter")
    expect(page.get_by_role("button", name="حذف الصنف")).to_be_visible()
    page.keyboard.press("F2")
    page.get_by_role("button", name="تأكيد الفاتورة [F2]").click()


def test_a_sale_made_offline_is_kept_and_sent_once(page: Page, shop):
    page.goto(workspace_url(shop["slug"], "/login"))
    page.get_by_label("اسم المستخدم").fill(shop["login"])
    page.get_by_label("كلمة المرور", exact=True).fill(shop["password"])
    page.locator("button[type=submit]").last.click()
    page.wait_for_url(lambda url: "/login" not in url)
    # The till keeps the branch's products on the device as soon as it opens.
    with page.expect_response(lambda r: "/api/pos/offline" in r.url and r.ok) as kept:
        page.goto(workspace_url(shop["slug"], "/pos"))
    kept.value.finished()
    expect(page.get_by_text("وردية نشطة").first).to_be_visible()
    before = shop["sold"]()

    page.context.set_offline(True)
    _sell(page, shop["barcode"])
    expect(page.get_by_role("dialog", name=SAVED)).to_be_visible()
    page.get_by_role("button", name="فاتورة جديدة").click()
    waiting = page.get_by_text("محفوظة على الجهاز وستُرسل: 1")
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
    expect(page.get_by_text("محفوظة على الجهاز وستُرسل")).to_be_hidden(timeout=30_000)
    assert shop["sold"]() == before + 2
