"""Data migrations of contacts (app/db/migrate.py runs them, across every workspace)."""
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.contacts import settlements
from app.platform.tenancy.context import current_tenant_id


async def settle_what_was_paid(db: AsyncSession) -> None:
    """v196: what payments settled before settlements were kept. A payment on a chosen invoice counted in
    its paid amount already; one on account settled nothing, and does now. Safe to run again: each step
    finds nothing left to do. No customer's balance changes, and it stops if it wrote one."""
    for tenant_id in (await db.scalars(text("SELECT id FROM tenants ORDER BY id"))).all():
        token = current_tenant_id.set(tenant_id)
        try:
            await _settle_workspace(db, tenant_id)
        finally:
            current_tenant_id.reset(token)


async def _settle_workspace(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    mine = {"t": tenant_id}
    await db.execute(text("""
        INSERT INTO customer_settlements (tenant_id, customer_id, payment_id, sale_id, amount, created_at)
        SELECT p.tenant_id, p.customer_id, p.id, p.sale_id, p.amount, p.created_at
        FROM customer_payments p WHERE p.tenant_id = :t AND p.sale_id IS NOT NULL AND p.amount > 0
          AND NOT EXISTS (SELECT 1 FROM customer_payments r WHERE r.tenant_id = :t AND r.reverses_id = p.id)
          AND NOT EXISTS (SELECT 1 FROM customer_settlements x WHERE x.tenant_id = :t AND x.payment_id = p.id)
    """), mine)
    # A sale paid partly at the counter kept its whole paid amount when goods came back. What is paid on it:
    # what was taken at the counter, less what was given back there, and what payments settled.
    await db.execute(text("""
        WITH p AS (
            SELECT o.id, taken.amount - back.amount
                   + COALESCE((SELECT SUM(x.amount) FROM customer_settlements x WHERE x.tenant_id = :t AND x.sale_id = o.id), 0) AS amount
            FROM sales o
            JOIN (SELECT sale_id, COALESCE(SUM(amount) FILTER (WHERE method <> 'credit'), 0) AS amount
                  FROM sale_payments WHERE tenant_id = :t GROUP BY 1) taken ON taken.sale_id = o.id
            JOIN (SELECT r.return_of, SUM(sp.amount) AS amount FROM sales r JOIN sale_payments sp ON sp.sale_id = r.id
                  WHERE r.tenant_id = :t AND r.status = 'returned' AND sp.method <> 'credit' GROUP BY 1) back ON back.return_of = o.id
            WHERE o.tenant_id = :t AND o.is_credit AND o.status = 'confirmed')
        UPDATE sales s SET paid_amount = p.amount FROM p
        WHERE s.tenant_id = :t AND p.id = s.id AND s.paid_amount IS DISTINCT FROM p.amount
    """), mine)
    customers = (await db.scalars(text("""
        SELECT customer_id FROM customer_payments WHERE tenant_id = :t
        UNION SELECT customer_id FROM customer_adjustments WHERE tenant_id = :t
    """), mine)).all()
    for customer_id in customers:
        await settlements.settle(db, customer_id)
    # Settled the day there was both the money and the debt, not today: the debts of an earlier day stay right.
    await db.execute(text("""
        WITH d AS (
            SELECT y.id, GREATEST(p.created_at, f.created_at, s.created_at, t.created_at) AS at
            FROM customer_settlements y LEFT JOIN customer_payments p ON p.id = y.payment_id
            LEFT JOIN customer_adjustments f ON f.id = y.from_adjustment_id LEFT JOIN sales s ON s.id = y.sale_id
            LEFT JOIN customer_adjustments t ON t.id = y.to_adjustment_id
            WHERE y.tenant_id = :t AND y.created_at = now() AND y.amount > 0)
        UPDATE customer_settlements x SET created_at = d.at FROM d
        WHERE x.tenant_id = :t AND d.id = x.id
    """), mine)
    # Only its own writes: the shops go on selling while a release migrates.
    if await db.scalar(text("SELECT EXISTS (SELECT 1 FROM customers WHERE tenant_id = :t AND xmin = pg_current_xact_id()::xid)"), mine):
        raise RuntimeError("v196 wrote to a customer: no balance may change here")
