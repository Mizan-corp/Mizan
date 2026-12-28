"""The A4 document of a sale: an invoice, a quotation or a return, from the shared parts of a sheet
(platform/printing/sheet.py), in Arabic or English. The page a browser prints and the PDF are the same one.

Everything on it is what was stored with the sale: VAT and what is owed are never worked out again."""
from __future__ import annotations

import json
import re
import uuid
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.platform.printing import sheet
from app.platform.printing.roll import receipt_words
from app.platform.printing.sheet import Html, Line, amount, code, dec, h
from app.platform.tenancy.context import bound_tenant_id

WORDS = {
    "ar": {
        "invoice": "فاتورة", "tax_invoice": "فاتورة ضريبية", "quotation": "عرض سعر", "return": "مرتجع",
        "cancelled": "ملغاة", "draft": "مسودة", "to": "إلى", "for": "مقدم إلى", "from": "من", "walk_in": "عميل نقدي",
        "payment": "الدفع", "paid_in_full": "مدفوعة بالكامل", "still": "باقي", "original": "من فاتورة",
        "subtotal": "المجموع", "line_discounts": "خصم على الأصناف", "discount": "خصم على الفاتورة", "rounding": "خصم تقريب",
        "delivery": "التوصيل", "net": "الإجمالي قبل الضريبة", "vat": "ضريبة القيمة المضافة", "total": "الإجمالي",
        "paid_later": "اتدفع بعد كده", "returned": "مرتجع", "owed": "الباقي", "refund": "إجمالي المرتجع",
        "confirm": "عشان تأكد الطلب", "call": "كلمنا على {phone} وقول رقم العرض.",
        "money_back": "استلمت المبلغ", "sign": "توقيع العميل", "yes": "نعم", "exempt": "معفى من الضريبة", "rate": "ضريبة {rate}",
        "paid": {"cash": "مدفوع كاش", "wallet": "مدفوع على محفظة", "into": "مدفوع على {wallet}", "bank": "مدفوع بتحويل بنكي", "cheque": "مدفوع بشيك",
                 "cod": "الدفع عند الاستلام"},
        "how": {"cash": "كاش", "wallet": "محفظة", "into": "{wallet}", "bank": "تحويل بنكي", "cheque": "شيك", "cod": "عند الاستلام"},
        "refunded": {"cash": "اترد كاش", "wallet": "اترد على المحفظة", "into": "اترد على {wallet}", "credit": "اتخصم من حساب العميل", "bank": "اترد بتحويل بنكي",
                     "cheque": "اترد بشيك", "cod": "اتخصم من المطلوب عند الاستلام"},
    },
    "en": {
        "invoice": "Invoice", "tax_invoice": "Tax invoice", "quotation": "Quotation", "return": "Return",
        "cancelled": "CANCELLED", "draft": "DRAFT", "to": "To", "for": "For", "from": "From", "walk_in": "Walk-in customer",
        "payment": "Payment", "paid_in_full": "Paid in full", "still": "Still owed", "original": "From invoice",
        "subtotal": "Subtotal", "line_discounts": "Line discounts", "discount": "Invoice discount", "rounding": "Rounded off",
        "delivery": "Delivery", "net": "Before VAT", "vat": "VAT", "total": "Total",
        "paid_later": "Paid later", "returned": "Returned", "owed": "Still owed", "refund": "Refund total",
        "confirm": "To confirm", "call": "Call {phone} with the quotation number.",
        "money_back": "Refund received", "sign": "Customer’s signature", "yes": "Yes", "exempt": "VAT exempt", "rate": "VAT {rate}",
        "paid": {"cash": "Paid in cash", "wallet": "Paid to a wallet", "into": "Paid to {wallet}", "bank": "Paid by bank transfer", "cheque": "Paid by cheque",
                 "cod": "Payment on delivery"},
        "how": {"cash": "in cash", "wallet": "to a wallet", "into": "to {wallet}", "bank": "by bank transfer", "cheque": "by cheque", "cod": "on delivery"},
        "refunded": {"cash": "Refunded in cash", "wallet": "Refunded to the wallet", "into": "Refunded to {wallet}", "credit": "Taken off the account",
                     "bank": "Refunded by bank transfer", "cheque": "Refunded by cheque", "cod": "Taken off what is due on delivery"},
    },
}
MANY = 12  # lines from which they are set closer


