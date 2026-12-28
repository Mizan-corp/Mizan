"""Barcode labels of products: on a label roll, one label a page, or on an A4 sheet of labels.

- A label holds the product's main barcode (else its first extra one), its name, and, when asked, the
  price a customer pays (VAT in it) and the shop's name.
- A product with no barcode gets one of the shop's own first (`give_barcodes`): ten digits. No factory
  number has ten (they have 8, 12, 13 or 14), and the till reads weighing-scale labels only in 13
  (retail/variants/pos). Digits only: a scanner types like a keyboard, and letters would come out Arabic
  on an Arabic layout. Random, so a deleted product's number isn't given to another whose old labels are
  still on a shelf.
- Bars are whole dots of a label printer (platform/printing/barcodes.py). A code too long for a size is
  refused for it, never drawn too fine to scan.
"""
from __future__ import annotations

import secrets
import uuid
from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.activities.general.modules.inventory.models.product import Product, ProductBarcode
from app.activities.general.modules.inventory.services.products import _commit_or_conflict
from app.platform.audit.service import log as audit_log
from app.platform.auth.models.user import User
from app.platform.printing.barcodes import Bars, encode
from app.platform.printing.routes import get_settings, h
from app.platform.settings.countries import money, workspace_country
from app.platform.settings.shop_name import shop_name
from app.platform.settings.vat import line_tax, vat_settings

MAX_PRODUCTS = 100
MAX_LABELS = 2000


@dataclass(frozen=True)
class Size:
    """A label, in mm. `margin`: kept empty at its sides, `edge` above and below. `sheet`: (columns, rows,
    left edge, top edge, gap between columns) on A4; None on a roll."""
    width: Decimal
    height: Decimal
    margin: Decimal = Decimal("1")
    edge: Decimal = Decimal("1.2")
    sheet: tuple[int, int, Decimal, Decimal, Decimal] | None = None

    @property
    def per_sheet(self) -> int:
        return self.sheet[0] * self.sheet[1] if self.sheet else 1


def _d(v: str) -> Decimal:
    return Decimal(v)


# An office printer can't print the last 4 to 5 mm of the paper: labels that reach the sheet's edge keep
# their content inside.
SIZES: dict[str, Size] = {
    "38x25": Size(_d("38"), _d("25")),
    "40x30": Size(_d("40"), _d("30")),
    "50x25": Size(_d("50"), _d("25")),
    "50x30": Size(_d("50"), _d("30")),
    "60x40": Size(_d("60"), _d("40")),
    "a4-65": Size(_d("38.1"), _d("21.2"), sheet=(5, 13, _d("4.75"), _d("10.7"), _d("2.5"))),
    "a4-24": Size(_d("70"), _d("37"), _d("5"), _d("4.5"), sheet=(3, 8, _d("0"), _d("0.5"), _d("0"))),
    "a4-21": Size(_d("63.5"), _d("38.1"), _d("2"), _d("2"), sheet=(3, 7, _d("7.25"), _d("15.15"), _d("2.5"))),
}


def barcode_of(product: Product) -> str | None:
    """What a scan of the product's label says: its main barcode, else its first extra one."""
    extra = sorted(product.barcodes, key=lambda b: (not b.is_primary, b.created_at))
    return product.barcode or (extra[0].barcode if extra else None)


async def _products(db: AsyncSession, ids: list[uuid.UUID], *, lock: bool = False, every: bool = True) -> list[Product]:
    """The active products of these ids, in their order. One that isn't there or is stopped (the till
    wouldn't find its label) is a 404, or left out unless `every`."""
    stmt = select(Product).options(selectinload(Product.barcodes)).where(Product.id.in_(ids), Product.is_active)
    if lock:
        stmt = stmt.order_by(Product.id).with_for_update().execution_options(populate_existing=True)
    found = {p.id: p for p in (await db.execute(stmt)).scalars()}
    if every and set(ids) - set(found):
        raise HTTPException(404, "صنف من المختارين غير موجود أو موقوف")
    return [found[i] for i in dict.fromkeys(ids) if i in found]


