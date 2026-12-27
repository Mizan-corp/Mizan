"""The till's receipt on a roll printer: a sale, its return or a quotation, 80 or 58 mm wide as the
printer settings say, in Arabic or English (`lang`, the language of the cashier's screen).

A roll is cut after the page, so the page must be as long as the receipt. CSS has no word for that
("80mm auto" is not a size, and browsers then print on A4), so the page measures itself once it is
laid out, sets its own size and opens the print dialog.
"""
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal

from fastapi import Depends
from fastapi.responses import HTMLResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import get_print_user
from app.platform.printing.engine import Html, print_engine
from app.platform.settings.countries import money
from app.platform.settings.vat import format_tax_number, line_tax
from app.platform.tenancy import clock
from app.platform.tenancy.context import bound_tenant_id

from . import get_settings, guard, h, not_found, router
from .sale import SALE_PERMS, _extra_text, _field_labels

Lang = Literal["ar", "en"]
WIDTHS = {"80mm": 80, "58mm": 58}
DEFAULT_WIDTH = "80mm"
PIECE = "عدد"  # a product's unit when none was chosen: "3" says as much as "3 عدد"

# The notes a workspace starts with (integrations/pos_hardware). An owner's own words print as
# written in both languages; these are ours, so an English receipt says them in English.
HEADER_NOTE = "أهلاً وسهلاً بكم — نسعد بخدمتكم دائماً"
FOOTER_NOTE = "البضاعة المباعة ترد وتستبدل خلال 14 يوماً بموجب الفاتورة"
OUR_NOTES = {HEADER_NOTE: "Welcome. We're glad to serve you",
             FOOTER_NOTE: "Goods can be returned or exchanged within 14 days with this receipt"}

WORDS = {
    "ar": {
        "sale": "إيصال بيع", "tax_sale": "فاتورة ضريبية", "return": "إيصال مرتجع", "quotation": "عرض سعر",
        "cancelled": "ملغاة", "draft": "مسودة — ليست إيصالاً", "sample": "نموذج — ليس إيصالاً",
        "phone": "هاتف", "tax_number": "رقم التسجيل الضريبي",
        "number": "الرقم", "original": "الفاتورة الأصلية", "date": "التاريخ", "branch": "الفرع", "cashier": "الكاشير",
        "customer": "العميل", "item": "الصنف", "qty": "الكمية", "price": "السعر", "line": "الإجمالي", "less": "خصم",
        "subtotal": "المجموع", "discount": "خصم الفاتورة", "net": "قبل الضريبة", "vat": "ضريبة القيمة المضافة",
        "total": "الإجمالي", "refund": "إجمالي المرتجع", "yes": "نعم",
        "paid": {"cash": "نقدي", "wallet": "محفظة", "credit": "آجل", "bank": "تحويل بنكي", "cheque": "شيك"},
        "refunded": {"cash": "رُدّ نقدًا", "wallet": "رُدّ إلى المحفظة", "credit": "خُصم من حساب العميل",
                     "bank": "رُدّ بتحويل بنكي", "cheque": "رُدّ بشيك"},
        "am": "ص", "pm": "م",
    },
    "en": {
        "sale": "Sales receipt", "tax_sale": "Tax invoice", "return": "Return receipt", "quotation": "Quotation",
        "cancelled": "CANCELLED", "draft": "DRAFT, not a receipt", "sample": "SAMPLE, not a receipt",
        "phone": "Phone", "tax_number": "Tax registration no.",
        "number": "No.", "original": "Original invoice", "date": "Date", "branch": "Branch", "cashier": "Cashier",
        "customer": "Customer", "item": "Item", "qty": "Qty", "price": "Price", "line": "Total", "less": "Discount",
        "subtotal": "Subtotal", "discount": "Invoice discount", "net": "Before VAT", "vat": "VAT",
        "total": "Total", "refund": "Refund total", "yes": "Yes",
        "paid": {"cash": "Cash", "wallet": "Wallet", "credit": "On account", "bank": "Bank transfer", "cheque": "Cheque"},
        "refunded": {"cash": "Refunded in cash", "wallet": "Refunded to the wallet", "credit": "Taken off the account",
                     "bank": "Refunded by bank transfer", "cheque": "Refunded by cheque"},
        "am": "AM", "pm": "PM",
    },
}