async def _read(db: AsyncSession, sale_id: uuid.UUID) -> tuple[dict, list[dict], list[tuple], list[tuple]]:
    """The sale, its lines, its payments [(method, amount, wallet)], and what its returns gave back of them."""
    ids = {"tid": bound_tenant_id(), "id": sale_id}
    sale = (await db.execute(text("""
        SELECT sa.*, COALESCE(c.name, so.customer_name) AS customer_name, COALESCE(c.phone, so.customer_phone) AS customer_phone,
               COALESCE(c.address, so.delivery_address) AS customer_address, w.name AS branch,
               COALESCE(cashier.full_name, u.full_name) AS seller, o.invoice_number AS original
        FROM sales sa
        LEFT JOIN sales o ON o.id = sa.return_of
        LEFT JOIN customers c ON c.id = sa.customer_id
        LEFT JOIN storefront_orders so ON so.id = COALESCE(sa.order_id, o.order_id)
        LEFT JOIN warehouses w ON w.id = sa.warehouse_id
        LEFT JOIN users u ON u.id = sa.created_by
        LEFT JOIN users cashier ON cashier.id = sa.cashier_id
        WHERE sa.tenant_id = :tid AND sa.id = :id"""), ids)).mappings().first()
    if not sale:
        raise NotFoundError("الفاتورة غير موجودة")
    items = (await db.execute(text("""
        SELECT si.*, p.name, p.name_en, p.unit FROM sale_items si JOIN products p ON p.id = si.product_id
        WHERE si.tenant_id = :tid AND si.sale_id = :id ORDER BY si.id"""), ids)).mappings().all()
    moved = (await db.execute(text("""
        SELECT p.sale_id = :id AS own, p.method, SUM(p.amount) AS amount, w.name AS wallet
        FROM sales s JOIN sale_payments p ON p.sale_id = s.id LEFT JOIN payment_wallets w ON w.id = p.wallet_id
        WHERE s.tenant_id = :tid AND (s.id = :id OR s.return_of = :id AND s.status = 'returned') AND p.amount > 0
        GROUP BY 1, p.method, w.name ORDER BY p.method"""), ids)).all()
    return (dict(sale), [dict(i) for i in items], [(p.method, dec(p.amount), p.wallet) for p in moved if p.own],
            [(p.method, dec(p.amount), p.wallet) for p in moved if not p.own and p.method != "credit"])


async def _fields(db: AsyncSession, lang: str) -> tuple[list[dict], list[dict]]:
    """The workspace's fields of a sale's line and of a sale (ADR-006 phase 4), named in `lang`."""
    from app.framework.fields import fields_for
    from app.framework.hooks import workspace_activity

    activity = await workspace_activity(db)

    def named(fields) -> list[dict]:
        return [{**f, "label": (lang == "en" and f.get("label_en")) or f.get("label") or f["key"]} for f in fields]

    return named(await fields_for(db, "sale_line", activity)), named(await fields_for(db, "sale", activity))


def _extra(values, fields: list[dict], lang: str) -> Html:
    """«تشغيلة: B1 · صلاحية: 30 يوليو 2027»: a record's own fields that were filled in."""
    values = json.loads(values or "{}") if isinstance(values, str) else values or {}
    said = []
    for f in fields:
        value = values.get(f["key"])
        if value not in (None, "", False):
            shown = WORDS[lang]["yes"] if value is True else sheet.day(value, lang) if f.get("type") == "date" else value
            said.append(f"{h(f['label'])}: <bdi>{h(shown)}</bdi>")
    return Html(" · ".join(said))


def _rate(item: dict, w: dict) -> str:
    if item["tax_code"] == "exempt":
        return w["exempt"]
    return w["rate"].format(rate=f"{dec(item['tax_rate']).normalize():f}%")


def _original(sale: dict) -> str:
    """The number of the invoice a return is of. Before returns were documents of their own (ADR-014 D4)
    it was in the notes, or the invoice itself was marked returned."""
    said = str(sale.get("notes") or "").partition("مرتجع جزئي من")[2].split(",")[0].strip()
    return sale["original"] or said or sale["invoice_number"]


def _way(words: dict, method: str, wallet: str | None) -> str:
    """How money moved: by the wallet's own name, when it has one."""
    return words["into"].format(wallet=wallet) if wallet else words.get(method, method)


def _notes(sale: dict) -> str:
    """What someone wrote on it. The line every return is given names its invoice, which stands at the top."""
    return re.sub(r"^مرتجع (كامل|جزئي) من \S+[\s,،]*", "", sale["notes"] or "") if sale["status"] == "returned" else sale["notes"] or ""


