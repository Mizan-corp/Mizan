"""Posting rules for stock adjustments and damage (ADR-014 D3, step 3), and opening stock.

Stock adjusted (source 'stock_movement', event 'adjust'), dated today, valued at the movement's
unit cost (the product's average cost when none was given, see inventory stock._movement_cost):
    written off (adjustment out, damage): Dr inventory shortage and damage / Cr inventory
    lost on a transfer:                   Dr goods lost in transfer / Cr inventory
    written up (adjustment in):           Dr inventory / Cr other income
    opening stock entered after the ledger's opening entry: Dr inventory / Cr opening balance equity
    a first count that found less than was recorded: Dr opening balance equity / Cr inventory
    (before it, the opening entry itself takes the stock in at average cost, so nothing is posted)
The first cost of a product that had none (`product.cost_found`): one entry, see on_cost_found.
Movements made together (a count of many products) share one entry.
Not posted here: purchases and sales (posted with their documents), purchase returns (with the
return), transfers between branches (one inventory account).

A stock reset (`stock.resetting`) is refused once any of the warehouse's movements is in the ledger
or the ledger has its opening entry (the stock is then part of the books).
"""
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.accounting.posting.common import AHEAD, role, tenant_of
from app.activities.general.modules.accounting.services.posting import active_source, cr, dr, post, today
from app.core.exceptions import ConflictError

KINDS = {"adjustment_in": "زيادة جرد", "adjustment_out": "نقص جرد", "damage": "بضاعة تالفة",
         "opening_stock": "رصيد افتتاحي للمخزون"}
# Goods received after a count that already had them go out again (inventory/transfers): off what it was posted to.
COUNTED = {"transfer_first_count": "opening_equity", "transfer_counted": "other_income", "transfer_lost": "transfer_loss"}
CREDIT_ROLE = {"adjustment_in": "other_income", "opening_stock": "opening_equity"}


def _written_off(mv) -> str:
    """What a write-off is posted to. A first count that found less than was recorded puts the opening stock right."""
    return "opening_equity" if mv.first_count else COUNTED.get(mv.ref_type, "inventory_loss")


async def _opening_in_force(db: AsyncSession, tid) -> bool:
    entry, _ = await active_source(db, tid, "opening", "opening", "opening")
    return entry is not None


async def on_stock_adjusted(db: AsyncSession, *, movements, user_id=None, **_) -> None:
    """One entry for movements made together in one branch, a line pair per kind; its source is the first
    of them that it values."""
    posted, values = [], {}
    for mv in movements:
        kind = str(mv.movement_type).split(".")[-1]
        value = (Decimal(str(mv.qty or 0)) * Decimal(str(mv.unit_cost or 0))).quantize(Decimal("0.01"))
        if kind in KINDS and value > 0:
            posted.append((mv, kind, value))
    if not posted:
        return
    tid = tenant_of(posted[0][0])
    against = {mv.id: CREDIT_ROLE.get(kind) or _written_off(mv) for mv, kind, _ in posted}
    at_opening = [p for p in posted if against[p[0].id] == "opening_equity"]
    if at_opening and not await _opening_in_force(db, tid):
        posted = [p for p in posted if p not in at_opening]
        if not posted:
            return
    for mv, kind, value in posted:
        key = kind, against[mv.id]
        values[key] = values.get(key, Decimal("0")) + value
    inventory, lines = await role(db, tid, "inventory"), []
    for (kind, name), value in values.items():
        other = await role(db, tid, name)
        lines += [dr(inventory, value), cr(other, value)] if kind in CREDIT_ROLE else [dr(other, value), cr(inventory, value)]
    first, notes = posted[0][0], {mv.note for mv, _, _ in posted}
    memo = [" + ".join(dict.fromkeys(KINDS["opening_stock" if name == "opening_equity" else kind] for kind, name in values)), *(n for n in notes if n and len(notes) == 1)]
    if len(posted) > 1:
        memo.append(f"عدد الأصناف: {len(posted)}")
    await post(db, tid, "stock_movement", first.id, "adjust", today(), lines, memo=" — ".join(memo),
               warehouse_id=first.warehouse_id, user_id=user_id or first.created_by)


