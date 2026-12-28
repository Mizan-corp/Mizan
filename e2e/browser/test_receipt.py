"""The till's receipt, printed by a real browser: the page is as wide as the roll in the printer
settings and as long as the receipt, for a sale and its return, in Arabic and English."""
import re

import httpx
import pytest
from playwright.sync_api import Page

from conftest import API, erp_login

POINTS_PER_MM = 72 / 25.4


def page_sizes_mm(pdf: bytes) -> list[tuple[float, float]]:
    """(width, height) of each page of a PDF."""
    boxes = re.findall(rb"/MediaBox\s*\[\s*0 0 ([\d.]+) ([\d.]+)\s*\]", pdf)
    return [(float(w) / POINTS_PER_MM, float(h) / POINTS_PER_MM) for w, h in boxes]


@pytest.fixture()
def till(workspace) -> dict:
    """A sale of the workspace's own products and its full return, with an API client for its owner."""
    token = erp_login(workspace["slug"], workspace["login"], workspace["password"]).json()["access_token"]
    api = httpx.Client(base_url=API, headers={"Authorization": f"Bearer {token}"}, timeout=60)

    def call(method: str, path: str, **body):
        r = api.request(method, path, **({"json": body} if body else {}))
        assert r.is_success, (path, r.status_code, r.text[:300])
        return r.json()

    branch = call("GET", "/stock/warehouses")[0]["id"]  # a new shop starts with one, all its plan allows
    products = [call("POST", "/products", name=n, unit="كجم", retail_price=p, wholesale_price=p, cost_price=10, stock_status="untracked")
                for n, p in (("أرز مصري فاخر حبة طويلة من الدلتا", 38), ("زيت", 90))]
    call("POST", "/shifts/open", warehouse_id=branch, initial_amount=0)
    sale = call("POST", "/sales", warehouse_id=branch, items=[
        {"product_id": products[0]["id"], "qty": 1.25, "unit_price": 38},
        {"product_id": products[1]["id"], "qty": 3, "unit_price": 90, "discount": 15}])
    back = call("POST", f"/sales/{sale['id']}/return")
    yield {"call": call, "sale": sale["id"], "return": back["sale_id"]}
    api.close()


def test_a_receipt_prints_on_the_roll_of_the_printer_settings(page: Page, till):
    page.add_init_script("window.dialogs = 0; window.print = () => { window.dialogs++ }")
    for width, mm in (("58mm", 58), ("80mm", 80)):
        till["call"]("PUT", "/modules/pos_hardware/config", paper_width=width)
        for doc in ("sale", "return"):
            for lang in ("ar", "en"):
                token = till["call"]("POST", "/auth/print-token")["token"]
                page.goto(f"{API}/print/receipt/{till[doc]}?lang={lang}&token={token}")
                page.wait_for_function("window.dialogs === 1")  # it opens the print dialog itself, once
                content = page.evaluate("document.body.getBoundingClientRect().height * 25.4 / 96")
                assert page.evaluate("document.body.scrollWidth <= document.body.clientWidth"), (width, doc, lang, "cut at the edge")
                sizes = page_sizes_mm(page.pdf(prefer_css_page_size=True, print_background=True))
                assert len(sizes) == 1, (width, doc, lang, sizes)
                assert abs(sizes[0][0] - mm) < 0.5, (width, doc, lang, sizes)
                assert content <= sizes[0][1] < max(content, mm) + 4, (width, doc, lang, content, sizes)