# The page sizes itself, then prints; the tab it was opened in closes once the dialog does. (A phone's
# browser reports the end of printing at once, so its tab stays.) Rolls are never wider than long: some
# printer drivers turn such a page on its side.
_PRINT = """<script>
addEventListener("load", function () {
  var mm = Math.ceil(document.body.getBoundingClientRect().height * 25.4 / 96) + 1;
  document.getElementById("page").textContent = "@page{size:%(mm)dmm " + Math.max(mm, %(mm)d + 1) + "mm;margin:0}";
  if (!/Android|iPhone|iPad/.test(navigator.userAgent)) addEventListener("afterprint", function () { window.close(); });
  setTimeout(function () { window.print(); }, 100);
});
</script>"""


def _amount(v) -> str:
    return f"{Decimal(str(v or 0)):,.2f}"


def _qty(v) -> str:
    """As sold: up to the three decimals stock keeps, none for whole ones."""
    whole, _, part = f"{Decimal(str(v)):,.3f}".partition(".")
    return whole + (f".{part.rstrip('0')}" if part.rstrip("0") else "")


def _when(moment: datetime, words: dict) -> str:
    at = (moment if moment.tzinfo else moment.replace(tzinfo=UTC)).astimezone(clock.TZ)
    return f"{at:%d/%m/%Y %I:%M} {words['pm' if at.hour >= 12 else 'am']}"


def _row(label: str, value: str, kind: str = "num") -> str:
    """`kind`: num (digits and signs, left to right in both languages), words (a date or an amount with
    Arabic in it, in the page's direction) or text."""
    return f'<div class="row"><span>{h(label)}</span><span class="{kind}">{h(value)}</span></div>'


def _line(it: dict, words: dict, extra: str) -> str:
    disc = Decimal(str(it.get("discount") or 0))
    total = (Decimal(str(it["qty"])) * Decimal(str(it["unit_price"])) - disc)
    unit = "" if it.get("unit") in (None, "", PIECE) else f' <small>{h(it["unit"])}</small>'
    less = f'<span class="less"><span>{h(words["less"])}</span><span class="num">-{_amount(disc)}</span></span>' if disc else ""
    return (f'<div class="item"><span class="name">{h(it["name"])}{f"<small>{extra}</small>" if extra else ""}</span>'
            f'<span class="qty"><span class="num">{_qty(it["qty"])}</span>{unit}</span>'
            f'<span class="price num">{_amount(it["unit_price"])}</span><span class="total num">{_amount(total)}</span>{less}</div>')


