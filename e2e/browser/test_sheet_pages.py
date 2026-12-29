"""A long invoice and a long purchase order, printed by a real browser: wherever the pages break, the total stands on the
last one with a line above it. (The PDFs are WeasyPrint's: system/erp/backend/tests/test_sale_document.py.)"""
import httpx
import pypdfium2
from playwright.sync_api import Page

from conftest import API, erp_login

LINES = (14, 20, 21, 30, 36, 37, 39, 41, 42, 43, 44, 45)


def lines_and_total(pdf: bytes) -> list[tuple[int, bool]]:
    """For each page: how many lines it has, and whether the total in words is on it."""
    with pypdfium2.PdfDocument(pdf) as doc:
        said = [" ".join(page.get_textpage().get_text_range().split()) for page in doc]
    return [(text.count("QZ-"), "Egyptian pounds" in text) for text in said]


def test_the_total_is_never_alone_on_the_last_page(page: Page, workspace):
    token = erp_login(workspace["slug"], workspace["login"], workspace["password"]).json()["access_token"]
    with httpx.Client(base_url=API, headers={"Authorization": f"Bearer {token}"}, timeout=60) as api:
        def call(method: str, path: str, **body):
            r = api.request(method, path, **({"json": body} if body else {}))
            assert r.is_success, (path, r.status_code, r.text[:300])
            return r.json()

        branch = call("GET", "/stock/warehouses")[0]["id"]
        products = [call("POST", "/products", name=f"QZ-{n}", unit="قطعة", retail_price=38, wholesale_price=38, cost_price=10, stock_status="untracked")["id"]
                    for n in range(max(LINES))]
        supplier = call("POST", "/suppliers", name="شركة الدلتا")["id"]
        call("POST", "/shifts/open", warehouse_id=branch, initial_amount=0)
        page.add_init_script("window.printed = 0; window.print = () => { window.printed++ }")
        drawn = {}
        for lines in LINES:
            sale = call("POST", "/sales", warehouse_id=branch, items=[{"product_id": p, "qty": 2, "unit_price": 38} for p in products[:lines]])["id"]
            order = call("POST", "/purchases", warehouse_id=branch, supplier_id=supplier, items=[{"product_id": p, "qty": 2, "unit_cost": 10} for p in products[:lines]])["id"]
            for what, path in (("invoice", f"/print/sale/{sale}"), ("order", f"/purchases/{order}/document")):
                page.goto(f"{API}{path}?lang=en&token={call('POST', '/auth/print-token')['token']}")
                page.wait_for_function("window.printed === 1")
                drawn[what, lines] = lines_and_total(page.pdf(prefer_css_page_size=True, print_background=True))
    for (what, lines), pages in drawn.items():
        assert sum(n for n, _ in pages) == lines, (what, lines, pages)
        assert [total for _, total in pages] == [False] * (len(pages) - 1) + [True], (what, lines, pages)
        assert pages[-1][0], (what, lines, pages)
    assert [len(drawn["invoice", n]) for n in (14, 21, 45)] == [len(drawn["order", n]) for n in (14, 21, 45)] == [1, 2, 3]
