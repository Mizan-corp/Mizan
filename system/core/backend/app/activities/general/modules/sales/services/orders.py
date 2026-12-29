"""A completed website order is a sale (M2-20, ADR-022 D4).

Completing an order makes its invoice here, so the reports, the books and the plan's count read it like any
other sale. What it doesn't do again:
- stock: the goods left when the order was taken on (storefront/service.py), at the cost each line kept;
- money: the customer pays the courier or the shop, so it is one payment line `cod`, "to collect", and no
  drawer.
Taking the order back cancels the invoice and leaves the goods out: they come back if the order is then
cancelled. Completing it again makes a new invoice. An order never has two live ones (`uq_sales_order`).

These listen to the order's events (listeners.py) and run in its transaction: refusing here leaves the order
where it was. While this module is off, the events are refused too (`needed`). Orders completed before M2-20 have no
invoice and none is made for them.
"""
from decimal import Decimal

from sqlalchemy import event, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.sales.models.sale import Sale, SaleItem, SaleSource, SaleStatus
from app.activities.general.modules.sales.services import checks
from app.activities.general.modules.sales.services import sales as sales_service
from app.core.exceptions import BusinessError, ConflictError
from app.framework import stages
from app.framework.events import needed
from app.framework.hooks import emit
from app.platform.tenancy.context import bound_tenant_id

COD = "cod"  # a payment still to collect: from the courier, or at pickup
_CENT = Decimal("0.01")
RECORD = "website_order"  # its stages (app/framework/stages.py)
ENTITY, BY_HAND, BY_HAND_UNDONE = "site_order", "sale_by_hand", "sale_by_hand_undone"  # in the activity trail
_SALES_FROM_ORDERS = "v181_sales_from_orders"  # the release since which a completed order has an invoice


async def _live_invoice(db: AsyncSession, order_id) -> Sale | None:
    return (await db.execute(select(Sale).where(Sale.order_id == order_id, Sale.status != SaleStatus.cancelled)
                             .with_for_update())).scalar_one_or_none()


async def on_site_order_completing(db: AsyncSession, **_) -> None:
    """A new order going straight to a done stage: its balances are locked, its goods leave next and its invoice comes
    after them. The invoice's number is held now, in its turn (stock.lock_balances)."""
    from app.platform.archive.numbering import hold

    await hold(db, "INV")


async def _left_from(db: AsyncSession, order_id):
    """The warehouse the order's goods left."""
    return await db.scalar(text(
        "SELECT warehouse_id FROM stock_movements WHERE tenant_id = :t AND ref_id = :o AND ref_type = 'site_order' "
        "ORDER BY created_at DESC LIMIT 1"), {"t": bound_tenant_id(), "o": order_id})


@needed("فاتورة الطلب بتتعمل منها", "it makes the order's invoice")
async def on_site_order_completed(db: AsyncSession, *, order, user_id=None, warehouse_id=None, **_) -> None:
    """The order's invoice: its lines and prices as the visitor bought them, its discount and delivery.
    `warehouse_id` is used when no stock moved."""
    from app.platform.archive.models import ArchivedDocument, DocType
    from app.platform.settings import vat

    if await _live_invoice(db, order.id) is not None:
        return
    gone = [i.product_name for i in order.items if i.product_id is None]
    if gone:  # only sample products are ever deleted, and no longer once ordered
        raise ConflictError(f"صنف في الطلب اتمسح من المخزون: {'، '.join(gone)}. الطلب ما ينفعش يتحسب كفاتورة.")
    warehouse_id = await _left_from(db, order.id) or warehouse_id
    if warehouse_id is None:
        raise ConflictError("حدد المخزن اللي بضاعة طلبات الموقع بتطلع منه الأول")

    settings = await vat.vat_settings(db)
    fee = vat.line_tax(order.delivery_fee, "standard", settings.registered, True)
    sale = Sale(invoice_number=await sales_service._invoice_number(db), tenant_id=order.tenant_id,
                source=SaleSource.website, order_id=order.id, warehouse_id=warehouse_id, cashier_id=user_id,
                created_by=user_id, status=SaleStatus.confirmed, discount_amount=order.discount_amount or 0,
                payment_method=COD, delivery_fee=fee.gross, delivery_tax=fee.tax)
    db.add(sale)
    await db.flush()
    amounts, lines = [], []
    for i in order.items:
        full = Decimal(str(i.quantity)) * Decimal(str(i.unit_price))
        amounts.append(Decimal(str(i.total_price)))
        lines.append(SaleItem(sale_id=sale.id, product_id=i.product_id, qty=i.quantity, unit_price=i.unit_price,
                              unit_cost=i.unit_cost or 0, discount=(full - amounts[-1]).quantize(_CENT)))
    db.add_all(lines)
    await db.flush()
    # The till's own rules (a pharmacy's prescription) hold for an order's invoice as for any other.
    await emit("pos.before_confirm", db, sale=sale, lines=lines, order=order)
    await emit("pos.after_confirm", db, sale=sale, lines=lines)
    sale.total = sum((Decimal(str(i.qty)) * Decimal(str(i.unit_price)) for i in lines), Decimal("0")).quantize(_CENT)
    sale.net_total = Decimal("0")
    # A website order's prices are what the visitor pays: its VAT is inside them, whatever the shop's own setting.
    await sales_service._apply_vat(db, sale, lines, amounts=amounts, inclusive=True)
    sale.net_total += fee.gross
    sale.tax_amount += fee.tax
    await sales_service._add_payment(db, sale.id, COD, sale.net_total)
    sale.paid_amount = sale.net_total

    db.add(ArchivedDocument(doc_number=sale.invoice_number, doc_type=DocType.sale_invoice, amount=sale.net_total,
                            ref_id=sale.id, created_by=user_id,
                            metadata_={"items_count": len(lines), "mode": "retail", "order": order.order_number}))
    await sales_service._audit(db, await checks.load_actor(db, user_id), "sale", "create", sale.id,
                               {"invoice_number": sale.invoice_number, "order": order.order_number,
                                "net_total": str(sale.net_total)},
                               f"فاتورة {sale.invoice_number} من طلب الموقع {order.order_number}", sale.warehouse_id)
    hooks = await sales_service._sale_event(db, "sale.confirmed", sale, lines, user_id=user_id)
    if hooks:  # the order's own request commits; the webhooks go out after that
        event.listen(db.sync_session, "after_commit", lambda _s: sales_service._send(hooks), once=True)


