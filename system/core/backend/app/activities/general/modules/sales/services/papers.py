"""What a sale's papers say, read once: the A4 document (invoices.py) and the till's receipt (receipts.py) lay
out the same figures in the same words, so the two can't disagree.

Everything is what was stored with the sale: VAT and what is owed are never worked out again."""
from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field, replace
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.contacts import settlements
from app.core.exceptions import NotFoundError
from app.framework import printed
from app.platform.printing import sheet
from app.platform.printing.sheet import Html, Line, Shop, dec, h
from app.platform.tenancy.context import bound_tenant_id

WORDS = {
    "ar": {
        "invoice": "فاتورة", "tax_invoice": "فاتورة ضريبية", "quotation": "عرض سعر", "return": "مرتجع",
        "cancelled": "ملغاة", "draft": "مسودة", "to": "إلى", "for": "مقدم إلى", "from": "من", "walk_in": "عميل نقدي",
        "payment": "الدفع", "paid_in_full": "مدفوعة بالكامل", "still": "باقي", "original": "من فاتورة",
        "subtotal": "المجموع", "line_discounts": "خصم على الأصناف", "discount": "خصم على الفاتورة", "rounding": "خصم تقريب",
        "delivery": "التوصيل", "net": "الإجمالي قبل الضريبة", "vat": "ضريبة القيمة المضافة", "total": "الإجمالي",
        "paid_later": "اتدفع بعد كده", "returned": "مرتجع", "owed": "الباقي", "refund": "إجمالي المرتجع", "was_paid": "الفاتورة كانت مدفوعة: {ways}",
        "confirm": "عشان تأكد الطلب", "call": "كلمنا على {phone} وقول رقم العرض.",
        "money_back": "استلمت المبلغ", "sign": "توقيع العميل", "yes": "نعم", "exempt": "معفى من الضريبة", "rate": "ضريبة {rate}",
        "paid": {"cash": "مدفوع كاش", "wallet": "مدفوع على محفظة", "into": "مدفوع على {wallet}", "bank": "مدفوع بتحويل بنكي", "card": "مدفوع بالكارت", "cheque": "مدفوع بشيك",
                 "credit": "مدفوع من رصيده", "cod": "الدفع عند الاستلام", "held": "مدفوع قبل كده"},
        "how": {"cash": "كاش", "wallet": "محفظة", "into": "{wallet}", "bank": "تحويل بنكي", "card": "كارت", "cheque": "شيك", "credit": "من رصيده", "cod": "عند الاستلام", "held": "مدفوع قبل كده"},
        "owed_by": "باقي على {customer}", "customer": "العميل", "receipt": "فاتورة", "sample": "نموذج، مش إيصال",
        "temporary": "إيصال مؤقت", "temporary_void": "مش فاتورة. رقم الفاتورة هيطلع لما النت يرجع", "gross": "قبل الخصم", "less": "الخصم",
        "refunded": {"cash": "اترد كاش", "wallet": "اترد على المحفظة", "into": "اترد على {wallet}", "credit": "اتخصم من حساب العميل", "bank": "اترد بتحويل بنكي", "card": "اترد على الكارت",
                     "cheque": "اترد بشيك", "cod": "اتخصم من المطلوب عند الاستلام", "held": "محفوظ لك عندنا"},
    },
    "en": {
        "invoice": "Invoice", "tax_invoice": "Tax invoice", "quotation": "Quotation", "return": "Return",
        "cancelled": "CANCELLED", "draft": "DRAFT", "to": "To", "for": "For", "from": "From", "walk_in": "Walk-in customer",
        "payment": "Payment", "paid_in_full": "Paid in full", "still": "Still owed", "original": "From invoice",
        "subtotal": "Subtotal", "line_discounts": "Line discounts", "discount": "Invoice discount", "rounding": "Rounded off",
        "delivery": "Delivery", "net": "Before VAT", "vat": "VAT", "total": "Total",
        "paid_later": "Paid later", "returned": "Returned", "owed": "Still owed", "refund": "Refund total", "was_paid": "The invoice was paid by: {ways}",
        "confirm": "To confirm", "call": "Call {phone} with the quotation number.",
        "money_back": "Refund received", "sign": "Customer’s signature", "yes": "Yes", "exempt": "VAT exempt", "rate": "VAT {rate}",
        "paid": {"cash": "Paid in cash", "wallet": "Paid to a wallet", "into": "Paid to {wallet}", "bank": "Paid by bank transfer", "card": "Paid by card", "cheque": "Paid by cheque",
                 "credit": "Paid from account credit", "cod": "Payment on delivery", "held": "Paid before"},
        "how": {"cash": "Cash", "wallet": "Wallet", "into": "{wallet}", "bank": "Bank transfer", "card": "Card", "cheque": "Cheque", "credit": "From account credit", "cod": "On delivery", "held": "Paid before"},
        "owed_by": "Owed by {customer}", "customer": "Customer", "receipt": "Receipt", "sample": "SAMPLE, not a receipt",
        "temporary": "Temporary receipt", "temporary_void": "Not an invoice. Its number is given once the connection is back", "gross": "Before discount", "less": "Discount",
        "refunded": {"cash": "Refunded in cash", "wallet": "Refunded to the wallet", "into": "Refunded to {wallet}", "credit": "Taken off the account",
                     "bank": "Refunded by bank transfer", "card": "Refunded to the card", "cheque": "Refunded by cheque", "cod": "Taken off what is due on delivery", "held": "Kept for you with us"},
    },
}
NONE = Decimal("0")


