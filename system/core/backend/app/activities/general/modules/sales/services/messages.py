"""Sales: the ready WhatsApp message about an invoice or a quotation, in Arabic and in English.

A person sends it, from the shop's own WhatsApp: the screen opens the chat with the text written. It
doesn't say a file is attached: the document has no public link, so whoever sends it attaches the PDF.
"""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.contacts.models.party import Customer
from app.activities.general.modules.sales.models.sale import Sale
from app.core.language import customer_lang
from app.platform.settings import countries
from app.platform.settings.countries import money
from app.platform.settings.countries.phone import wa_digits
from app.platform.settings.shop_name import shop_of


def write(kind: str, number: str, total: str, name: str, shop: str, lang: str) -> dict[str, str]:
    """Each message about it, by id."""
    if lang == "ar":
        hi = f"{f'أهلاً {name}' if name else 'أهلاً'}{f'، معاك {shop}' if shop else ''}."
        return {
            "invoice": f"{hi} دي فاتورتك رقم {number}، بإجمالي {total}. شكراً لتعاملك معانا.",
            "quotation": f"{hi} ده عرض السعر رقم {number}، بإجمالي {total}. لو مناسب ليك كلمنا هنا ونكمّل.",
            "general": f"{hi} بخصوص {'عرض السعر' if kind == 'quotation' else 'الفاتورة'} رقم {number}.",
        }
    hi = f"{f'Hello {name}' if name else 'Hello'}{f', this is {shop}' if shop else ''}."
    return {
        "invoice": f"{hi} This is your invoice {number}, {total} in total. Thank you for your business.",
        "quotation": f"{hi} This is our quotation {number}, {total} in total. If it suits you, message us here to go ahead.",
        "general": f"{hi} About {'quotation' if kind == 'quotation' else 'invoice'} {number}.",
    }


async def sale_messages(db: AsyncSession, sale_id: uuid.UUID) -> dict:
    """The number the chat opens on (None for a walk-in customer, or a number that isn't whole) and the
    messages, the one that says the most first."""
    sale, name, phone = (await db.execute(
        select(Sale, Customer.name, Customer.phone).outerjoin(Customer, Customer.id == Sale.customer_id).where(Sale.id == sale_id))).one()
    shop, country = await shop_of(db), await countries.workspace_country(db)
    kind = "quotation" if sale.status == "quotation" else "invoice"
    name = (name or "").strip()
    texts = {lang: write(kind, sale.invoice_number, money.format(money.exact(sale.net_total or 0), lang, country=country), name, shop["name"], lang)
             for lang in ("ar", "en")}
    number = wa_digits(phone, country)
    return {
        "whatsapp": number if number and 8 <= len(number) <= 15 else None,
        "lang": customer_lang(name) or "ar", "suggested": kind,
        "items": [{"id": k, "text": texts["ar"][k], "text_en": texts["en"][k]} for k in (kind, "general")],
    }
