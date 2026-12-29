"""What each payment settled on a customer's account (customer_settlements).

`customers.balance` is what a customer owes in all. This is which invoice his money went to, so the
invoices add up to the balance and every screen says the same. The rule:

- Money taken from him settles the invoice the cashier chose, else his oldest debts first, partly if
  need be. A debt is a credit invoice, or an amount put on his account by hand: what he owed before
  Mizan (his opening balance), a correction. Lowering his balance by hand settles debts as money does.
- What is left over is his credit, and his next credit sale uses it.
- A voided payment gives back exactly what it settled. An invoice returned or cancelled lets go of
  what it no longer needs (what was settled last, first), which goes to his next oldest debt.

So credit and an unpaid invoice never wait beside each other. Rows are only added: undoing one adds
its opposite, so what was owed on an earlier day can still be told. The ledger isn't touched: it
follows what the customer owes, not which invoice.

`sales.paid_amount` is kept in step: what was paid on the invoice, at the sale or since, less what
a return gave back. On a credit invoice, `net_total - returns_total - paid_amount` is what is owed.

The events of sales and receipts call this (listeners.py). Callers commit."""
import uuid
from collections import defaultdict
from decimal import Decimal

from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.tenancy.context import bound_tenant_id

INVOICE_OWED = "s.net_total - COALESCE(s.returns_total, 0) - COALESCE(s.paid_amount, 0)"
OPEN_INVOICE = f"s.is_credit AND s.status = 'confirmed' AND s.return_of IS NULL AND {INVOICE_OWED} > 0"

# Money of his that settled nothing yet, and debts not settled yet, the oldest first in both. Laid end
# to end, each piece of money settles the debts it overlaps.
_SETTLE = f"""
    WITH used AS (
        SELECT payment_id, from_adjustment_id, SUM(amount) AS amount FROM customer_settlements
        WHERE tenant_id = :tid AND customer_id = :cid GROUP BY 1, 2
    ), money AS (
        SELECT p.id AS payment_id, NULL::uuid AS from_adjustment_id, p.created_at AS at, p.amount - COALESCE(u.amount, 0) AS amount
        FROM customer_payments p LEFT JOIN used u ON u.payment_id = p.id
        WHERE p.tenant_id = :tid AND p.customer_id = :cid AND p.amount > 0
          AND NOT EXISTS (SELECT 1 FROM customer_payments r WHERE r.tenant_id = :tid AND r.reverses_id = p.id)
        UNION ALL
        SELECT NULL, a.id, a.created_at, -a.amount - COALESCE(u.amount, 0)
        FROM customer_adjustments a LEFT JOIN used u ON u.from_adjustment_id = a.id
        WHERE a.tenant_id = :tid AND a.customer_id = :cid AND a.amount < 0
    ), debts AS (
        SELECT s.id AS sale_id, NULL::uuid AS to_adjustment_id, s.created_at AS at, {INVOICE_OWED} AS amount
        FROM sales s WHERE s.tenant_id = :tid AND s.customer_id = :cid AND {OPEN_INVOICE}
        UNION ALL
        SELECT NULL, a.id, a.created_at, a.amount - COALESCE(
            (SELECT SUM(x.amount) FROM customer_settlements x WHERE x.tenant_id = :tid AND x.to_adjustment_id = a.id), 0)
        FROM customer_adjustments a WHERE a.tenant_id = :tid AND a.customer_id = :cid AND a.amount > 0
    ), m AS (
        SELECT *, SUM(amount) OVER (ORDER BY at, payment_id, from_adjustment_id) AS upto FROM money WHERE amount > 0
    ), d AS (
        SELECT *, SUM(amount) OVER (ORDER BY at, sale_id, to_adjustment_id) AS upto FROM debts WHERE amount > 0
    )
    INSERT INTO customer_settlements (tenant_id, customer_id, payment_id, from_adjustment_id, sale_id, to_adjustment_id, amount)
    SELECT :tid, :cid, m.payment_id, m.from_adjustment_id, d.sale_id, d.to_adjustment_id,
           LEAST(m.upto, d.upto) - GREATEST(m.upto - m.amount, d.upto - d.amount)
    FROM m JOIN d ON m.upto > d.upto - d.amount AND d.upto > m.upto - m.amount
    RETURNING sale_id, amount
"""

