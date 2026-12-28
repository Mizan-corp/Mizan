"""Barcode labels, printed by a real browser: each label is a page of the roll's size, or in its place on an
A4 sheet, and a scanner's library reads its barcode from the printed PDF."""
import httpx
import pypdfium2
import pytest
import zxingcpp
from playwright.sync_api import Page

from conftest import API, erp_login

EAN = "6221001234563"


@pytest.fixture()
def shop(workspace) -> dict:
    """Two products, one with a factory barcode and one that gets the shop's own."""
    token = erp_login(workspace["slug"], workspace["login"], workspace["password"]).json()["access_token"]
    api = httpx.Client(base_url=API, headers={"Authorization": f"Bearer {token}"}, timeout=60)

    def call(method: str, path: str, **body):
        r = api.request(method, path, **({"json": body} if body else {}))
        assert r.is_success, (path, r.status_code, r.text[:300])
        return r.json()

    long_name = "لابتوب HP 15-fd0015ne كور i5 رام 8 جيجا SSD 512 جيجا بشنطة وماوس"
    ids = [call("POST", "/products", name=n, unit="قطعة", retail_price=1265.5, wholesale_price=1, cost_price=1, stock_status="untracked", **more)["id"]
           for n, more in ((long_name, {"barcode": EAN}), ("كابل", {}))]
    own = call("POST", "/inventory/labels/barcodes", product_ids=ids)["items"][1]["barcode"]
    yield {"call": call, "ids": ids, "own": own}
    api.close()


def test_a_scanner_reads_the_printed_labels(page: Page, shop):
    page.add_init_script("window.dialogs = 0; window.print = () => { window.dialogs++ }")
    mouse, cable = shop["ids"]
    for size, mm in (("38x25", (38, 25)), ("40x30", (40, 30)), ("50x30", (50, 30)), ("a4-65", None), ("a4-24", None), ("a4-21", None)):
        for lang in ("ar", "en"):
            token = shop["call"]("POST", "/auth/print-token")["token"]
            page.goto(f"{API}/inventory/labels/print?items={mouse}:2,{cable}:1&size={size}&lang={lang}&token={token}")
            page.wait_for_function("window.dialogs === 1")
            cut = page.evaluate("[...document.querySelectorAll('.label')].filter(l => { const b = l.getBoundingClientRect();"
                                " return [...l.children].some(c => c.getBoundingClientRect().bottom > b.bottom + 0.5) }).length")
            assert cut == 0, (size, lang, "a label's text runs off it")
            with pypdfium2.PdfDocument(page.pdf(prefer_css_page_size=True, print_background=True)) as pdf:
                pages = [([x * 25.4 / 72 for x in p.get_size()],
                          sorted(r.text for r in zxingcpp.read_barcodes(p.render(scale=203 / 72, grayscale=True).to_pil()))) for p in pdf]
            if mm:
                assert [codes for _, codes in pages] == [[EAN], [EAN], [shop["own"]]], (size, lang)
                assert all(abs(w - mm[0]) < 0.5 and abs(h - mm[1]) < 0.5 for (w, h), _ in pages), (size, lang, pages)
            else:
                assert [codes for _, codes in pages] == [sorted([EAN, EAN, shop["own"]])], (size, lang)
