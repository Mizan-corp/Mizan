"""Month-end closing (ADR-014 D7): which months exist, which can be closed or reopened now.

The months run from the first one the books know to the current month (the workspace's time zone,
Africa/Cairo). With the accounting module on, the books begin with the first journal entry (or the
first month ever closed), as the accounting screens show them; without it, with the first money
movement: a sale, an expense, a safe, wallet or drawer movement, a customer receipt. Closing a month closes every
earlier one with it, listed here or not (one with no movement isn't): nothing is dated behind a closed month. The
current month never closes, and months reopen from the latest closed one back.
"""
import uuid
from datetime import date

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.tenancy.clock import TZ_NAME, current_month
from app.platform.tenancy.context import bound_tenant_id

# The first month of each kind of finance activity, in the workspace's time zone.
FIRST_ACTIVITY = f"""
    SELECT MIN(m) FROM (
        SELECT MIN(month) AS m FROM accounting_periods WHERE tenant_id = :t
        UNION ALL SELECT to_char(MIN(created_at AT TIME ZONE '{TZ_NAME}'), 'YYYY-MM') FROM sales
            WHERE tenant_id = :t AND status IN ('confirmed', 'returned')
        UNION ALL SELECT to_char(MIN(date), 'YYYY-MM') FROM expenses WHERE tenant_id = :t AND status IN ('approved', 'cancelled')
        UNION ALL SELECT to_char(MIN(created_at AT TIME ZONE '{TZ_NAME}'), 'YYYY-MM') FROM safe_transactions WHERE tenant_id = :t
        UNION ALL SELECT to_char(MIN(created_at AT TIME ZONE '{TZ_NAME}'), 'YYYY-MM') FROM wallet_transactions WHERE tenant_id = :t
        UNION ALL SELECT to_char(MIN(created_at AT TIME ZONE '{TZ_NAME}'), 'YYYY-MM') FROM drawer_transactions WHERE tenant_id = :t
        UNION ALL SELECT to_char(MIN(created_at AT TIME ZONE '{TZ_NAME}'), 'YYYY-MM') FROM customer_payments WHERE tenant_id = :t
    ) x
"""

FIRST_ENTRY = """
    SELECT MIN(m) FROM (
        SELECT MIN(month) AS m FROM accounting_periods WHERE tenant_id = :t
        UNION ALL SELECT to_char(MIN(date), 'YYYY-MM') FROM acc_entries WHERE tenant_id = :t
    ) x
"""


def months_between(first: str, last: str) -> list[str]:
    """Every month from `first` to `last` included ("YYYY-MM")."""
    y, m = int(first[:4]), int(first[5:7])
    out = []
    while f"{y:04d}-{m:02d}" <= last:
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


async def closed_through(db: AsyncSession, tenant_id: uuid.UUID) -> str:
    """The latest closed month, "" when none is. It and every month before it are closed."""
    return await db.scalar(text("SELECT MAX(month) FROM accounting_periods WHERE tenant_id = :t AND status = 'closed'"), {"t": tenant_id}) or ""


async def is_closed(db: AsyncSession, tenant_id: uuid.UUID, on: date) -> bool:
    """Whether the month of that day is closed."""
    return on.strftime("%Y-%m") <= await closed_through(db, tenant_id)


async def first_open_day(db: AsyncSession, on: date) -> date | None:
    """`on`, or the first day after it whose month isn't closed (None: this month is closed too)."""
    closed = set((await db.execute(text("SELECT month FROM accounting_periods WHERE tenant_id = :t AND status = 'closed' AND month >= :m"),
                                   {"t": bound_tenant_id(), "m": on.strftime("%Y-%m")})).scalars())
    for month in months_between(on.strftime("%Y-%m"), current_month()):
        if month not in closed:
            return max(on, date.fromisoformat(f"{month}-01"))
    return None


def previous(month: str) -> str:
    y, m = int(month[:4]), int(month[5:7])
    return f"{y - 1:04d}-12" if m == 1 else f"{y:04d}-{m - 1:02d}"


async def accounting_on(db: AsyncSession) -> bool:
    from app.framework.activation import get_active_modules

    return "accounting" in set(await get_active_modules(db))


async def first_month(db: AsyncSession, tenant_id: uuid.UUID, accounting: bool | None = None) -> str | None:
    """The first month the books know (None: nothing yet)."""
    if accounting is None:
        accounting = await accounting_on(db)
    return await db.scalar(text(FIRST_ENTRY if accounting else FIRST_ACTIVITY), {"t": tenant_id})


async def month_rows(db: AsyncSession, tenant_id: uuid.UUID, accounting: bool | None = None) -> list[dict]:
    """Every month from the first one to the current one, newest first, with its status and whether
    it can be closed (a past one; `closes_with`: the months that close with it) or reopened (the latest
    closed month, unless its fiscal year's closing entry is in force) now."""
    if accounting is None:
        accounting = await accounting_on(db)
    now = current_month()
    rows = {r["month"]: dict(r) for r in (await db.execute(text("""
        SELECT p.month, p.status, p.closed_at, p.reopened_at, p.reopen_reason, cu.full_name AS closed_by_name,
               ru.full_name AS reopened_by_name
        FROM accounting_periods p LEFT JOIN users cu ON cu.id = p.closed_by LEFT JOIN users ru ON ru.id = p.reopened_by
        WHERE p.tenant_id = :t
    """), {"t": tenant_id})).mappings().all()}
    first = await first_month(db, tenant_id, accounting) or now
    months = months_between(min(first, now), now)
    latest_closed = await closed_through(db, tenant_id)
    can_close = [m for m in months if latest_closed < m < now]
    closings = []
    if accounting:
        closings = (await db.execute(text("""
            SELECT e.date FROM acc_entries e
            WHERE e.tenant_id = :t AND e.source_type = 'year_end' AND e.event = 'close'
              AND NOT EXISTS (SELECT 1 FROM acc_entries r WHERE r.reverses_id = e.id)
        """), {"t": tenant_id})).scalars().all()
    # Goods received by the end of a month whose price nobody typed yet (purchases/pricing.py): closing it says so.
    unpriced = (await db.execute(text(f"""
        SELECT to_char(r.created_at AT TIME ZONE '{TZ_NAME}', 'YYYY-MM') AS month, COUNT(DISTINCT r.id) AS receipts
          FROM purchase_receipt_items i JOIN purchase_receipts r ON r.id = i.receipt_id
         WHERE i.tenant_id = :t AND i.unit_cost IS NULL AND i.qty > i.sent_back GROUP BY 1"""), {"t": tenant_id})).all()
    out = []
    for m in reversed(months):
        r = rows.get(m, {})
        status = "closed" if m <= latest_closed else "open"
        blocked = any(d.strftime("%Y-%m") >= m for d in closings)
        out.append({"month": m, "status": status, "closed_at": r.get("closed_at"), "closed_by_name": r.get("closed_by_name"),
                    "reopened_at": r.get("reopened_at"), "reopened_by_name": r.get("reopened_by_name"),
                    "reopen_reason": r.get("reopen_reason"), "current": m == now,
                    "can_close": m in can_close,
                    "unpriced": sum(u.receipts for u in unpriced if u.month <= m) if m in can_close else 0,
                    # Before the first month the books know there may be one with nothing in it yet: it closes too.
                    "closes_with": [e for e in (can_close if m > months[0] else [previous(m)]) if latest_closed < e < m] if m in can_close else [],
                    "can_reopen": status == "closed" and m == latest_closed and not blocked})
    return out
