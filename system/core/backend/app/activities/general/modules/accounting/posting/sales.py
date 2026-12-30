"""Posting rules for sales (ADR-014 D3): confirmed sales, return documents, cancellations.

Sale confirmed (source 'sale', event 'confirm'), one entry:
    Dr  each payment line's money account (drawer / safe / wallet / bank), or receivables
        with the customer as party for the part on credit
    Cr  sales (net of discounts and of VAT: the sum of the payment lines, which is the sale's
        net_total, less its tax_amount)
    Cr  VAT output (the sale's tax_amount, ADR-014 D6; none when the workspace isn't VAT-registered)
    Cr  delivery income (a website order's delivery_fee less its delivery_tax), out of the two above
    Dr  cost of goods sold / Cr inventory, at the lines' average cost (SaleItem.unit_cost x qty)
Return document (source 'sale_return', event 'confirm'):
    Dr  sales returns (without VAT), Dr VAT output (the return's tax_amount) / Cr each refund
        line's money account or receivables; Dr delivery income for a delivery fee refunded
    Dr  inventory / Cr cost of goods sold, at the cost the lines left at
Sale cancelled: the reversing entry of the sale's entry. Goods whose cost was found after it (event 'cost_undone'):
    Dr  inventory / Cr cost of goods sold, what they have in their product's first cost entry (posting/inventory.py)
"""
from decimal import Decimal
from types import SimpleNamespace

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.accounting.posting import site_orders
from app.activities.general.modules.accounting.posting.common import AHEAD, payment_account, role, shift_warehouse, tenant_of, undo
from app.activities.general.modules.accounting.posting.inventory import first_cost_shares
from app.activities.general.modules.accounting.services.posting import cr, dr, find, post, today
from app.platform.tenancy.clock import local_date
from app.platform.tenancy.context import bound_tenant_id


async def _payments(db: AsyncSession, sale_id) -> list:
    return (await db.execute(text(
        "SELECT method, wallet_id, safe_id, SUM(amount) AS amount FROM sale_payments "
        "WHERE tenant_id = :tid AND sale_id = :id "
        "GROUP BY method, wallet_id, safe_id ORDER BY method"), {"tid": bound_tenant_id(), "id": sale_id})).all()


async def _payments_before(db: AsyncSession, sale) -> list:
    """How a sale from before the opening entry was paid. One from before payments were kept says it in its own fields, as sales
    reads it when it gives the money back (`_payment_lines`). Cash that went through no drawer is in none: the opening entry
    counted it no more than bank money with no account named."""
    paid = await _payments(db, sale.id)
    if not any(p.amount > 0 for p in paid):
        method = "credit" if sale.is_credit else "wallet" if sale.wallet_id else sale.payment_method or "cash"
        paid = [SimpleNamespace(method=method, wallet_id=sale.wallet_id if method == "wallet" else None, safe_id=None, amount=sale.net_total)]
    if await db.scalar(text("SELECT EXISTS (SELECT 1 FROM drawer_transactions WHERE tenant_id = :tid AND ref_id = :id)"),
                       {"tid": bound_tenant_id(), "id": sale.id}):
        return paid
    return [SimpleNamespace(method="bank", wallet_id=None, safe_id=None, amount=p.amount) if p.method == "cash" and not p.safe_id else p for p in paid]


async def _cost(db: AsyncSession, sale_id) -> Decimal:
    return Decimal(str(await db.scalar(text(
        "SELECT COALESCE(SUM(qty * COALESCE(unit_cost, 0)), 0) FROM sale_items WHERE tenant_id = :tid AND sale_id = :id"),
        {"tid": bound_tenant_id(), "id": sale_id}) or 0)).quantize(Decimal("0.01"))


async def _money_lines(db, tid, doc, payments, *, debit: bool, bank=None) -> tuple[list, Decimal]:
    wh = await shift_warehouse(db, doc.shift_id) or doc.warehouse_id
    out, total = [], Decimal("0")
    for p in payments:
        amount = Decimal(str(p.amount or 0))
        if amount <= 0:
            continue
        total += amount
        if p.method == "credit":
            account = await role(db, tid, "receivables")
            party = {"party_type": "customer", "party_id": doc.customer_id}
        else:
            account = await payment_account(db, tid, p.method, safe_id=p.safe_id, wallet_id=p.wallet_id, drawer_warehouse=wh, bank=bank)
            party = {}
        out.append((dr if debit else cr)(account, amount, warehouse_id=doc.warehouse_id, **party))
    return out, total


def _delivery(doc) -> Decimal:
    """A document's delivery fee without its VAT."""
    return Decimal(str(doc.delivery_fee or 0)) - Decimal(str(doc.delivery_tax or 0))


