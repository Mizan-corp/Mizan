"""The register of controlled medicines, when what was dispensed comes back.

A line of the register is written when the medicine is sold (variants/pos/hooks.py) and never changed. A return, or the sale
cancelled, is written beside it in a table of its own (`pharmacy_controlled_returns`), with its date, who did it and the batch
it went back to: read as one more line of the register, it would be a second dispensing."""
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

_KIND = {"return": "return", "sale_cancel": "cancel"}  # by the stock's movement, which is what says that it did come back


async def came_back(db: AsyncSession, tenant_id: uuid.UUID, sale_id: uuid.UUID, document_id: uuid.UUID) -> None:
    """What `document_id` (a return of the sale, or the sale itself when it is cancelled) took back of what the sale has in the
    register: from the line of the same batch, as long as that line has some out. The stock's movements count what the stock is kept in,
    and a line its own `unit`: one with none is of whole boxes, so many strips each (`holds`), and so is what is written beside it."""
    of = {"t": tenant_id, "sale": sale_id, "doc": document_id}
    lines = [dict(r) for r in (await db.execute(text("""
        SELECT c.id, c.product_id, c.batch_number, CASE WHEN c.unit IS NULL THEN COALESCE(p.per_unit, 1) ELSE 1 END AS holds,
               (c.quantity - COALESCE((SELECT SUM(r.quantity) FROM pharmacy_controlled_returns r WHERE r.tenant_id = :t AND r.log_id = c.id), 0))
               * CASE WHEN c.unit IS NULL THEN COALESCE(p.per_unit, 1) ELSE 1 END AS out
          FROM pharmacy_controlled_logs c LEFT JOIN products p ON p.tenant_id = :t AND p.id = c.product_id
         WHERE c.tenant_id = :t AND c.sale_id = :sale AND c.transaction_type = 'dispense' ORDER BY c.logged_at, c.id"""), of)).mappings()]
    if not lines:
        return
    moved = (await db.execute(text("""
        SELECT m.product_id, m.ref_type, m.created_at, m.created_by, COALESCE(l.batch_number, '—') AS batch, COALESCE(ABS(x.qty), m.qty) AS qty
          FROM stock_movements m LEFT JOIN batches_lot_movements x ON x.movement_id = m.id LEFT JOIN batches_lots l ON l.id = x.lot_id
         WHERE m.tenant_id = :t AND m.sale_id = :doc AND m.movement_type = 'return_in' AND m.ref_type IN ('return', 'sale_cancel')
         ORDER BY m.created_at, m.id"""), of)).all()
    rows = []
    for m in moved:
        # Of one batch the boxes' lines first: they take whole boxes, and what is left is strips.
        theirs = sorted((x for x in lines if x["product_id"] == m.product_id), key=lambda x: (x["batch_number"] != m.batch, -x["holds"]))
        left = int(round(m.qty))
        for line in theirs:
            back = min(left, line["out"])
            back = back - back % line["holds"] if line is not theirs[-1] else left
            if back > 0:
                line["out"] -= back
                left -= back
                rows.append({"t": tenant_id, "log": line["id"], "doc": document_id, "kind": _KIND[m.ref_type], "batch": m.batch, "qty": max(1, round(back / line["holds"])),
                             "by": m.created_by, "at": m.created_at})
    if rows:
        await db.execute(text("INSERT INTO pharmacy_controlled_returns (tenant_id, log_id, sale_id, kind, batch_number, quantity, done_by, done_at) "
                              "VALUES (:t, :log, :doc, :kind, :batch, :qty, :by, :at)"), rows)


async def write_what_came_back(db: AsyncSession) -> None:
    """Migration: the returns and the cancelled sales from before they were written, where the stock says the medicine did come
    back, with the date and the person of that movement. Nobody is made up: without one the page says it isn't recorded."""
    for tenant_id in (await db.execute(text("SELECT id FROM tenants"))).scalars().all():
        found = (await db.execute(text("""
            SELECT DISTINCT COALESCE(s.return_of, s.id) AS sale_id, s.id AS document_id, s.created_at
              FROM sales s JOIN pharmacy_controlled_logs c ON c.sale_id = COALESCE(s.return_of, s.id) AND c.tenant_id = :t
             WHERE s.tenant_id = :t AND (s.return_of IS NOT NULL OR s.status = 'cancelled')
               AND NOT EXISTS (SELECT 1 FROM pharmacy_controlled_returns r WHERE r.tenant_id = :t AND r.sale_id = s.id)
             ORDER BY s.created_at"""), {"t": tenant_id})).all()
        for r in found:
            await came_back(db, tenant_id, r.sale_id, r.document_id)