# Everything settled by a payment since voided or on an invoice since cancelled, and by or on the
# adjustment being removed (:adjustment, the import's undo).
_LET_GO = """
    INSERT INTO customer_settlements (tenant_id, customer_id, payment_id, from_adjustment_id, sale_id, to_adjustment_id, amount)
    SELECT :tid, :cid, x.payment_id, x.from_adjustment_id, x.sale_id, x.to_adjustment_id, -SUM(x.amount)
    FROM customer_settlements x LEFT JOIN sales s ON s.id = x.sale_id
    WHERE x.tenant_id = :tid AND x.customer_id = :cid
      AND (s.status <> 'confirmed' OR CAST(:adjustment AS uuid) IN (x.from_adjustment_id, x.to_adjustment_id)
           OR EXISTS (SELECT 1 FROM customer_payments r WHERE r.tenant_id = :tid AND r.reverses_id = x.payment_id))
    GROUP BY x.payment_id, x.from_adjustment_id, x.sale_id, x.to_adjustment_id HAVING SUM(x.amount) > 0
    RETURNING sale_id, amount
"""

# What invoices were paid beyond what is left of them after a return, taken from the newest settlements.
_LET_GO_EXCESS = f"""
    WITH pairs AS (
        SELECT payment_id, from_adjustment_id, sale_id, SUM(amount) AS amount, MAX(created_at) AS at
        FROM customer_settlements WHERE tenant_id = :tid AND customer_id = :cid AND sale_id IS NOT NULL
        GROUP BY 1, 2, 3 HAVING SUM(amount) > 0
    ), x AS (
        SELECT p.*, -({INVOICE_OWED}) AS excess,
               SUM(p.amount) OVER (PARTITION BY p.sale_id ORDER BY p.at DESC, p.payment_id, p.from_adjustment_id) AS upto
        FROM pairs p JOIN sales s ON s.id = p.sale_id WHERE s.tenant_id = :tid AND {INVOICE_OWED} < 0
    )
    INSERT INTO customer_settlements (tenant_id, customer_id, payment_id, from_adjustment_id, sale_id, amount)
    SELECT :tid, :cid, payment_id, from_adjustment_id, sale_id, -LEAST(amount, excess - (upto - amount))
    FROM x WHERE excess > upto - amount
    RETURNING sale_id, amount
"""


async def settle(db: AsyncSession, customer_id: uuid.UUID, *, payment=None, adjustment_id: uuid.UUID | None = None) -> None:
    """Bring a customer's settlements up to date with his account, after anything that changed it.
    `payment`: the receipt just taken, which settles the invoice it names before anything else.
    `adjustment_id`: an adjustment about to be removed; what it settled is let go."""
    await db.flush()
    await db.execute(text("SELECT 1 FROM customers WHERE id = :cid FOR NO KEY UPDATE"), {"cid": customer_id})
    at = {"tid": bound_tenant_id(), "cid": customer_id}
    await _record(db, _LET_GO, {**at, "adjustment": adjustment_id})
    await _record(db, _LET_GO_EXCESS, at)
    if adjustment_id is None:
        if payment is not None and payment.sale_id:
            await _record(db, """
                INSERT INTO customer_settlements (tenant_id, customer_id, payment_id, sale_id, amount)
                VALUES (:tid, :cid, :pid, :sid, :amount) RETURNING sale_id, amount
            """, {**at, "pid": payment.id, "sid": payment.sale_id, "amount": payment.amount})
        await _record(db, _SETTLE, at)


async def _record(db: AsyncSession, sql: str, params: dict) -> None:
    """Write settlements and bring the paid amount of their invoices along."""
    change: dict[uuid.UUID, Decimal] = defaultdict(Decimal)
    for r in (await db.execute(text(sql), params)).all():
        if r.sale_id:
            change[r.sale_id] += r.amount
    if not change:
        return
    await db.execute(text("""
        UPDATE sales s SET paid_amount = COALESCE(s.paid_amount, 0) + c.amount,
                           last_paid_at = CASE WHEN c.amount > 0 THEN now() ELSE s.last_paid_at END
        FROM unnest(CAST(:ids AS uuid[]), CAST(:amounts AS numeric[])) AS c(id, amount)
        WHERE s.id = c.id AND s.tenant_id = :tid
    """), {"ids": list(change), "amounts": list(change.values()), "tid": params["tid"]})
    # A sale the caller holds (its answer to the POS) has the new amount too.
    for held in list(db.identity_map.values()):
        if getattr(held, "__tablename__", "") == "sales" and inspect(held).identity[0] in change:
            await db.refresh(held, ["paid_amount", "last_paid_at"])


