"""Posting rules for stock adjustments and damage (ADR-014 D3, step 3), and opening stock.

Stock adjusted (source 'stock_movement', event 'adjust'), dated today, valued at the movement's
unit cost (the product's average cost when none was given, see inventory stock._movement_cost):
    written off (adjustment out, damage): Dr inventory shortage and damage / Cr inventory
    written up (adjustment in):           Dr inventory / Cr other income
    opening stock entered after the ledger's opening entry: Dr inventory / Cr opening balance equity
    (before it, the opening entry itself takes the stock in at average cost, so nothing is posted)
Movements made together (a count of many products) share one entry.
Not posted here: purchases and sales (posted with their documents), purchase returns (with the
return), transfers between branches (one inventory account).

A stock reset (`stock.resetting`) is refused once any of the warehouse's movements is in the ledger
or the ledger has its opening entry (the stock is then part of the books).
"""
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.accounting.posting.common import role, tenant_of
from app.activities.general.modules.accounting.services.posting import active_source, cr, dr, post, today
from app.core.exceptions import ConflictError

KINDS = {"adjustment_in": "زيادة جرد", "adjustment_out": "نقص جرد", "damage": "بضاعة تالفة",
         "opening_stock": "رصيد افتتاحي للمخزون"}
CREDIT_ROLE = {"adjustment_in": "other_income", "opening_stock": "opening_equity"}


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
    if any(kind == "opening_stock" for _, kind, _ in posted) and not await _opening_in_force(db, tid):
        posted = [p for p in posted if p[1] != "opening_stock"]
        if not posted:
            return
    for _, kind, value in posted:
        values[kind] = values.get(kind, Decimal("0")) + value
    inventory, lines = await role(db, tid, "inventory"), []
    for kind, value in values.items():
        other = await role(db, tid, CREDIT_ROLE.get(kind, "inventory_loss"))
        lines += [dr(inventory, value), cr(other, value)] if kind in CREDIT_ROLE else [dr(other, value), cr(inventory, value)]
    first, notes = posted[0][0], {mv.note for mv, _, _ in posted}
    memo = [" + ".join(KINDS[k] for k in values), *(n for n in notes if n and len(notes) == 1)]
    if len(posted) > 1:
        memo.append(f"عدد الأصناف: {len(posted)}")
    await post(db, tid, "stock_movement", first.id, "adjust", today(), lines, memo=" — ".join(memo),
               warehouse_id=first.warehouse_id, user_id=user_id or first.created_by)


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
