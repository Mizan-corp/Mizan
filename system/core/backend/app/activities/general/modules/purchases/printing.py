"""The purchase order on A4, to send to the supplier: from the shared parts of a sheet
(platform/printing/sheet.py), in Arabic or English.

It says what was ordered at what cost. Once some of it arrived it also says how much, what that came to with
its VAT as stored on receipt, and what was paid with it. The notes for the supplier are the shop's own (settings.json)."""
from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.framework.loader import registry
from app.platform.printing import sheet
from app.platform.printing.sheet import Html, Line, code, dec, h
from app.platform.settings.vat import vat_settings
from app.platform.tenancy.context import bound_tenant_id

WORDS = {
    "ar": {"title": "أمر شراء", "to": "إلى المورد", "cash": "شراء نقدي", "deliver": "التسليم في", "cost": "سعر الشراء", "total": "الإجمالي",
           "cancelled": "ملغي", "partial": "اتستلم جزء منه", "received": "اتستلم يوم {day}", "got": "استلمنا {got} من {ordered}",
           "arrived": "قيمة اللي اتستلم", "vat": "منها ضريبة القيمة المضافة", "paid": "المدفوع",
           "for_you": "ملاحظات للمورد",
           "with_vat": "الأسعار شاملة ضريبة القيمة المضافة.", "without_vat": "الأسعار غير شاملة ضريبة القيمة المضافة.", "sign": "المسؤول عن الشراء"},
    "en": {"title": "Purchase order", "to": "To the supplier", "cash": "Cash purchase", "deliver": "Deliver to", "cost": "Cost", "total": "Total",
           "cancelled": "CANCELLED", "partial": "Partly received", "received": "Received on {day}", "got": "{got} of {ordered} received",
           "arrived": "Value received", "vat": "Of which VAT", "paid": "Paid",
           "for_you": "Notes for the supplier",
           "with_vat": "Prices include VAT.", "without_vat": "Prices don’t include VAT.", "sign": "Ordered by"},
}
MANY = 12  # lines from which they are set closer


async def document(db: AsyncSession, po_id: uuid.UUID, lang: str = "ar", *, dialog: bool = False) -> tuple[str, str]:
    """(the page, the order's number). `dialog`: it opens the print dialog once it is laid out."""
    lang = "en" if lang == "en" else "ar"
    w, ids = WORDS[lang], {"tid": bound_tenant_id(), "id": po_id}
    po = (await db.execute(text("""
        SELECT po.*, po.status::text AS status, s.name AS supplier, s.phone AS supplier_phone, s.address AS supplier_address,
               b.name AS branch, u.full_name AS buyer
        FROM purchase_orders po
        LEFT JOIN suppliers s ON s.id = po.supplier_id
        LEFT JOIN warehouses b ON b.id = po.warehouse_id
        LEFT JOIN users u ON u.id = po.created_by
        WHERE po.tenant_id = :tid AND po.id = :id"""), ids)).mappings().first()
    if not po:
        raise NotFoundError("أمر الشراء غير موجود")
    items = (await db.execute(text("""
        SELECT i.*, p.name, p.name_en, p.unit, p.barcode FROM purchase_order_items i JOIN products p ON p.id = i.product_id
        WHERE i.tenant_id = :tid AND i.po_id = :id ORDER BY i.line_no, p.name, i.id"""), ids)).mappings().all()
    shop, vat = await sheet.shop_on_paper(db, lang), await vat_settings(db)
    came = po["status"] in ("partial", "received")

    def got(i) -> str:
        if not came or dec(i["qty_received"]) == dec(i["qty_ordered"]):
            return ""
        return h(w["got"]).format(got=code(sheet.quantity(i["qty_received"])), ordered=code(sheet.quantity(i["qty_ordered"])))

    lines = [Line(name=(lang == "en" and i["name_en"]) or i["name"], qty=i["qty_ordered"], price=i["unit_cost"], unit=i["unit"],
                  code=i["barcode"] or "", note=Html(got(i))) for i in items]
    after = []
    if came:
        # As the order's own screen counts it (service._TOTAL_SQL): lines from before net_amount fall back to quantity × cost.
        value = sum((dec(i["qty_received"]) * dec(i["unit_cost"]) if i["net_amount"] is None else dec(i["net_amount"]) + dec(i["tax_amount"])
                     for i in items), Decimal("0"))
        after = [(w["arrived"], value)] + [(w[k], v) for k, v in (("vat", dec(po["tax_amount"])), ("paid", dec(po["amount_paid"]))) if v]

    status = {"partial": w["partial"], "received": w["received"].format(day=sheet.day(po["received_at"], lang)) if po["received_at"] else ""}
    inclusive = vat.prices_include_vat if po["prices_include_vat"] is None else po["prices_include_vat"]
    note = str((await registry.get_settings(db, "purchases"))["values"].get("supplier_note") or "").strip()
    words = "\n".join(x for x in (note, w["with_vat" if inclusive else "without_vat"] if vat.registered else "") if x)
    return sheet.page(
        shop, w["title"], po["po_number"],
        sheet.heading(shop, w["title"], po["po_number"], (sheet.day(po["created_at"], lang), po["buyer"]), tax_number=vat.registered,
                      # No mark on a draft: an order has no "sent" state, so the one the supplier gets is still a draft.
                      void=w["cancelled"] if po["status"] == "cancelled" else ""),
        sheet.party(w["to"], po["supplier"] or w["cash"],
                    (Html(" · ".join(x for x in (code(po["supplier_phone"]) if po["supplier_phone"] else "", h(po["supplier_address"])) if x)),),
                    (w["deliver"], po["branch"] or "", status.get(po["status"], ""))),
        sheet.lines(lines, lang, price=w["cost"], end=(
            sheet.sums(shop, (), w["total"], sum((dec(i.qty) * dec(i.price) for i in lines), Decimal("0")), after, po["notes"] or ""),
            sheet.foot(w["for_you"] if note else "", words, sign=w["sign"]))), many=len(lines) > MANY, dialog=dialog), po["po_number"]