async def document(db: AsyncSession, sale_id: uuid.UUID, lang: str = "ar", *, dialog: bool = False) -> tuple[str, dict]:
    """(the page, the sale). `dialog`: it opens the print dialog once it is laid out."""
    lang = "en" if lang == "en" else "ar"
    w = WORDS[lang]
    sale, items, payments, refunds = await _read(db, sale_id)
    shop = await sheet.shop_on_paper(db, lang)
    line_fields, sale_fields = await _fields(db, lang)
    quotation, returned = sale["status"] == "quotation", sale["status"] == "returned"
    taxed = any(i["tax_code"] for i in items)
    rates = {_rate(i, w) for i in items if i["tax_code"]}
    each = len(rates) > 1 or not dec(sale["tax_amount"])  # one rate stands beside the VAT itself; others, on their lines
    kind = "quotation" if quotation else "return" if returned else "tax_invoice" if taxed else "invoice"

    rows = [Line(name=(lang == "en" and i["name_en"]) or i["name"], qty=i["qty"], price=i["unit_price"], unit=i["unit"], less=i["discount"],
                 note=" · ".join(x for x in (_extra(i["extra"], line_fields, lang), h(_rate(i, w)) if each and i["tax_code"] else "") if x))
            for i in items]
    total, net = dec(sale["net_total"]), dec(sale["net_total"])
    before = sum((dec(i["qty"]) * dec(i["unit_price"]) for i in items), Decimal("0"))
    off = sum((dec(i["discount"]) for i in items), Decimal("0"))
    if returned and not sale["return_of"]:
        total = net = before - off  # an invoice marked returned: its net total is what was left of it
    rounding = dec(sale.get("rounding_amount"))
    above = [(w["line_discounts"], -off), (w["discount"], rounding - dec(sale["discount_amount"])), (w["rounding"], -rounding),
             (w["delivery"], dec(sale["delivery_fee"]))]
    above = [(name, value) for name, value in above if value]
    if taxed:
        tax = dec(sale["tax_amount"])
        only = "" if each else next(iter(rates))
        above += [(w["net"], net - tax), (f"{w['vat']} {only.rpartition(' ')[2]}".strip(), tax)]
    if above:
        above.insert(0, (w["subtotal"], before))

    label, after, state = w["total"], [], None
    if returned:
        state = (w["original"], code(_original(sale)), "")
        ways = [(_way(w["refunded"], m, wallet), value) for m, value, wallet in payments]
        label, after = (ways[0][0], []) if len(ways) == 1 else (w["refund"], ways)
    elif sale["status"] == "confirmed":
        handed = [(m, value, wallet) for m, value, wallet in payments if m != "credit"]
        paid, back = dec(sale["paid_amount"]), dec(sale["returns_total"])
        owed = max(Decimal("0"), net - back - paid) if sale["is_credit"] or any(m == "credit" for m, _, _ in payments) else Decimal("0")
        # A return takes what it gave back off what a credit invoice was paid: it has a line too, or the sums don't add up.
        refunds = refunds if sale["is_credit"] else []
        later = paid - sum((value for _, value, _ in handed), Decimal("0")) + sum((value for _, value, _ in refunds), Decimal("0"))
        later = later if payments and later > 0 else Decimal("0")
        currency = sheet.money.format(0, lang, shop.currency).partition(" ")[2]
        if owed:
            state = (w["payment"], Html(f'{h(w["still"])} {amount(owed)} {h(currency)}'), "")
        elif sale["is_credit"] and back and back >= net:  # all of it came back, paid or not
            state = (w["payment"], w["returned"], "")
        elif [m for m, _, _ in handed] == ["cod"]:
            state = (w["payment"], w["how"]["cod"], "")
        else:
            one = handed[0] if len(handed) == 1 else (sale["payment_method"], None, None) if not payments else None
            state = (w["payment"], w["paid_in_full"], _way(w["how"], one[0], one[2]) if one and not later else "")
        if owed or back or later or len(handed) > 1:
            after = [(_way(w["paid"], m, wallet), value) for m, value, wallet in handed]
            after += [(w["paid_later"], later)] if later else []
            after += [(w["returned"], -back)] if back else []
            after += [(_way(w["refunded"], m, wallet), value) for m, value, wallet in refunds]
            after += [(w["owed"], owed, True)] if owed else []

    if quotation:
        how = (w["confirm"], Html(h(w["call"]).format(phone=code(shop.phone)))) if shop.phone else ()
        end = sheet.foot(*how, number=sale["invoice_number"])
    elif returned:
        end = sheet.foot(w["money_back"] if [m for m, _, _ in payments] != ["credit"] else "", sign=w["sign"], number=sale["invoice_number"])
    else:
        end = sheet.foot(words=(await receipt_words(db, lang))[1] or "", number=sale["invoice_number"])
    return sheet.page(
        shop, w[kind], sale["invoice_number"],
        sheet.heading(shop, w[kind], sale["invoice_number"], (sheet.moment(sale["created_at"], lang), " · ".join(x for x in (sale["branch"], sale["seller"]) if x)),
                      tax_number=taxed, void=w.get(sale["status"], "") if sale["status"] in ("cancelled", "draft") else ""),
        sheet.party(w["for"] if quotation else w["from"] if returned else w["to"], sale["customer_name"] or w["walk_in"],
                    (Html(" · ".join(x for x in (code(sale["customer_phone"]) if sale["customer_phone"] else "", h(sale["customer_address"])) if x)),
                     _extra(sale["extra"], sale_fields, lang)), state),
        sheet.lines(rows, lang), sheet.sums(shop, above, label, total, after, _notes(sale)), end,
        many=len(rows) > MANY, dialog=dialog), sale


async def render_file(db: AsyncSession, sale_id: uuid.UUID, lang: str = "ar") -> tuple[bytes, str, str, dict]:
    """(content, media type, extension, sale): the document as a PDF, or as a printable page where the
    server can't render PDFs (#118)."""
    from app.platform.printing.fallback import pdf_or_page

    page, sale = await document(db, sale_id, lang)
    content, media, ext = await pdf_or_page(page)
    return content, media, ext, sale
