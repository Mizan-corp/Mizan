"""Sales: the sample invoices, for framework/samples.py. One the owner returned from or collected on is
his and stays, with everything on it; cancelling one only closes the sample."""
from __future__ import annotations

import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.framework.samples import Plan, Samples, Table, ids_of


async def _collected(db: AsyncSession, tid: uuid.UUID, ids: set) -> set:
    return await ids_of(db, """
        SELECT id FROM sales WHERE tenant_id = :t AND id = ANY(:ids) AND is_credit AND COALESCE(paid_amount, 0) > 0
        UNION SELECT sale_id FROM sale_payments WHERE tenant_id = :t AND sale_id = ANY(:ids) AND NOT is_demo""", t=tid, ids=list(ids))


async def plan(db: AsyncSession, tid: uuid.UUID, p: Plan) -> dict:
    """A customer who stays no longer owes the sample invoices that go (nothing was paid or returned on
    those: they would stay). The note: the owner's own invoices with sample products on them, and how
    many products those are."""
    invoices, products = (await db.execute(text("""
        SELECT count(DISTINCT s.id), count(DISTINCT i.product_id) FROM sales s JOIN sale_items i ON i.sale_id = s.id
        WHERE s.tenant_id = :t AND NOT s.is_demo AND s.status::text = 'confirmed' AND s.return_of IS NULL
          AND i.product_id = ANY(:ids)"""), {"t": tid, "ids": list(p.samples["products"])})).one()
    if invoices:
        p.notes["sales"] = {"sales": invoices, "products": products}
    return dict((await db.execute(text("""
        SELECT customer_id, SUM(net_total) FROM sales
        WHERE tenant_id = :t AND customer_id = ANY(:kept) AND id = ANY(:gone) AND is_credit AND status::text = 'confirmed'
        GROUP BY customer_id"""), {"t": tid, "kept": list(p.keep["customers"]), "gone": list(p.remove["sales"])})).all())


async def remove(db: AsyncSession, tid: uuid.UUID, p: Plan, owed: dict, user) -> None:
    for customer, amount in owed.items():
        await db.execute(text("UPDATE customers SET balance = COALESCE(balance, 0) - :a WHERE tenant_id = :t AND id = :id"),
                         {"t": tid, "a": amount, "id": customer})


SAMPLES = Samples(
    tables=(Table("sales", column="sale_id", flagged=True, compared=False, headline=True, changed=_collected,
                  parts=(("sale_items", "sale_id"), ("sale_payments", "sale_id"), ("stock_movements", "sale_id"))),),
    flagged=("sale_items", "sale_payments"),
    plan=plan, remove=remove,
)
