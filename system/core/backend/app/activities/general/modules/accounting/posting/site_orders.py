"""Posting rules for website orders (ADR-020 P2-D5): an order reaches the books when it completes.

Order completed (source 'site_order', event 'complete'), one entry, dated the day it completes:
    Dr  cash on delivery to collect (the order's total: the customer pays the courier or the shop)
    Cr  sales (the lines after VAT and after the order's discount)
    Cr  delivery income (the fee after VAT)
    Cr  VAT output (the lines' and the fee's VAT; none when the workspace isn't VAT-registered)
    Dr  cost of goods sold / Cr inventory, at the cost the lines left stock at when the order was
        confirmed (StorefrontOrderItem.unit_cost x quantity)
The same accounts and the same VAT rule as a sale (posting/sales.py, platform/settings/vat.py). A
website order's prices are what the visitor pays, so its VAT is always inside them, and the fee is
a standard-rated service.

Order taken back from completed (cancelled after delivery, or moved back a step): the reversing
entry. Completing it again posts a new entry; each round has its own source id
(services/posting.active_source), so completing twice in a row never posts twice.
"""
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.accounting.posting.common import role, tenant_of
from app.activities.general.modules.accounting.services.posting import active_source, cr, dr, post, reverse, today

SOURCE = "site_order"
EVENT = "complete"


def _d(v) -> Decimal:
    return Decimal(str(v or 0)).quantize(Decimal("0.01"))


async def completion_lines(db: AsyncSession, tid, order) -> list:
    """The entry's lines for `order` (also what the tests and a dry run read)."""
    from app.platform.settings.vat import document_taxes, line_tax, product_tax_codes, vat_settings

    settings = await vat_settings(db)
    items = list(order.items or [])
    codes = await product_tax_codes(db, [i.product_id for i in items if i.product_id is not None])
    taxes = document_taxes([(_d(i.total_price), codes.get(i.product_id)) for i in items],
                           _d(order.discount_amount), settings, inclusive=True)
    fee = line_tax(_d(order.delivery_fee), "standard", settings.registered, True)
    sales = sum((t.net for t in taxes), Decimal("0"))
    vat = sum((t.tax for t in taxes), Decimal("0")) + fee.tax
    total = sales + vat + fee.net
    lines = [dr(await role(db, tid, "cod_receivable"), total), cr(await role(db, tid, "sales"), sales)]
    if fee.net:
        lines.append(cr(await role(db, tid, "delivery_income"), fee.net))
    if vat:
        lines.append(cr(await role(db, tid, "vat_output"), vat))
    cost = sum((_d(Decimal(str(i.unit_cost)) * Decimal(str(i.quantity))) for i in items
                if i.product_id is not None and i.unit_cost is not None), Decimal("0"))
    if cost > 0:
        lines += [dr(await role(db, tid, "cogs"), cost), cr(await role(db, tid, "inventory"), cost)]
    return lines


async def on_site_order_completed(db: AsyncSession, *, order, user_id=None, **_) -> None:
    tid = tenant_of(order)
    await db.flush()
    entry, source_id = await active_source(db, tid, SOURCE, str(order.id), EVENT)
    if entry is not None:
        return
    await post(db, tid, SOURCE, source_id, EVENT, today(), await completion_lines(db, tid, order),
               memo=f"طلب موقع {order.order_number}", user_id=user_id)


async def on_site_order_reopened(db: AsyncSession, *, order, user_id=None, **_) -> None:
    tid = tenant_of(order)
    entry, _source_id = await active_source(db, tid, SOURCE, str(order.id), EVENT)
    if entry is not None:
        await reverse(db, entry, user_id=user_id, memo=f"رجوع طلب موقع {order.order_number} بعد التسليم")
