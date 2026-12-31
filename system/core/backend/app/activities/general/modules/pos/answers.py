"""What this module answers when another one asks (app/framework/questions.py)."""
import uuid
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.framework.events import always
from app.platform.tenancy.clock import TZ, local_date
from app.platform.tenancy.context import bound_tenant_id

ZERO = Decimal("0")


@always
async def short_shifts(db: AsyncSession, *, users: list[uuid.UUID] = (), shift_ids: list[uuid.UUID] = (), lock: bool = False) -> list[dict]:
    """The counted shifts of these users that closed short, and these shifts whatever they closed at, by day. `short`: what
    is left of the shortage once the payments found never taken are off it (never_taken.py), with the cash its closing put in
    somebody's name and the owner made a shortage since; a shift that was over is short of that much less. `held`: each of
    those, with whose name it was in (finance's safes.held_shortages). `at`: when it was opened, if its cashier opened
    another that day; `branch`: in a shop with more than one. `lock`: until the caller commits, no late sale or payment, nor
    the owner, changes it."""
    from app.activities.general.modules.finance.services.safes import held_shortages

    if lock:
        await db.execute(text("SELECT 1 FROM shifts WHERE tenant_id = :t AND id = ANY(:ids) ORDER BY id FOR UPDATE"),
                         {"t": bound_tenant_id(), "ids": list(shift_ids)})
    rows = (await db.execute(text("""
        SELECT s.id, s.cashier_id, s.started_at, s.closed_at, w.name AS branch, s.warehouse_id,
               (SELECT count(*) FROM warehouses x WHERE x.tenant_id = :t AND x.is_active) > 1 AS several,
               -s.difference - COALESCE((
                   SELECT sum(p.amount) FROM customer_payments r JOIN customer_payments p ON p.id = r.reverses_id AND p.tenant_id = :t
                    WHERE r.tenant_id = :t AND p.shift_id = s.id AND num_nonnulls(r.safe_id, r.wallet_id, r.shift_id) = 0), 0) AS short,
               ARRAY(SELECT o.started_at FROM shifts o WHERE o.tenant_id = :t AND o.cashier_id = s.cashier_id AND o.id <> s.id
                        AND o.started_at BETWEEN s.started_at - interval '1 day' AND s.started_at + interval '1 day') AS others
          FROM shifts s LEFT JOIN warehouses w ON w.id = s.warehouse_id AND w.tenant_id = :t
         WHERE s.tenant_id = :t AND s.closed_at IS NOT NULL AND s.closing_balance IS NOT NULL
           AND (s.id = ANY(:ids) OR (s.cashier_id = ANY(:users) AND (s.difference < 0 OR EXISTS (
                SELECT 1 FROM safe_transactions x WHERE x.tenant_id = :t AND x.ref_id = s.id AND x.ref_type = 'held_shortage'))))
         ORDER BY s.started_at, s.id
    """), {"t": bound_tenant_id(), "ids": list(shift_ids), "users": list(users)})).all()
    named, out = await held_shortages(db, bound_tenant_id(), [r.id for r in rows]), []
    for r in rows:
        day, held = local_date(r.started_at), named.get(r.id, [])
        out.append({"id": r.id, "cashier_id": r.cashier_id, "on": day, "closed_on": local_date(r.closed_at),
                    "short": max(r.short + sum(h["amount"] for h in held), ZERO), "held": held,
                    "at": f"{r.started_at.astimezone(TZ):%H:%M}" if any(local_date(o) == day for o in r.others) else None,
                    "branch": r.branch if r.several else None, "warehouse_id": r.warehouse_id})
    return out


ANSWERS = {"shifts.short": short_shifts}
