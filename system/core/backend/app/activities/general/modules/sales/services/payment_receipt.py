"""The receipt for money taken before there is a bill (held.py), on the workspace's roll, from the shared parts
of a receipt (platform/printing/receipt.py). It says what the money is for and that it is no invoice; nothing on
it speaks of tax. What was paid in several ways at one press is one receipt, whichever of its payments is asked for."""
from __future__ import annotations

import re
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.sales.services.papers import WORDS as SALE_WORDS
from app.activities.general.modules.sales.services.papers import way
from app.platform.printing import receipt
from app.platform.printing.roll import receipt_words, roll_width
from app.platform.printing.sheet import Html, code, dec, h, shop_on_paper
from app.platform.tenancy.context import bound_tenant_id

WORDS = {
    "ar": {"title": "إيصال استلام مبلغ", "wrong": "ملغي، اتسجّل غلط", "all": "المدفوع", "back": "اترجع للعميل",
           "foot": "ده إيصال بالمبلغ، مش فاتورة.\nالمبلغ بيتخصم من الفاتورة لما تتعمل."},
    "en": {"title": "Payment receipt", "wrong": "CANCELLED, entered by mistake", "all": "Paid", "back": "Given back",
           "foot": "A receipt for the amount, not an invoice.\nIt comes off the invoice when it is made."},
}


async def payment_receipt(db: AsyncSession, payment_id: uuid.UUID, lang: str) -> str:
    p = (await db.execute(text("""
        SELECT p.*, COALESCE(p.name, c.name) AS customer, COALESCE(p.phone, c.phone) AS customer_phone, w.name AS wallet, b.name AS branch,
               u.full_name AS taker, 0 AS back
        FROM held_payments p LEFT JOIN customers c ON c.id = p.customer_id LEFT JOIN payment_wallets w ON w.id = p.wallet_id
        LEFT JOIN warehouses b ON b.id = p.warehouse_id LEFT JOIN users u ON u.id = p.created_by
        WHERE p.tenant_id = :tid AND p.id = :id"""), {"tid": bound_tenant_id(), "id": payment_id})).mappings().one()
    ways = [p] if p["cancelled_at"] else (await db.execute(text("""
        SELECT p.method, p.amount, w.name AS wallet,
               (SELECT COALESCE(SUM(x.amount), 0) FROM held_uses x WHERE x.tenant_id = :tid AND x.payment_id = p.id AND x.kind = 'back') AS back
        FROM held_payments p LEFT JOIN payment_wallets w ON w.id = p.wallet_id
        WHERE p.tenant_id = :tid AND p.request = :request AND p.cancelled_at IS NULL ORDER BY p.line"""),
        {"tid": bound_tenant_id(), "request": p["request"]})).mappings().all()
    w, sale, shop, width = WORDS[lang], SALE_WORDS[lang], await shop_on_paper(db, lang, black=True), await roll_width(db)
    who = " · ".join(x for x in (h(p["customer"]), code(p["customer_phone"]) if p["customer_phone"] else "") if x)
    # Paid before the shop had Mizan: on that day, and not into the hands of who wrote it down.
    before = p["paid_on"] and f"{p['paid_on']:%d/%m/%Y}"
    at = (before,) if before else (receipt.moment(p["created_at"], lang), f"<bdi>{h(p['taker'])}</bdi>" if p["taker"] else "")
    under = (Html(" · ".join(x for x in at if x)), p["branch"],
             Html(f"{h(sale['customer'])}: {who}") if who else "")
    label = re.sub(r"\b[A-Z]+-\d+\b", lambda number: code(number[0]), h(p["label"]))  # a document's number isn't cut in two
    return receipt.page(
        shop, w["title"], "", receipt.heading(shop, (await receipt_words(db, lang))[0]),
        receipt.about(w["title"], under=under, void=w["wrong"] if p["cancelled_at"] else ""),
        Html(f'<ul class="items"><li><b dir="auto">{label}</b></li></ul>'),
        receipt.sums(shop, [], w["all"] if before or len(ways) > 1 else way(sale["paid"], p["method"], p["wallet"]), sum(dec(x["amount"]) for x in ways),
                     [(way(sale["how"], x["method"], x["wallet"]), dec(x["amount"])) for x in ways if len(ways) > 1]
                     + ([(w["back"], back)] if (back := sum(dec(x["back"]) for x in ways)) else [])),
        receipt.foot(w["foot"], "", width), width=width)