@dataclass(frozen=True)
class Paper:
    """A sale as its papers tell it, in one language."""
    lang: str
    kind: str                    # invoice, tax_invoice, quotation or return: a word of WORDS
    number: str
    at: object
    seller: str = ""
    branch: str = ""
    branch_address: str = ""     # the branch's own, printed instead of the shop's
    branch_phone: str = ""
    void: str = ""               # why it doesn't count: cancelled, draft, sample
    customer: str = ""
    phone: str = ""
    address: str = ""
    details: Html = Html("")     # the fields the workspace added to a sale
    notes: str = ""
    original: str = ""           # the invoice a return is of
    lines: list[Line] = field(default_factory=list)
    before: Decimal = NONE       # the lines at their full price
    line_less: Decimal = NONE    # taken off the lines
    less: Decimal = NONE         # taken off the invoice, its rounding apart
    rounding: Decimal = NONE
    delivery: Decimal = NONE
    total: Decimal = NONE
    tax: Decimal | None = None   # None when it was sold without VAT
    rate: str = ""               # «14%» when the whole sale has one
    ways: list[tuple] = field(default_factory=list)  # (method, amount, wallet): as it was paid at the time, "credit" from money he had here already; or given back
    later: Decimal = NONE        # paid since
    back: Decimal = NONE         # returned since
    refunds: list[tuple] = field(default_factory=list)  # what those returns gave back of a credit invoice's money, as `ways`
    on_account: bool = False
    owed: Decimal = NONE
    said: list[str] = field(default_factory=list)  # by the module whose record it was made for (framework/printed.py): a repair's warranty

    def closing(self, words: str | None) -> Html:
        """What stands at the foot of an invoice: what its module says, then the shop's own `words`."""
        return Html("\n".join([*(f"<b>{h(line)}</b>" for line in self.said), *([sheet.text(words)] if words else [])]))

    @property
    def w(self) -> dict:
        return WORDS[self.lang]

    @property
    def since(self) -> list[tuple]:
        """What happened to it after the sale: (its name, the amount)."""
        return [(name, value) for name, value in ((self.w["paid_later"], self.later), (self.w["returned"], -self.back),
                                                  *((way(self.w["refunded"], m, wallet), value) for m, value, wallet in self.refunds)) if value]


def at_branch(shop: Shop, p: Paper) -> Shop:
    """The shop as the branch that sold it heads its papers: with an address and a phone of its own, when it has them."""
    return replace(shop, address=p.branch_address or shop.address, phone=p.branch_phone or shop.phone)


async def _read(db: AsyncSession, sale_id: uuid.UUID) -> tuple[dict, list[dict], list[tuple], list[tuple]]:
    """The sale, its lines, its payments [(method, amount, wallet)], and what its returns gave back of them."""
    ids = {"tid": bound_tenant_id(), "id": sale_id}
    sale = (await db.execute(text("""
        SELECT sa.*, COALESCE(c.name, so.customer_name, sa.buyer_name) AS customer_name,
               COALESCE(c.phone, so.customer_phone, sa.buyer_phone) AS customer_phone,
               COALESCE(c.address, so.delivery_address) AS customer_address, w.name AS branch,
               w.address AS branch_address, w.phone AS branch_phone,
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
        GROUP BY 1, p.method, w.name ORDER BY p.method <> 'held', p.method, 4"""), ids)).all()
    return (dict(sale), [dict(i) for i in items], [(p.method, dec(p.amount), p.wallet) for p in moved if p.own],
            [(p.method, dec(p.amount), p.wallet) for p in moved if not p.own and p.method != "credit"])


async def _fields(db: AsyncSession, lang: str) -> tuple[list[dict], list[dict]]:
    """The workspace's fields of a sale's line and of a sale (ADR-006 phase 4), named in `lang`, less the
    sensitive ones (a patient's national ID): those are never printed."""
    from app.framework.fields import fields_for
    from app.framework.hooks import workspace_activity

    activity = await workspace_activity(db)

    def named(fields) -> list[dict]:
        return [{**f, "label": (lang == "en" and f.get("label_en")) or f.get("label") or f["key"]} for f in fields if not f["sensitive"]]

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


def way(words: dict, method: str, wallet: str | None) -> str:
    """How money moved: by the wallet's own name, when it has one. The safe or bank account it went into is the shop's own
    business: a customer's paper doesn't name it."""
    return words["into"].format(wallet=wallet) if wallet else words.get(method, method)


