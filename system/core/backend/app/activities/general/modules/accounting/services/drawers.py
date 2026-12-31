"""The cash in the cashiers' drawers when the books open, per branch, and what left them at a closing and was written in no safe.

A drawer has cash while its shift is open, and after it closed: what was left there for the next one. The shift that opens on it
starts with that same money, so it is counted once. Of a drawer nobody counted, what the next shift didn't open with still waits
for its count. A branch may have a drawer for each cashier, and nothing records which one a
shift was on: its closings and openings are followed in order, by the counter's own rule (pos/left_in_drawer.py, which accounting
can't import; a test holds the two together).
"""
import uuid
from collections import defaultdict
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

FOLLOWED = 60  # a branch's last shifts: what an older one left was taken long ago
LISTED = 20


def followed(shifts: list) -> tuple[list, dict]:
    """Of a branch's shifts: the closed ones whose cash no later one opened on, and closed shift's id → the one that did."""
    moves = [(s.started_at, 1, s) for s in shifts] + [(s.closed_at, 0, s) for s in shifts if s.closed_at]
    left, found = [], {}
    for _at, opens, shift in sorted(moves, key=lambda m: m[:2]):  # a hand-over closes one as it opens the next
        if not opens:
            left.append(shift)
        elif left:
            was = max(left, key=lambda s: (s.next_day_drawer == shift.initial_amount, s.cashier_id == shift.cashier_id, s.closed_at))
            left.remove(was)
            found[was.id] = shift
    return left, found


async def _branches(db: AsyncSession, tenant_id: uuid.UUID) -> dict[uuid.UUID, list]:
    """branch → its last shifts, any still open, and all since the first one nobody counted."""
    rows = (await db.execute(text("""
        SELECT s.*, w.name AS branch, u.full_name AS who,
               COALESCE((SELECT SUM(amount) FROM safe_deposits WHERE tenant_id = :t AND shift_id = s.id), 0)
               - COALESCE((SELECT SUM(amount) FROM drawer_transactions  -- taken out before it closed, so not of what was counted
                            WHERE tenant_id = :t AND shift_id = s.id AND type::text = 'revenue_delivery' AND cancelled_at IS NULL), 0) AS in_a_safe,
               s.initial_amount + COALESCE((
                   SELECT SUM(CASE WHEN type::text IN ('sale', 'deposit') THEN amount ELSE -amount END) FROM drawer_transactions
                    WHERE tenant_id = :t AND shift_id = s.id AND cancelled_at IS NULL AND COALESCE(payment_method, 'cash') <> 'wallet'), 0) AS should_hold
          FROM (SELECT id, warehouse_id, cashier_id, closed_by, deposit_received_by, status::text AS status, initial_amount, closing_balance, next_day_drawer,
                       started_at, closed_at, row_number() OVER (PARTITION BY warehouse_id ORDER BY started_at DESC) AS nth,
                       min(started_at) FILTER (WHERE status::text = 'closed' AND closing_balance IS NULL) OVER (PARTITION BY warehouse_id) AS uncounted_since
                  FROM shifts WHERE tenant_id = :t AND warehouse_id IS NOT NULL) s
          LEFT JOIN warehouses w ON w.id = s.warehouse_id
          LEFT JOIN users u ON u.id = COALESCE(s.deposit_received_by, s.closed_by, s.cashier_id)
         WHERE s.nth <= :n OR s.status = 'open' OR s.started_at >= s.uncounted_since ORDER BY w.name, s.started_at
    """), {"t": tenant_id, "n": FOLLOWED})).all()
    out = defaultdict(list)
    for r in rows:
        out[r.warehouse_id].append(r)
    return out


async def cash(db: AsyncSession, tenant_id: uuid.UUID) -> dict[uuid.UUID, tuple[str | None, Decimal]]:
    """branch → its name and the cash in its drawers: what an open shift should hold now, and what a closed one left. One nobody
    counted has what it should hold, less what a later shift opened on it with: its count, when it comes, posts its difference from
    all it should hold (pos/uncounted.py)."""
    out = {}
    for branch, shifts in (await _branches(db, tenant_id)).items():
        now = [s.should_hold for s in shifts if s.status == "open"]
        left, found = followed(shifts)
        now += [s.should_hold if s.closing_balance is None else s.next_day_drawer or 0 for s in left]
        now += [s.should_hold - found[s.id].initial_amount for s in shifts if s.id in found and s.closing_balance is None]
        if now:
            out[branch] = (shifts[0].branch, sum(map(Decimal, now), Decimal("0")))
    return out


async def taken_out(db: AsyncSession, tenant_id: uuid.UUID) -> dict | None:
    """What was counted at a closing, not left in the drawer, and in no safe: whoever closed the shift, or the manager who received
    the cash (the shop had no safe, or several, so nobody was asked which), knows where it is. Some said they left nothing and the
    next shift opened with it: that much isn't asked about. The last of them, and the total of all."""
    rows = []
    for shifts in (await _branches(db, tenant_id)).values():
        found = followed(shifts)[1]
        for s in shifts:
            if s.closing_balance is None or s.next_day_drawer is None or s.nth > FOLLOWED:
                continue
            here = max(s.next_day_drawer, found[s.id].initial_amount if s.id in found else Decimal("0")) + max(s.in_a_safe, Decimal("0"))
            if s.closing_balance > here:
                rows.append({"shift_id": s.id, "branch": s.branch, "closed_at": s.closed_at, "who": s.who,
                             "received": s.deposit_received_by is not None, "amount": float(s.closing_balance - here)})
    if not rows:
        return None
    rows.sort(key=lambda r: r["closed_at"], reverse=True)
    return {"count": len(rows), "total": round(sum(r["amount"] for r in rows), 2), "rows": rows[:LISTED]}
