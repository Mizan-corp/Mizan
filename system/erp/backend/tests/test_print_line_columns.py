"""The lines of a printed document, read the way a person reads them: each value under its heading.

A line without a discount printed one cell too few, so its total stood under «الخصم» and «الإجمالي»
was empty; a return showed no discount at all, and every document rounded a weighed quantity to a
whole number (1.25 kg printed as 1). Documents are printed in Arabic only, whatever the app's language.
"""
import os
import re
import uuid
from decimal import Decimal as D
from html.parser import HTMLParser

import pytest

from app.activities.general.modules.inventory.models.product import Product
from app.activities.general.modules.sales.schemas import SaleCreate, SaleItemCreate
from app.activities.general.modules.sales.services import sales as sales_service
from app.db.base import AsyncSessionLocal
from app.platform.tenancy.context import current_tenant_id
from tests.test_reporting import _client, _scenario, _sql, _token

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

PLAIN = "سكر سايب"  # 1.25 kg at 40, no discount: 50
REDUCED = "زيت"  # 3 at 30 with 15 off the line: 75
ARABIC_DIGITS = re.compile("[٠-٩۰-۹]")


class _Tables(HTMLParser):
    """Every table's rows as lists of (cell text, colspan)."""

    def __init__(self):
        super().__init__()
        self.tables, self._open, self._cell = [], [], None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self._open.append([])
            self.tables.append(self._open[-1])
        elif tag == "tr" and self._open:
            self._open[-1].append([])
        elif tag in ("td", "th") and self._open and self._open[-1]:
            self._cell = ["", int(dict(attrs).get("colspan") or 1)]
            self._open[-1][-1].append(self._cell)

    def handle_endtag(self, tag):
        if tag == "table" and self._open:
            self._open.pop()
        elif tag in ("td", "th"):
            self._cell = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell[0] += data


def lines(page: str) -> list[dict[str, str]]:
    """The rows of the table that lists products, as {heading: value}. Every number on the page is in
    Latin digits, as in the rest of the app (they were ٥٨٥٫٠٠ beside a date in 28/12/2026)."""
    assert not ARABIC_DIGITS.search(page), ARABIC_DIGITS.search(page)
    parser = _Tables()
    parser.feed(page)
    table = next(t for t in parser.tables if t and any("الكمية" in c[0] for c in t[0]))
    heads = [c[0].strip() for c in table[0]]
    out = []
    for row in table[1:]:
        assert sum(c[1] for c in row) == len(heads), f"{len(row)} cells under {len(heads)} headings: {row}"
        if len(row) == len(heads):
            out.append({k: " ".join(c[0].split()) for k, c in zip(heads, row, strict=True)})
    return out


def line_of(page: str, product: str) -> dict[str, str]:
    return next(r for r in lines(page) if any(v.startswith(product) for v in r.values()))


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


async def _documents() -> tuple[dict, dict[str, str]]:
    env = await _scenario()
    t, wh, manager = env["tenant_id"], env["warehouse2_id"], env["users"]["manager"]
    plain, reduced = env["product_id"], uuid.uuid4()
    await _sql(env, "UPDATE products SET name = :n, unit = 'كجم', retail_price = 40 WHERE id = :id", n=PLAIN, id=plain)
    current_tenant_id.set(t)
    async with AsyncSessionLocal() as s:
        s.add(Product(id=reduced, tenant_id=t, name=REDUCED, unit="زجاجة", retail_price=D("30"), wholesale_price=D("30"),
                      cost_price=D("20"), stock_status="untracked"))
        await s.commit()
    data = SaleCreate(warehouse_id=wh, items=[
        SaleItemCreate(product_id=plain, qty=D("1.25"), unit_price=D("40")),
        SaleItemCreate(product_id=reduced, qty=D("3"), unit_price=D("30"), discount=D("15"))])
    async with AsyncSessionLocal() as s:
        sale = (await sales_service.create_sale(s, data, manager)).id
    async with AsyncSessionLocal() as s:
        quotation = (await sales_service.create_quotation(s, data, manager)).id
    async with AsyncSessionLocal() as s:
        await sales_service.partial_return_sale(s, sale, {"items": [
            {"product_id": plain, "qty": "1.25"}, {"product_id": reduced, "qty": 3}]}, manager)
    returned = (await _sql(env, "SELECT id FROM sales WHERE return_of = :id", id=sale))[0][0]
    po = uuid.uuid4()
    await _sql(env, "INSERT INTO purchase_orders (id, tenant_id, po_number, warehouse_id, created_by, status, amount_paid, tax_amount) "
                    "VALUES (:id, :t, :n, :wh, :by, 'draft', 0, 0)", id=po, t=t, n=f"PO-{po.hex[:6]}", wh=wh, by=manager)
    for product, qty, cost in ((plain, "1.25", 40), (reduced, "3", 25)):
        await _sql(env, "INSERT INTO purchase_order_items (id, tenant_id, po_id, product_id, qty_ordered, qty_received, unit_cost, extra, "
                        "tax_rate, tax_amount) VALUES (:id, :t, :po, :p, :q, 0, :c, '{}'::jsonb, 0, 0)",
                   id=uuid.uuid4(), t=t, po=po, p=product, q=D(qty), c=cost)
    shift = (await _sql(env, "SELECT shift_id FROM sales WHERE id = :id", id=sale))[0][0]
    return env, {"sale": f"/sale/{sale}", "quotation": f"/sale/{quotation}", "return": f"/sale/{returned}",
                 "purchase": f"/purchase/{po}", "shift": f"/shift/{shift}", "inventory": f"/inventory/{wh}", "sale_id": str(sale)}