async def label_info(db: AsyncSession, ids: list[uuid.UUID]) -> list[dict]:
    """What the print dialog needs of each product: its barcode, and the sizes its bars fit. A product that
    can have no label (stopped, or not there) isn't in the answer."""
    out = []
    for p in await _products(db, ids, every=False):
        code = barcode_of(p)
        bars = encode(code) if code else None
        out.append({"id": str(p.id), "name": p.name, "name_en": p.name_en, "barcode": code,
                    "sizes": [key for key, s in SIZES.items() if bars and bars.module_mm(s.width, s.margin)]})
    return out


async def give_barcodes(db: AsyncSession, ids: list[uuid.UUID], user: User) -> int:
    """A barcode of the shop's own for each of these products that has none; how many got one."""
    given = 0
    for p in await _products(db, ids, lock=True):
        if barcode_of(p):
            continue
        while True:
            code = str(10 ** 9 + secrets.randbelow(9 * 10 ** 9))
            # Not on any product, stopped ones too: their labels may still be about.
            if not await db.scalar(select(Product.id).where(Product.barcode == code).limit(1)) and not await db.scalar(
                    select(ProductBarcode.id).where(ProductBarcode.barcode == code).limit(1)):
                break
        p.barcode = code
        await audit_log(db, "product", "barcode_add", user.id, user.full_name, p.id, {"barcode": code}, "باركود داخلي للصنف")
        given += 1
    await _commit_or_conflict(db, "الباركود الجديد مسجَّل بالفعل؛ جرّب مرة أخرى")
    return given


# ── The page ─────────────────────────────────────────────────────────────────────────────────

# Each row's height, in the label's text size (--s): the name on up to two lines. The bars take the rest.
_ROWS = {"shop": _d("1.25"), "name": _d("2.9"), "gap": _d("0.5"), "code": _d("1.15"), "price": _d("2.1")}
_CSS = """
*{margin:0;padding:0;box-sizing:border-box}
html,body{background:#fff;color:#000;font-family:'Segoe UI',Tahoma,'Noto Sans Arabic','Noto Sans',Arial,sans-serif}
.label{position:relative;overflow:hidden;text-align:center;font-size:var(--s);line-height:1.25;break-inside:avoid}
.shop,.code,.price{white-space:nowrap;overflow:hidden}
.shop{text-overflow:ellipsis}
.name{font-size:1.15em;font-weight:700;max-height:2.52em;overflow:hidden;overflow-wrap:anywhere;
 display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}
.price{font-size:1.45em;font-weight:800;line-height:1.44}
.code{direction:ltr;letter-spacing:.08em;line-height:1.15}
.bars{display:block;margin:.35em auto .15em;fill:#000}
@media screen{html,body{background:#ececec}.roll .label,.sheet{background:#fff;margin:4mm auto;box-shadow:0 1px 6px rgba(0,0,0,.25)}}
"""

# As the till's receipt (printing/routes/receipt.py): the page prints itself, and its tab closes after.
_PRINT = """<script>
addEventListener("load", function () {
  if (!/Android|iPhone|iPad/.test(navigator.userAgent)) addEventListener("afterprint", function () { window.close(); });
  setTimeout(function () { window.print(); }, 100);
});
</script>"""


def _text_mm(size: Size) -> Decimal:
    return min(size.height * _d("0.08"), _d("2.6")).quantize(_d("0.01"))


def _label(size: Size, bars: Bars, code: str, name: str, price: str | None, shop: str | None) -> str:
    rows = sum(v for k, v in _ROWS.items() if k not in ("shop", "price") or {"shop": shop, "price": price}[k])
    tall = min(size.height - 2 * size.edge - rows * _text_mm(size), _d("18")).quantize(_d("0.1"), ROUND_DOWN)
    return (f'{f"""<div class="shop" dir="auto">{h(shop)}</div>""" if shop else ""}<div class="name" dir="auto">{h(name)}</div>'
            f'{bars.svg(bars.module_mm(size.width, size.margin), tall)}<div class="code">{h(code)}</div>'
            f'{f"""<div class="price"><bdi>{h(price)}</bdi></div>""" if price else ""}')