async def on_cost_found(db: AsyncSession, *, costs, movements, on_hand, user_id=None, **_) -> None:
    """Products that moved without a cost got one: one entry, dated today, brings the ledger to where it would
    be had the cost been known. Per branch, at that cost:
        Dr  inventory: what is on hand, and what left for a record that has no invoice yet (reports.goods_out)
        Dr  cost of goods sold: what was sold, less what came back, on invoices the ledger has
        Dr  inventory shortage and damage, goods lost in transfer / Cr other income: what was written off or up since the books began
        Cr  opening balance equity: all of that, which is what was there without a cost
    Before the ledger's opening entry the sales and write-offs come out of inventory instead: that entry
    takes the stock in at its new cost. Its source is one of the movements (event 'cost')."""
    tid = tenant_of()
    opened, _source = await active_source(db, tid, "opening", "opening", "opening")
    kept_since = await db.scalar(text("SELECT MIN(created_at) FROM acc_accounts WHERE tenant_id = :t"), {"t": tid})
    invoiced = set((await db.execute(text(
        "SELECT source_id FROM acc_entries WHERE tenant_id = :t AND source_type IN ('sale', 'sale_return') AND source_id = ANY(:ids)"),
        {"t": tid, "ids": list({m.sale_id for m in movements if m.sale_id})})).scalars())
    orders = {o.id: o for o in (await db.execute(text(
        "SELECT o.id, o.status, EXISTS (SELECT 1 FROM sales s JOIN acc_entries e ON e.tenant_id = :t AND e.source_type = 'sale' "
        "AND e.source_id = s.id WHERE s.tenant_id = :t AND s.status::text = 'confirmed' AND s.order_id = o.id) AS posted "
        "FROM storefront_orders o WHERE o.tenant_id = :t AND o.id = ANY(:ids)"),
        {"t": tid, "ids": list({m.ref_id for m in movements if m.ref_type in AHEAD})}))}
    sums: dict[tuple, Decimal] = {}

    def add(name: str, branch, amount: Decimal) -> None:
        sums[branch, name] = sums.get((branch, name), Decimal("0")) + amount

    for m in movements:
        value = Decimal(str(m.qty)) * Decimal(str(costs[m.product_id]))
        later = opened is not None and m.created_at > opened.created_at
        # Not the opening stock taken in with an uncounted sale, though it carries the invoice's id too.
        if m.kind in ("sale", "return_in"):
            out = value if m.kind == "sale" else -value
            order = orders.get(m.ref_id) if m.ref_type in AHEAD else None
            if m.sale_id in invoiced or (m.sale_id and later) or (order and order.posted):
                add("cogs", m.warehouse_id, out)
            elif opened is not None and m.ref_type in AHEAD and not m.sale_id and not (order and order.status == "completed"):
                add("inventory", m.warehouse_id, out)
        elif kept_since is None or m.created_at < kept_since:
            continue
        elif m.kind in ("adjustment_out", "damage"):
            if (name := _written_off(m)) != "opening_equity":
                add(name, m.warehouse_id, value)
        elif m.kind == "adjustment_in":
            add("other_income", m.warehouse_id, -value)
    if opened is not None:
        for b in on_hand:
            add("inventory", b.warehouse_id, Decimal(str(b.qty)) * Decimal(str(costs[b.product_id])))
    lines, against = [], "opening_equity" if opened is not None else "inventory"
    for branch in sorted({b for b, _ in sums}, key=str):
        left = Decimal("0")
        for name in ("inventory", "cogs", "inventory_loss", "transfer_loss", "other_income"):
            amount = sums.get((branch, name), Decimal("0")).quantize(Decimal("0.01"))
            left -= amount
            lines.append(_line(await role(db, tid, name), amount, branch))
        lines.append(_line(await role(db, tid, against), left, branch))
    names = (await db.execute(text("SELECT name FROM products WHERE tenant_id = :t AND id = ANY(:ids)"), {"t": tid, "ids": list(costs)})).scalars().all()
    await post(db, tid, "stock_movement", min(m.id for m in movements), "cost", today(), lines,
               memo="أول تكلفة لبضاعة اتحركت من غيرها — " + (names[0] if len(names) == 1 else f"عدد الأصناف: {len(names)}"), user_id=user_id)


def _line(account, amount: Decimal, branch):
    return (dr if amount >= 0 else cr)(account, abs(amount), warehouse_id=branch)


async def on_stock_resetting(db: AsyncSession, *, warehouse_id, movement_ids, **_) -> None:
    tid = tenant_of()
    if movement_ids and await db.scalar(text(
            "SELECT 1 FROM acc_entries WHERE tenant_id = :t AND source_type = 'stock_movement' "
            "AND source_id = ANY(:ids) LIMIT 1"), {"t": tid, "ids": list(movement_ids)}):
        raise ConflictError("لا يمكن تصفير مخزون هذا المخزن: بعض حركاته مُرحّلة في الدفاتر — "
                            "استخدم تسوية المخزون لتصحيح الكميات")
    if movement_ids and await _opening_in_force(db, tid):
        raise ConflictError("لا يمكن تصفير مخزون هذا المخزن بعد القيد الافتتاحي للدفاتر — "
                            "استخدم تسوية المخزون لتصحيح الكميات")
