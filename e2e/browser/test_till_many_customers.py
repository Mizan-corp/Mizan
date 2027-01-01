"""A shop with more customers than the tills are sent at once (200): one past them is found by name or number and sold to on
account, at today's till and at the new one, and without a connection the picker says whom it can't look for."""
import re
import uuid

import pytest
from conftest import answered, erp_sign_in, workspace_url
from playwright.sync_api import Page, expect
from test_till_offline import ON_DEVICE, _open_till, shop  # noqa: F401  (a fixture)
from test_till_scanning import _scan

FIND = "اسم العميل أو رقمه"


@pytest.fixture
def far(shop) -> dict:  # noqa: F811
    """The last by name of 206."""
    add = lambda name, phone=None: shop["api"].post("/customers", json={"name": name, "phone": phone})  # noqa: E731
    for i in range(205):
        add(f"عميل {i:03d}").raise_for_status()
    made = add(f"ياسر الحدّاد {uuid.uuid4().hex[:5]}", f"0100 {uuid.uuid4().int % 10**3:03d} {uuid.uuid4().int % 10**4:04d}")
    made.raise_for_status()
    assert made.json()["id"] not in [c["id"] for c in shop["api"].get("/customers").json()], "he is past the first page"
    return made.json()


def _owes(shop: dict, who: dict) -> float:  # noqa: F811
    return float(shop["api"].get("/customers", params={"ids": who["id"]}).json()[0]["balance"])


def test_todays_till_finds_one_past_the_first_two_hundred(page: Page, shop, far):  # noqa: F811
    _open_till(page, shop)
    box = page.get_by_label("بحث أو باركود")
    box.fill(shop["barcode"])
    box.press("Enter")
    expect(page.get_by_role("button", name="حذف الصنف")).to_be_visible()
    page.keyboard.press("F2")
    pay = page.get_by_role("dialog", name="إتمام الدفع والمحاسبة")
    pay.get_by_role("radio", name="بيع آجل").click()
    pay.get_by_label(FIND).fill("ياسر")
    pay.get_by_role("button", name=re.compile(re.escape(far["name"]))).click()
    expect(pay.get_by_role("button", name=re.compile("غيّر"))).to_contain_text(far["name"])
    pay.get_by_role("button", name="تأكيد الفاتورة").click()
    expect(page.get_by_role("button", name="فاتورة جديدة")).to_be_visible(timeout=30_000)
    assert _owes(shop, far) == 45


def test_the_new_till_finds_one_past_the_first_two_hundred(page: Page, shop, far):  # noqa: F811
    page.set_viewport_size({"width": 1366, "height": 768})
    assert erp_sign_in(page, shop).ok
    with answered(page, "/api/pos/offline"):  # the till is open, and its products are on the device
        page.goto(workspace_url(shop["slug"], "/pos/new"))
    lines = page.get_by_role("list", name="الفاتورة").get_by_role("listitem")

    def account(typed: str) -> None:
        _scan(page, shop["barcode"])
        expect(lines).to_have_count(1, timeout=30_000)
        page.keyboard.press("F3")
        page.get_by_label(FIND).fill(typed)

    account("+2" + far["phone"].replace(" ", ""))
    page.get_by_role("button", name=re.compile(re.escape(far["name"]))).click()
    page.get_by_role("button", name="سجّل على الحساب").click()
    expect(page.get_by_text(re.compile("اتباعت")).first).to_be_visible(timeout=30_000)
    assert _owes(shop, far) == 45

    # He is one of the till's own now: there without a connection, where the others past the list can't be looked for.
    # A page that goes before the sale is off the device tells of it first when it is back, and takes no scan till then.
    page.wait_for_function(f"async () => await ({ON_DEVICE})() === 0")
    with answered(page, "/api/pos/offline"):
        page.reload()
    page.wait_for_load_state("networkidle")
    page.context.set_offline(True)
    account("ياسر")
    expect(page.get_by_role("button", name=re.compile(re.escape(far["name"])))).to_be_visible()
    page.get_by_label(FIND).fill("نهى")
    expect(page.get_by_text("مش من المحفوظين على الجهاز، والباقي محتاج نت.")).to_be_visible()
    page.context.set_offline(False)
