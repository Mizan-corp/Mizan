"""A prescription belongs to one sale. It stayed at the till when a sale was held, cleared, emptied or saved as a
quotation, and the next customer's sale was recorded with the last patient's name, doctor and national ID."""
import uuid

import httpx
import pytest
from conftest import ADMIN_API, API, PASSWORD, erp_login
from playwright.sync_api import Page, expect
from test_till_offline import _open_till


@pytest.fixture
def pharmacy(platform_admin) -> dict:
    tag = uuid.uuid4().hex[:8]
    login = f"e2e-own-{tag}"
    r = httpx.post(f"{ADMIN_API}/admoon/tenants", timeout=60, headers=platform_admin["headers"],
                   json={"company_name": f"صيدلية المتصفح {tag}", "sector": "pharmacy", "owner_full_name": "مالك اختبار",
                         "owner_username": login, "owner_password": PASSWORD})
    assert r.status_code == 201, r.text
    shop = {"slug": r.json()["slug"], "login": login, "password": PASSWORD}
    token = erp_login(shop["slug"], login, PASSWORD).json()["access_token"]
    api = httpx.Client(base_url=API, headers={"Authorization": f"Bearer {token}"}, timeout=30)
    branch = api.get("/stock/warehouses").json() or [api.post("/stock/warehouses", json={"code": "TILL", "name": "فرع"}).json()]
    for name, extra in (("دواء بروشتة", {"requires_prescription": True}), ("شامبو", {})):
        shop[name] = f"62{uuid.uuid4().int % 10**11:011d}"
        product = api.post("/products", json={"name": name, "unit": "قطعة", "retail_price": "45.00", "barcode": shop[name], "extra": extra})
        product.raise_for_status()
        api.post("/stock/movements", json={"product_id": product.json()["id"], "warehouse_id": branch[0]["id"], "qty": 20,
                                           "movement_type": "opening_stock", "unit_cost": 20,
                                           "batch_number": "B1", "expiry_date": "2099-12-31"}).raise_for_status()
    api.post("/shifts/open", json={"warehouse_id": branch[0]["id"], "initial_amount": "0"}).raise_for_status()
    return shop


def test_a_prescription_stays_with_its_sale(page: Page, pharmacy):
    _open_till(page, pharmacy)
    window = page.get_by_role("dialog", name="إتمام الدفع والمحاسبة")
    confirm = window.get_by_role("button", name="تأكيد الفاتورة")
    fields = {key: window.locator(f"#rx-{key}") for key in ("rx_number", "doctor_name", "patient_name")}

    remove = page.get_by_role("button", name="حذف الصنف")

    def scan(name: str) -> None:
        box = page.get_by_label("بحث أو باركود")
        box.fill(pharmacy[name])
        had = remove.count()
        box.press("Enter")
        expect(remove).to_have_count(had + 1)

    def pay_window() -> None:
        page.keyboard.press("F2")
        expect(window).to_be_visible()

    def write(patient: str) -> None:
        for key, text in {"rx_number": f"R-{patient}", "doctor_name": "د. سامي", "patient_name": patient}.items():
            fields[key].fill(text)
        page.keyboard.press("Escape")
        expect(window).to_be_hidden()

    def nobodys() -> None:
        """The next customer's prescription is asked for, with nothing written in it."""
        scan("دواء بروشتة")
        pay_window()
        for field in fields.values():
            expect(field).to_have_value("")
        expect(confirm).to_be_disabled()

    def sold() -> dict:
        with page.expect_request(lambda r: r.method == "POST" and r.url.endswith("/api/sales")) as sent:
            confirm.click()
        page.get_by_role("button", name="فاتورة جديدة").click(timeout=30_000)
        return sent.value.post_data_json["extra"]

    # Held.
    scan("دواء بروشتة")
    pay_window()
    write("مريض أ")
    page.keyboard.press("F4")
    scan("شامبو")
    pay_window()
    assert sold() == {}
    nobodys()

    # Cleared.
    write("مريض ب")
    page.keyboard.press("F9")
    page.get_by_role("dialog").get_by_role("button", name="تفريغ السلة").click()
    nobodys()

    # Emptied line by line.
    write("مريض ج")
    remove.click()
    expect(remove).to_have_count(0)
    nobodys()

    # The medicine is taken out, and something else is bought.
    write("مريض د")
    scan("شامبو")
    remove.first.click()
    expect(remove).to_have_count(1)
    pay_window()
    assert sold() == {}

    # The held one has its own again.
    page.keyboard.press("F4")
    page.get_by_role("button", name="استئناف").click()
    pay_window()
    expect(fields["patient_name"]).to_have_value("مريض أ")
    assert sold() == {"rx_number": "R-مريض أ", "doctor_name": "د. سامي", "patient_name": "مريض أ"}