def receipt_page(doc: dict, *, width: str, lang: str, settings: dict, notes: tuple[str | None, str | None],
                 autoprint: bool = True) -> str:
    """The receipt of `doc`: title (a word), number, original, at, branch, cashier, customer, items
    (name, qty, unit, unit_price, discount, extra_html), discount, net_total, tax (None without VAT),
    payments [(method, amount, wallet)], state (a word)."""
    lang = "en" if lang == "en" else "ar"
    width = width if width in WIDTHS else DEFAULT_WIDTH
    words, mm = WORDS[lang], WIDTHS[width]
    name = settings.get(f"company_name_{lang}") or settings.get("store_name") or ""
    under = [settings.get("store_address"),
             f"{words['phone']}: {settings['store_phone']}" if settings.get("store_phone") else None,
             f"{words['tax_number']}: {format_tax_number(settings.get('tax_number'))}"
             if doc["tax"] is not None and settings.get("tax_number") else None]
    is_return = doc["title"] == "return"
    subtotal = sum((Decimal(str(i["qty"])) * Decimal(str(i["unit_price"])) - Decimal(str(i.get("discount") or 0))
                    for i in doc["items"]), Decimal("0"))
    total, discount = Decimal(str(doc["net_total"] or 0)), Decimal(str(doc["discount"] or 0))
    totals = []
    if discount or doc["tax"] is not None:
        totals.append(_row(words["subtotal"], _amount(subtotal)))
    if discount:
        totals.append(_row(words["discount"], f"-{_amount(discount)}"))
    if doc["tax"] is not None:
        tax = Decimal(str(doc["tax"]))
        totals += [_row(words["net"], _amount(total - tax)), _row(words["vat"], _amount(tax))]
    methods = words["refunded" if is_return else "paid"]
    payments = [_row(methods.get(m, m) + (f" ({wallet})" if wallet else ""), _amount(amount)) for m, amount, wallet in doc["payments"]]
    meta = [_row(words["number"], doc["number"])]
    if doc.get("original"):
        meta.append(_row(words["original"], doc["original"]))
    meta.append(_row(words["date"], _when(doc["at"], words), "words"))
    meta += [_row(words[k], doc[k], "text") for k in ("branch", "cashier", "customer") if doc.get(k)]
    note = [(OUR_NOTES.get(n, n) if lang == "en" else n) for n in notes]
    return print_engine.render("pos", "receipts", f"thermal_receipt_{width}", {
        "lang": lang, "dir": "rtl" if lang == "ar" else "ltr",
        # Without scripts the page still has the roll's width, and a long page's length.
        "page": Html(f'<style id="page">@page{{size:{mm}mm 297mm;margin:0}}</style>' + (_PRINT % {"mm": mm} if autoprint else "")),
        "title": words["tax_sale" if doc["title"] == "sale" and doc["tax"] is not None else doc["title"]],
        "state": Html(f'<div class="state">{h(words[doc["state"]])}</div>' if doc.get("state") else ""),
        "store": name,
        "store_lines": Html("".join(f"<div>{h(x)}</div>" for x in under if x)),
        "header_note": note[0], "footer_note": note[1],
        "meta": Html("".join(meta)),
        "head": Html(f'<div class="item head"><span>{words["item"]}</span><span class="qty">{words["qty"]}</span>'
                     f'<span class="price">{words["price"]}</span><span class="total">{words["line"]}</span></div>'),
        "lines": Html("".join(_line(i, words, i.get("extra_html") or "") for i in doc["items"])),
        "totals": Html("".join(totals)),
        "grand_label": words["refund" if is_return else "total"],
        "grand_total": money.format(total, lang, settings.get("currency") or None),
        "payments": Html("".join(payments)),
    })


def sample_page(*, width: str, lang: str, settings: dict, notes, cashier: str, vat) -> str:
    """The printer settings' preview and test print: this workspace's own header, two made-up lines."""
    ar = lang != "en"
    items = [{"name": "أرز مصري" if ar else "Egyptian rice", "qty": "1.25", "unit": "كجم" if ar else "kg", "unit_price": "38"},
             {"name": "زيت عباد الشمس 800 مل" if ar else "Sunflower oil 800 ml", "qty": "3", "unit": "زجاجة" if ar else "bottle",
              "unit_price": "90.20", "discount": "15"}]
    tax = line_tax("303.10", "standard", vat.registered, vat.prices_include_vat)
    return receipt_page({
        "title": "sale", "state": "sample", "number": "INV-000000", "at": clock.now(), "cashier": cashier, "items": items,
        "discount": 0, "net_total": tax.gross, "tax": tax.tax if vat.registered else None, "payments": [("cash", tax.gross, None)],
    }, width=width, lang=lang, settings=settings, notes=notes, autoprint=False)


