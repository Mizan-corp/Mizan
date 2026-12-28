"""Batches: the sample batches, for framework/samples.py. Sales take the batch that expires first, which
may be a sample one: afterwards the batches of a sample product that stays hold what is really on the
shelf, the owner's own batches first. What he counted there beyond them is on the line without a batch."""
from __future__ import annotations

import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.pharmacy.modules.batches.models import NO_BATCH
from app.framework.samples import Plan, Samples, Table


async def remove(db: AsyncSession, tid: uuid.UUID, p: Plan, _, user) -> None:
    await db.execute(text("""
        WITH filled AS (
            SELECT l.id, GREATEST(COALESCE(b.qty, 0), 0) AS shelf, SUM(l.qty) OVER (
                PARTITION BY l.product_id, l.warehouse_id
                ORDER BY l.id = ANY(:samples), l.expiry_date DESC NULLS FIRST, l.created_at DESC, l.id DESC) AS upto
            FROM batches_lots l LEFT JOIN stock_balances b ON b.product_id = l.product_id AND b.warehouse_id = l.warehouse_id
            WHERE l.tenant_id = :t AND l.product_id = ANY(:kept) AND l.qty > 0)
        UPDATE batches_lots l SET qty = GREATEST(l.qty - GREATEST(f.upto - f.shelf, 0), 0)
        FROM filled f WHERE l.tenant_id = :t AND l.id = f.id AND f.upto > f.shelf
    """), {"t": tid, "samples": list(p.keep["batches_lots"]), "kept": list(p.keep["products"])})
    # The number and date were the sample's, but the goods he counted are real and only a batch can be sold.
    await db.execute(text("""
        INSERT INTO batches_lots (id, tenant_id, product_id, warehouse_id, batch_number, qty, status)
        SELECT gen_random_uuid(), :t, b.product_id, b.warehouse_id, :none, b.qty - COALESCE(l.qty, 0), 'active'
        FROM stock_balances b
        JOIN warehouse_product_status s ON s.product_id = b.product_id AND s.warehouse_id = b.warehouse_id AND s.counted_at IS NOT NULL
        LEFT JOIN (SELECT product_id, warehouse_id, SUM(qty) AS qty FROM batches_lots WHERE tenant_id = :t GROUP BY 1, 2) l
               ON l.product_id = b.product_id AND l.warehouse_id = b.warehouse_id
        WHERE b.tenant_id = :t AND b.product_id = ANY(:kept) AND b.qty > COALESCE(l.qty, 0)
        ON CONFLICT (tenant_id, product_id, warehouse_id, batch_number) DO UPDATE SET qty = batches_lots.qty + EXCLUDED.qty
    """), {"t": tid, "none": NO_BATCH, "kept": list(p.keep["products"])})


# There are hundreds: their product carries the tag.
SAMPLES = Samples(tables=(Table("batches_lots", column="lot_id", system=("qty",), tagged=False),),
                  # Stock back without a batch, as from a cancelled sale: the movement says whose it is, not this line.
                  echoes=(("batches_lots", f"batch_number = '{NO_BATCH}' AND status = 'active'"),),
                  touches=("FROM batches_lots x WHERE x.tenant_id = :t AND x.product_id IN (SELECT id FROM products WHERE tenant_id = :t AND is_demo)",),
                  remove=remove)