async def of_payments(db: AsyncSession, payment_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict]:
    """Per payment, what it settled now (oldest debt first; its `kind` is invoice, or, for an amount put
    on the account by hand, opening or adjustment) and what is left of it as his credit."""
    out = {pid: {"settled": [], "left": 0.0} for pid in payment_ids}
    if not payment_ids:
        return out
    rows = (await db.execute(text("""
        SELECT x.payment_id, s.invoice_number AS invoice, COALESCE(a.kind, 'invoice') AS kind, SUM(x.amount) AS amount
        FROM customer_settlements x LEFT JOIN sales s ON s.id = x.sale_id LEFT JOIN customer_adjustments a ON a.id = x.to_adjustment_id
        WHERE x.tenant_id = :tid AND x.payment_id = ANY(:ids)
        GROUP BY x.payment_id, x.sale_id, x.to_adjustment_id, s.invoice_number, s.created_at, a.kind, a.created_at
        HAVING SUM(x.amount) > 0 ORDER BY COALESCE(s.created_at, a.created_at), s.invoice_number
    """), {"tid": bound_tenant_id(), "ids": payment_ids})).all()
    for r in rows:
        out[r.payment_id]["settled"].append({"invoice": r.invoice, "kind": r.kind, "amount": float(r.amount)})
    left = (await db.execute(text("""
        SELECT p.id, p.amount - COALESCE((SELECT SUM(x.amount) FROM customer_settlements x
                                          WHERE x.tenant_id = :tid AND x.payment_id = p.id), 0) AS amount
        FROM customer_payments p WHERE p.tenant_id = :tid AND p.id = ANY(:ids) AND p.amount > 0
          AND NOT EXISTS (SELECT 1 FROM customer_payments r WHERE r.tenant_id = :tid AND r.reverses_id = p.id)
    """), {"tid": bound_tenant_id(), "ids": payment_ids})).all()
    for r in left:
        out[r.id]["left"] = float(r.amount)
    return out


async def owed_on(db: AsyncSession, sale_ids: list[uuid.UUID]) -> dict[uuid.UUID, float]:
    """What is still owed on each of these credit invoices."""
    rows = (await db.execute(text(f"SELECT s.id, {INVOICE_OWED} AS due FROM sales s WHERE s.tenant_id = :tid AND s.id = ANY(:ids)"),
                             {"tid": bound_tenant_id(), "ids": sale_ids})).all() if sale_ids else []
    return {r.id: float(r.due) for r in rows}


async def from_his_credit(db: AsyncSession, sale_id: uuid.UUID) -> Decimal:
    """What an invoice took from money the customer had with the shop already when it was sold: no payment made since."""
    return (await db.execute(text("""
        SELECT COALESCE(SUM(x.amount), 0)
        FROM customer_settlements x JOIN sales s ON s.id = x.sale_id
        LEFT JOIN customer_payments p ON p.id = x.payment_id LEFT JOIN customer_adjustments a ON a.id = x.from_adjustment_id
        WHERE x.tenant_id = :tid AND x.sale_id = :id
          AND COALESCE(p.created_at, a.created_at) < COALESCE((SELECT MIN(created_at) FROM sale_payments WHERE sale_id = s.id), s.created_at)
    """), {"tid": bound_tenant_id(), "id": sale_id})).scalar()


async def open_invoices(db: AsyncSession, customer_id: uuid.UUID, limit: int = 200) -> list[dict]:
    """His invoices with something still owed on them, oldest first: the order a payment settles them in."""
    rows = (await db.execute(text(f"""
        SELECT s.id, s.invoice_number, s.created_at, s.net_total AS total, {INVOICE_OWED} AS due
        FROM sales s WHERE s.tenant_id = :tid AND s.customer_id = :cid AND {OPEN_INVOICE}
        ORDER BY s.created_at, s.id LIMIT :limit
    """), {"tid": bound_tenant_id(), "cid": customer_id, "limit": limit})).mappings().all()
    return [dict(r) for r in rows]