async def _paid_elsewhere(db: AsyncSession, return_id: uuid.UUID, w: dict) -> str:
    """On a return given back another way than the sale was paid: how that was. Out of another safe by the same way, the
    customer's paper says nothing: which safe is the shop's own business. Nor for a bill paid in shares: whose they were isn't said."""
    rows = (await db.execute(text("""
        SELECT DISTINCT p.of_method AS method, w.name AS wallet FROM sale_payments p LEFT JOIN payment_wallets w ON w.id = p.of_wallet_id
        WHERE p.tenant_id = :tid AND p.sale_id = :id AND (p.of_method <> p.method OR p.of_wallet_id <> p.wallet_id)
          AND NOT EXISTS (SELECT 1 FROM sale_payments s WHERE s.tenant_id = :tid AND s.sale_id = :id AND s.of_method = 'held') ORDER BY 1, 2"""), {"tid": bound_tenant_id(), "id": return_id})).all()
    return w["was_paid"].format(ways="، ".join(way(w["how"], r.method, r.wallet) for r in rows)) if rows else ""


def _notes(sale: dict) -> str:
    """What someone wrote on it. The line every return is given names its invoice, which stands at the top."""
    return re.sub(r"^مرتجع (كامل|جزئي) من \S+[\s,،]*", "", sale["notes"] or "") if sale["status"] == "returned" else sale["notes"] or ""


async def read(db: AsyncSession, sale_id: uuid.UUID, lang: str = "ar") -> Paper:
    lang = "en" if lang == "en" else "ar"
    w = WORDS[lang]
    sale, items, payments, refunds = await _read(db, sale_id)
    line_fields, sale_fields = await _fields(db, lang)
    status, returned = sale["status"], sale["status"] == "returned"
    taxed = any(i["tax_code"] for i in items)
    rates = {_rate(i, w) for i in items if i["tax_code"]}
    each = len(rates) > 1 or not dec(sale["tax_amount"])  # one rate stands beside the VAT itself; others, on their lines
    lines = [Line(name=(lang == "en" and i["name_en"]) or i["name"], qty=i["qty"], price=i["unit_price"], unit=i["unit"], less=i["discount"],
                  note=Html(" · ".join(x for x in (h(i["note"]), _extra(i["extra"], line_fields, lang), h(_rate(i, w)) if each and i["tax_code"] else "") if x)))
             for i in items]
    total = dec(sale["net_total"])
    before, off = sum((dec(i.qty) * dec(i.price) for i in lines), NONE), sum((dec(i.less) for i in lines), NONE)
    if returned and not sale["return_of"]:
        total = before - off  # an invoice marked returned: its net total is what was left of it
    rounding = dec(sale.get("rounding_amount"))
    ways, later, back, owed = payments if returned else [], NONE, NONE, NONE
    # A return takes what it gave back off what a credit invoice was paid: it has a line too, or the sums don't add up.
    refunds = refunds if status == "confirmed" and sale["is_credit"] else []
    if status == "confirmed":
        ways = [p for p in payments if p[0] != "credit"]
        paid, back = dec(sale["paid_amount"]), dec(sale["returns_total"])
        if sale["is_credit"] or len(ways) < len(payments):
            owed = max(NONE, total - back - paid)
        if payments:
            later = max(NONE, paid - sum((value for _, value, _ in ways), NONE) + sum((value for _, value, _ in refunds), NONE))
            if later and (his := min(later, dec(await settlements.from_his_credit(db, sale_id)))) > 0:
                ways, later = [*ways, ("credit", his, None)], later - his
        elif not sale["is_credit"]:
            ways = [(sale["payment_method"] or "cash", total, None)]  # from before the payment lines were kept
    was_paid = await _paid_elsewhere(db, sale_id, WORDS[lang]) if returned else ""
    said = await printed.lines(db, sale["from_module"], sale["from_record"], lang) if status == "confirmed" else []
    return Paper(
        said=said, lang=lang, kind={"quotation": "quotation", "returned": "return"}.get(status) or ("tax_invoice" if taxed else "invoice"),
        number=sale["invoice_number"], at=sale["created_at"], seller=sale["seller"] or "", branch=sale["branch"] or "",
        branch_address=sale["branch_address"] or "", branch_phone=sale["branch_phone"] or "",
        void=status if status in ("cancelled", "draft") else "", customer=sale["customer_name"] or "", phone=sale["customer_phone"] or "",
        address=sale["customer_address"] or "", details=_extra(sale["extra"], sale_fields, lang), notes=" — ".join(x for x in (_notes(sale), was_paid) if x),
        original=_original(sale) if returned else "", lines=lines, before=before, line_less=off, less=dec(sale["discount_amount"]) - rounding,
        rounding=rounding, delivery=dec(sale["delivery_fee"]), total=total, tax=dec(sale["tax_amount"]) if taxed else None,
        rate="" if each or not taxed else next(iter(rates)).rpartition(" ")[2],
        ways=ways, later=later, back=back, refunds=refunds, on_account=bool(sale["is_credit"]), owed=owed)


def quotation_words(paper: Paper, shop: sheet.Shop) -> tuple[str, Html] | None:
    """How to say yes to a quotation: (the heading, the words). None for a shop without a phone."""
    return (paper.w["confirm"], Html(h(paper.w["call"]).format(phone=sheet.code(shop.phone)))) if shop.phone else None