async def _sale_lines(db: AsyncSession, tid, sale, bank=None) -> list:
    """`bank`: only for a sale from before the opening entry that is cancelled after it (common.undo)."""
    paid = await (_payments_before(db, sale) if bank else _payments(db, sale.id))
    lines, revenue = await _money_lines(db, tid, sale, paid, debit=True, bank=bank)
    tax = Decimal(str(sale.tax_amount or 0))
    delivery = _delivery(sale)
    lines.append(cr(await role(db, tid, "sales"), revenue - tax - delivery))
    if delivery:
        lines.append(cr(await role(db, tid, "delivery_income"), delivery))
    if tax:
        lines.append(cr(await role(db, tid, "vat_output"), tax))
    cost = await _cost(db, sale.id)
    if cost > 0:
        lines += [dr(await role(db, tid, "cogs"), cost), cr(await role(db, tid, "inventory"), cost)]
    return lines


async def on_sale_confirmed(db: AsyncSession, *, sale, user_id=None, **_) -> None:
    tid = tenant_of(sale)
    await db.flush()
    if sale.order_id:
        await site_orders.replace_entry(db, tid, sale.order_id, user_id)
    # One made without a connection is entered on the day it was made (sales/services/sold_at.py).
    on = local_date(sale.sold_offline_at) if sale.sold_offline_at else today()
    await post(db, tid, "sale", sale.id, "confirm", on, await _sale_lines(db, tid, sale), memo=f"فاتورة مبيعات {sale.invoice_number}",
               warehouse_id=sale.warehouse_id, user_id=user_id or sale.created_by)


async def on_sale_returned(db: AsyncSession, *, sale, returned=None, user_id=None, **_) -> None:
    if returned is None:
        return
    ret = returned
    tid = tenant_of(ret)
    await db.flush()
    lines, refunded = await _money_lines(db, tid, ret, await _payments(db, ret.id), debit=False)
    tax = Decimal(str(ret.tax_amount or 0))
    delivery = _delivery(ret)
    lines.append(dr(await role(db, tid, "sales_returns"), refunded - tax - delivery))
    if delivery:
        lines.append(dr(await role(db, tid, "delivery_income"), delivery))
    if tax:
        lines.append(dr(await role(db, tid, "vat_output"), tax))
    cost = await _cost(db, ret.id)
    if cost > 0:
        lines += [dr(await role(db, tid, "inventory"), cost), cr(await role(db, tid, "cogs"), cost)]
    await post(db, tid, "sale_return", ret.id, "confirm", today(), lines,
               memo=f"مرتجع مبيعات {ret.invoice_number} من {sale.invoice_number}",
               warehouse_id=ret.warehouse_id, user_id=user_id or ret.created_by)


async def on_sale_cancelled(db: AsyncSession, *, sale, user_id=None, **_) -> None:
    tid = tenant_of(sale)
    # One made without a connection wasn't in the opening entry until it arrived.
    await undo(db, tid, "sale", sale.id, "confirm", made_at=sale.received_at or sale.created_at, lines=lambda bank: _sale_lines(db, tid, sale, bank),
               memo=f"إلغاء فاتورة {sale.invoice_number}", warehouse_id=sale.warehouse_id, user_id=user_id)
    await _cost_found_since(db, tid, sale, user_id)


async def _cost_found_since(db: AsyncSession, tid, sale, user_id) -> None:
    """A cancelled sale whose goods had no cost when it was posted, and took one since: its own entry never held it, so what they
    have in their product's shared entry comes out of the cost of goods sold too. A website order's goods left with the order."""
    of_order = " OR (ref_id = :o AND ref_type = ANY(:ahead))" if sale.order_id else ""
    left = (await db.execute(text(
        "SELECT id FROM stock_movements WHERE tenant_id = :t AND cost_found_at IS NOT NULL AND movement_type IN ('sale', 'return_in') "
        f"AND (sale_id = :s{of_order})"), {"t": tid, "s": sale.id, **({"o": sale.order_id, "ahead": list(AHEAD)} if sale.order_id else {})})).scalars().all()
    if not left:
        return
    own, back = await find(db, tid, "sale", sale.id, "confirm"), {}
    for mv in await first_cost_shares(db, tid, left):
        if own.created_at < mv.cost_found_at if own else mv.opened:
            back[mv.warehouse_id] = back.get(mv.warehouse_id, Decimal("0")) + (mv.value if mv.kind == "sale" else -mv.value)
    inventory, cogs = await role(db, tid, "inventory"), await role(db, tid, "cogs")
    lines = [line for branch, value in back.items() for line in (dr(inventory, value, warehouse_id=branch), cr(cogs, value, warehouse_id=branch))]
    await post(db, tid, "sale", sale.id, "cost_undone", today(), lines, memo=f"إلغاء فاتورة {sale.invoice_number}: تكلفة بضاعة اتعرفت بعدها",
               warehouse_id=sale.warehouse_id, user_id=user_id)