def labels_page(size: Size, labels: list[tuple[str, int]], *, lang: str, start: int = 1) -> str:
    """`labels`: each label's content and how many of it. `start`: the first free place of the first A4
    sheet, for one partly used."""
    flat = [content for content, copies in labels for _ in range(copies)]
    box = f"width:{size.width}mm;height:{size.height}mm;padding:{size.edge}mm {size.margin}mm"
    if size.sheet is None:
        page = f"@page{{size:{size.width}mm {size.height}mm;margin:0}}.label{{{box}}}.label+.label{{break-before:page}}"
        body = '<main class="roll">' + "".join(f'<section class="label">{c}</section>' for c in flat) + "</main>"
    else:
        columns, rows, left, top, gap = size.sheet
        page = (f"@page{{size:210mm 297mm;margin:0}}.label{{{box}}}.sheet{{position:relative;width:210mm;height:297mm;overflow:hidden}}"
                ".sheet+.sheet{break-before:page}.sheet .label{position:absolute}")
        places: list[str | None] = [None] * (start - 1) + flat
        sheets = []
        for at in range(0, len(places), size.per_sheet):
            cells = []
            for i, content in enumerate(places[at:at + size.per_sheet]):
                if content is not None:
                    # Filled along the row, from the side the language starts on.
                    column = i % columns if lang == "en" else columns - 1 - i % columns
                    cells.append(f'<section class="label" style="left:{left + column * (size.width + gap)}mm;'
                                 f'top:{top + i // columns * size.height}mm">{content}</section>')
            sheets.append(f'<div class="sheet">{"".join(cells)}</div>')
        body = f"<main>{''.join(sheets)}</main>"
    return (f'<!DOCTYPE html><html lang="{lang}" dir="{"ltr" if lang == "en" else "rtl"}"><head><meta charset="utf-8">'
            f'<title>{"Barcode labels" if lang == "en" else "ملصقات الباركود"}</title>'
            f'<style>:root{{--s:{_text_mm(size)}mm}}{_CSS}{page}</style>{_PRINT}</head><body>{body}</body></html>')


def parse_items(items: str) -> dict[uuid.UUID, int]:
    """`<product id>:<labels>,…` from the page's address."""
    wanted: dict[uuid.UUID, int] = {}
    try:
        for part in items.split(","):
            pid, _, copies = part.partition(":")
            product_id, n = uuid.UUID(pid), int(copies)
            if n < 1:
                raise ValueError(copies)
            wanted[product_id] = wanted.get(product_id, 0) + n
    except ValueError:
        raise HTTPException(422, "طلب الطباعة غير صحيح") from None
    if len(wanted) > MAX_PRODUCTS or sum(wanted.values()) > MAX_LABELS:
        raise HTTPException(422, f"الحد الأقصى {MAX_PRODUCTS} صنف و{MAX_LABELS} ملصق في المرة")
    return wanted


async def print_labels(db: AsyncSession, wanted: dict[uuid.UUID, int], *, size_key: str, lang: str, price: bool, shop: bool,
                       start: int = 1) -> str:
    size = SIZES[size_key]
    if start > size.per_sheet:
        raise HTTPException(422, "مكان البداية خارج الورقة")
    settings = await get_settings(db)
    name = settings.get(f"company_name_{lang}") or await shop_name(db, settings.get("store_name")) if shop else None
    vat, country = await vat_settings(db), await workspace_country(db)
    labels, refused = [], []
    for p in await _products(db, list(wanted)):
        code = barcode_of(p)
        bars = encode(code) if code else None
        if not bars or not bars.module_mm(size.width, size.margin):
            refused.append(p.name)
            continue
        paid = line_tax(p.retail_price, p.tax_code, vat.registered, vat.prices_include_vat).gross
        labels.append((_label(size, bars, code, (lang == "en" and p.name_en) or p.name,
                              money.format(paid, lang, settings.get("currency") or None, country) if price else None, name), wanted[p.id]))
    if refused:
        raise HTTPException(422, f"باركود لا يمكن طباعته على هذا المقاس: {'، '.join(refused[:5])}")
    return labels_page(size, labels, lang=lang, start=start)