async def test_each_value_stands_under_its_heading_with_and_without_a_discount():
    env, docs = await _documents()
    tok = _token(env["users"]["manager"], env["tenant_id"], scope="print")
    pages = {}
    async with _client() as c:
        for name, path in docs.items():
            if name == "sale_id":
                continue
            for prefix in ("/print", "/print/pdf"):
                r = await c.get(prefix + path, params={"token": tok})
                assert r.status_code == 200, (name, prefix, r.text[:300])
                if "html" in r.headers["content-type"]:  # a PDF where the server can make one
                    lines(r.text)
                    pages.setdefault(name, r.text)

    for name in ("sale", "quotation", "return"):
        plain, reduced = line_of(pages[name], PLAIN), line_of(pages[name], REDUCED)
        assert (plain["سعر الوحدة"], plain["الكمية"], plain["الوحدة"], plain["الخصم"], plain["الإجمالي"]) == (
            "40.00 ج.م", "1.25", "كجم", "—", "50.00 ج.م"), name
        assert (reduced["سعر الوحدة"], reduced["الكمية"], reduced["الوحدة"], reduced["الخصم"], reduced["الإجمالي"]) == (
            "30.00 ج.م", "3", "زجاجة", "(15.00 ج.م)", "75.00 ج.م"), name

    plain, reduced = line_of(pages["purchase"], PLAIN), line_of(pages["purchase"], REDUCED)  # orders have no line discount
    assert (plain["الكمية"], plain["سعر الوحدة"], plain["الإجمالي"]) == ("1.25 كجم", "40.00 ج.م", "50.00 ج.م")
    assert (reduced["الكمية"], reduced["سعر الوحدة"], reduced["الإجمالي"]) == ("3 زجاجة", "25.00 ج.م", "75.00 ج.م")
    # The shift's sheet also lists the scenario's own sale of 3.
    assert {r["الكمية"] for r in lines(pages["shift"]) if r["اسم الصنف / البيان"].startswith(PLAIN)} >= {"1.25", "3"}


async def test_the_emailed_invoice_reads_the_same():
    from app.activities.general.modules.sales.services.invoices import _render_invoice_html

    env, docs = await _documents()
    current_tenant_id.set(env["tenant_id"])
    async with AsyncSessionLocal() as s:
        page, _ = await _render_invoice_html(s, uuid.UUID(docs["sale_id"]), env["tenant_id"])
    plain, reduced = line_of(page, PLAIN), line_of(page, REDUCED)
    assert (plain["الكمية"], plain["السعر"], plain["الخصم"], plain["الإجمالي"]) == ("1.25 كجم", "40.00 ج.م", "0.00 ج.م", "50.00 ج.م")
    assert (reduced["الكمية"], reduced["السعر"], reduced["الخصم"], reduced["الإجمالي"]) == ("3 زجاجة", "30.00 ج.م", "15.00 ج.م", "75.00 ج.م")


async def test_a_document_carries_the_shops_own_name():
    """A shop that typed no name in its settings had «Mizan» on its invoices, and every shop without a
    logo the letters EG; the emailed invoice ignored the name typed in the settings."""
    from app.activities.general.modules.sales.services.invoices import _render_invoice_html

    env, docs = await _documents()
    sale_id = uuid.UUID(docs.pop("sale_id"))
    tok = _token(env["users"]["manager"], env["tenant_id"], scope="print")
    await _sql(env, "UPDATE tenants SET name = 'محل النور' WHERE id = :id", id=env["tenant_id"])

    async def names() -> dict[str, str]:
        out = {}
        async with _client() as c:
            for name, path in docs.items():
                page = (await c.get(f"/print{path}", params={"token": tok})).text
                assert "Mizan" not in page and ">EG<" not in page, name
                out[name] = page.split('<div class="co-name">')[1].split("</div>")[0]
        current_tenant_id.set(env["tenant_id"])
        async with AsyncSessionLocal() as s:
            page, _ = await _render_invoice_html(s, sale_id, env["tenant_id"])
        out["emailed"] = re.search(r"font-weight: 900; color: [^>]*>([^<]*)</div>", page).group(1)
        return out

    await _sql(env, "DELETE FROM store_settings WHERE tenant_id = :t AND key = 'store_name'", t=env["tenant_id"])
    assert set((await names()).values()) == {"محل النور"}
    await _sql(env, "INSERT INTO store_settings (id, tenant_id, key, value) VALUES (:id, :t, 'store_name', 'النور للأدوات')",
               id=uuid.uuid4(), t=env["tenant_id"])
    assert set((await names()).values()) == {"النور للأدوات"}


def test_a_document_prints_the_shops_time():
    """10:34 PM in Cairo printed as 08:34 PM, and a sale after midnight as the day before."""
    from datetime import UTC, datetime

    from app.activities.general.modules.sales.services.invoices import _format_ar_date
    from app.platform.printing.routes import fmt_date, fmt_dt

    assert fmt_dt(datetime(2026, 12, 27, 20, 34, tzinfo=UTC)) == "27/12/2026  10:34 م"
    assert fmt_date(datetime(2026, 12, 27, 22, 30, tzinfo=UTC)) == "28 / 12 / 2026"
    assert fmt_date("2027-07-30") == "30 / 07 / 2027"  # a date (an expiry) isn't a moment
    assert _format_ar_date(datetime(2026, 12, 27, 20, 34, tzinfo=UTC)) == "2026/12/27 10:34 م"


@pytest.mark.parametrize("qty, printed", [("2", "2"), ("2.000", "2"), ("1.5", "1.5"), ("1.25", "1.25"), ("0.125", "0.125"), ("1200", "1,200")])
def test_a_quantity_prints_as_it_was_sold(qty, printed):
    from app.platform.printing.routes import ar_qty

    assert ar_qty(D(qty)) == printed