@needed("فاتورة الطلب بتتلغي منها", "it cancels the order's invoice")
async def on_site_order_reopened(db: AsyncSession, *, order, user_id=None, **_) -> None:
    """The order is no longer complete: its invoice is cancelled. Not once goods of it were returned: the
    return already put them back and refunded them."""
    sale = await _live_invoice(db, order.id)
    if sale is None:
        return
    if Decimal(str(sale.returns_total or 0)) > 0:
        raise BusinessError(f"فاتورة الطلب {sale.invoice_number} عليها مرتجع، فالطلب ما يرجعش خطوة. كمّل المرتجع من الفاتورة.")
    await sales_service.cancel_sale(db, sale.id, user_id, of_order=True)


async def without_invoice(db: AsyncSession, order_id=None) -> list[dict]:
    """The orders completed with no invoice, the last first (`order_id`: that one, if it is among them). Until `needed`
    refused it, an order completed while this module was off made none, and nobody was told. One whose sale the shop
    recorded itself says who said so and when. Those completed before M2-20 aren't here: the books have them."""
    done = [st["id"] for st in await stages.stages_for(db, RECORD) if st["kind"] == "done"]
    rows = await db.execute(text("""
        SELECT o.id, o.order_number, o.customer_name, o.total_amount, done.at AS completed_at,
               said.user_name AS by_hand_by, said.created_at AS by_hand_at
          FROM storefront_orders o
          JOIN LATERAL (SELECT max(e.created_at) AS at FROM record_stage_events e
                         WHERE e.tenant_id = o.tenant_id AND e.record = :record AND e.record_id = o.id AND e.to_stage = ANY(:done)) done ON true
          LEFT JOIN LATERAL (SELECT a.action_type, a.user_name, a.created_at FROM audit_log a
                              WHERE a.tenant_id = o.tenant_id AND a.entity_type = :entity AND a.entity_id = o.id AND a.action_type IN (:by_hand, :undone)
                              ORDER BY a.created_at DESC LIMIT 1) said ON said.action_type = :by_hand
         WHERE o.tenant_id = :t AND o.status = ANY(:done) AND (CAST(:o AS uuid) IS NULL OR o.id = :o)
           AND NOT EXISTS (SELECT 1 FROM sales s WHERE s.order_id = o.id AND s.status <> 'cancelled')
           AND done.at > (SELECT applied_at FROM schema_migrations WHERE id = :since)
         ORDER BY done.at DESC"""),
        {"t": bound_tenant_id(), "o": order_id, "record": RECORD, "done": done, "since": _SALES_FROM_ORDERS,
         "entity": ENTITY, "by_hand": BY_HAND, "undone": BY_HAND_UNDONE})
    return [dict(r._mapping) for r in rows]


async def _one_without_invoice(db: AsyncSession, order_id):
    """That order, locked, and its row above."""
    from app.platform.site.orders import locked_order

    order = await locked_order(db, bound_tenant_id(), order_id)
    found = await without_invoice(db, order.id)
    if not found:
        raise ConflictError("الطلب ده ليه فاتورة، أو لسه ما اكتملش. حدّث الصفحة.")
    return order, found[0]


async def make_invoice(db: AsyncSession, order_id, user_id) -> Sale:
    """The invoice of one of those orders, made when someone asks for it and dated that day."""
    order, row = await _one_without_invoice(db, order_id)
    if row["by_hand_at"]:
        raise ConflictError("بيع الطلب ده متسجل باليد. لو محتاج فاتورة، رجّعه للقايمة الأول.")
    await on_site_order_completed(db, order=order, user_id=user_id)
    sale = await _live_invoice(db, order.id)
    await db.commit()
    return sale


async def recorded_by_hand(db: AsyncSession, order_id, user_id, *, yes: bool) -> dict:
    """The shop recorded the order's sale itself, so it needs no invoice; or it didn't after all. The activity trail
    keeps each word with who and when, and the last one counts."""
    order, row = await _one_without_invoice(db, order_id)
    if bool(row["by_hand_at"]) != yes:
        await sales_service._audit(db, await checks.load_actor(db, user_id), ENTITY, BY_HAND if yes else BY_HAND_UNDONE, order.id, None,
                                   f"طلب الموقع {order.order_number}: " + ("بيعه متسجل باليد، من غير فاتورة" if yes else "رجع لقايمة الطلبات اللي من غير فاتورة"))
        await db.flush()
        row = (await without_invoice(db, order.id))[0]
        await db.commit()
    return row