async def _printer(db: AsyncSession) -> tuple[str, tuple[str | None, str | None]]:
    """The roll's width and the receipt's notes, from the till's printer settings."""
    row = (await db.execute(text(
        "SELECT paper_width, header_note, footer_note FROM pos_hardware_profiles WHERE tenant_id = :tid "
        "ORDER BY is_default DESC LIMIT 1"), {"tid": bound_tenant_id()})).first()
    return (row.paper_width, (row.header_note, row.footer_note)) if row else (DEFAULT_WIDTH, (HEADER_NOTE, FOOTER_NOTE))


@router.get("/receipt/{sale_id}", response_class=HTMLResponse)
async def print_receipt(sale_id: uuid.UUID, lang: Lang = "ar",
                        db: AsyncSession = Depends(get_db), user=Depends(get_print_user)):
    sale = (await db.execute(text("""
        SELECT s.*, c.name AS customer, w.name AS branch, COALESCE(k.full_name, u.full_name) AS cashier,
               o.invoice_number AS original
        FROM sales s
        LEFT JOIN customers c ON c.id = s.customer_id
        LEFT JOIN warehouses w ON w.id = s.warehouse_id
        LEFT JOIN users u ON u.id = s.created_by
        LEFT JOIN users k ON k.id = s.cashier_id
        LEFT JOIN sales o ON o.id = s.return_of
        WHERE s.tenant_id = :tid AND s.id = :id
    """), {"tid": bound_tenant_id(), "id": sale_id})).mappings().first()
    if not sale:
        raise not_found("الفاتورة")
    await guard(db, user, SALE_PERMS, [sale["warehouse_id"]], "ليس لديك صلاحية طباعة الفواتير")
    rows = (await db.execute(text("""
        SELECT si.*, p.name AS name_ar, p.name_en, p.unit
        FROM sale_items si JOIN products p ON p.id = si.product_id
        WHERE si.tenant_id = :tid AND si.sale_id = :id ORDER BY si.id
    """), {"tid": bound_tenant_id(), "id": sale_id})).mappings().all()
    paid = (await db.execute(text("""
        SELECT p.method, SUM(p.amount) AS amount, w.name AS wallet
        FROM sale_payments p LEFT JOIN payment_wallets w ON w.id = p.wallet_id
        WHERE p.tenant_id = :tid AND p.sale_id = :id AND p.amount > 0 GROUP BY p.method, w.name ORDER BY p.method
    """), {"tid": bound_tenant_id(), "id": sale_id})).all()
    fields, _ = await _field_labels(db)
    if lang == "en":
        fields = {k: {**f, "label": f.get("label_en") or f.get("label")} for k, f in fields.items()}
    status = sale["status"]
    width, notes = await _printer(db)
    return HTMLResponse(receipt_page({
        "title": {"returned": "return", "quotation": "quotation"}.get(status, "sale"),
        "state": status if status in ("cancelled", "draft") else None,
        "number": sale["invoice_number"], "original": sale["original"], "at": sale["created_at"],
        "branch": sale["branch"], "cashier": sale["cashier"], "customer": sale["customer"],
        "items": [{**r, "name": (r["name_en"] if lang == "en" else None) or r["name_ar"],
                   "extra_html": _extra_text(r["extra"], fields, yes=WORDS[lang]["yes"])} for r in rows],
        "discount": sale["discount_amount"], "net_total": sale["net_total"],
        "tax": sale["tax_amount"] if any(r["tax_code"] for r in rows) else None,
        # Sales from before the payment lines were kept say it on the sale itself.
        "payments": [(p.method, p.amount, p.wallet) for p in paid] or (
            [("credit" if sale["is_credit"] else sale["payment_method"] or "cash", sale["net_total"], None)]
            if status in ("confirmed", "returned") and sale["net_total"] else []),
    }, width=width, lang=lang, settings=await get_settings(db), notes=notes))
