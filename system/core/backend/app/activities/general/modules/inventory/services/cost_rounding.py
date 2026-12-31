"""What rounding leaves between the stock's worth and the amounts recorded for it.

A product's average is kept to four places, and every document to the piastre: 120 pieces at an average of 59.0083 leave at 59.01 each, and
the books have taken 0.21 more out of the stock than it was worth. Each movement keeps its part (`stock_movements.cost_rounding`, and
`product_cost_changes.cost_rounding`, written by stock.py). Once a night the shop's sum goes to the cost of goods sold, a row for each branch in
`cost_roundings`, so the stock account is worth what the stock is, and what a product's sales cost adds up to what was paid for it. A sale only
writes its own movement: no product waits to run out, and no till waits for another.

What is left is always everything the movements left less everything moved before: doing it twice moves nothing, and a night that didn't run, or
that the books refused (their month is closed), is made up by the next.
"""
from __future__ import annotations

import logging
import uuid
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models.stock import CostRounding
from app.core.exceptions import BusinessError
from app.framework.events import notify
from app.platform.tenancy.context import bind_tenant, bound_tenant_id, current_tenant_id

logger = logging.getLogger("mizan.inventory")
_CENT = Decimal("0.01")


async def left_over(db: AsyncSession) -> dict[uuid.UUID, Decimal]:
    """For each branch, what rounding left in the stock's recorded worth over what it is worth, and wasn't moved yet (below zero: under it)."""
    rows = await db.execute(text("""
        SELECT warehouse_id, SUM(v) AS v FROM (
            SELECT warehouse_id, cost_rounding AS v FROM stock_movements WHERE tenant_id = :t AND cost_rounding <> 0
            UNION ALL SELECT warehouse_id, cost_rounding FROM product_cost_changes WHERE tenant_id = :t AND cost_rounding <> 0
            UNION ALL SELECT warehouse_id, -amount FROM cost_roundings WHERE tenant_id = :t) x
         GROUP BY warehouse_id"""), {"t": bound_tenant_id()})
    return {r.warehouse_id: Decimal(r.v) for r in rows if r.v}


async def settle(db: AsyncSession) -> Decimal:
    """Moves it to today's cost of goods sold, in the caller's transaction. Returns how much. Nothing, when the shop's sum is less than a piastre."""
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"cost_roundings:{bound_tenant_id()}"})
    left = await left_over(db)
    total = sum(left.values(), Decimal("0")).quantize(_CENT, ROUND_HALF_UP)
    if not total:
        return total
    amounts = {branch: v.quantize(_CENT, ROUND_HALF_UP) for branch, v in left.items()}
    amounts[max(left, key=lambda b: (abs(left[b]), str(b)))] += total - sum(amounts.values())  # the branches add up to the shop's sum
    night = uuid.uuid4()
    rows = [CostRounding(night_id=night, warehouse_id=branch, amount=amount) for branch, amount in sorted(amounts.items(), key=lambda a: str(a[0])) if amount]
    db.add_all(rows)
    await db.flush()
    await notify("stock.cost_rounded", db, night_id=night, rows=rows)
    return total


async def on_books_opening(db: AsyncSession, **_) -> None:
    """The opening entry takes the stock in at what it is worth: what is left goes first."""
    await settle(db)


async def settle_all(db: AsyncSession) -> dict[str, Any]:
    """Every workspace, before the nightly check of the books. One's failure doesn't stop the others."""
    tenants = (await db.execute(text("SELECT id FROM tenants WHERE status <> 'deleted' ORDER BY created_at"))).scalars().all()
    await db.commit()
    moved = failed = 0
    for tid in tenants:
        try:
            await bind_tenant(db, tid)
            moved += bool(await settle(db))
            await db.commit()
        except BusinessError as e:  # today's month is closed, or an account is stopped: it waits for a night that can take it
            await db.rollback()
            logger.info("Cost rounding of %s waits: %s", tid, e)
        except Exception as e:  # noqa: BLE001 (logged; the next workspace still runs)
            await db.rollback()
            failed += 1
            logger.warning("Cost rounding of %s failed: %s", tid, e)
    current_tenant_id.set(None)
    return {"moved": moved, "failed": failed}
