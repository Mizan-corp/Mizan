"""What a report may cover: the bound workspace, the branches the user reaches, and whole days in the
workspace's time zone.

- Branches: those the user reads (platform/permissions/branches.py), or the one they pick; asking for
  one they don't read is a 403. So leaving the branch filter empty never widens a report.
- Days: a range `from`..`to` covers both days fully: `>= from 00:00` and `< (to + 1 day) 00:00`, in
  the workspace's time zone (`app/platform/tenancy/clock.py`, Africa/Cairo: the one the ledger
  dates entries in).
"""
import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BusinessError, ForbiddenError, NotFoundError
from app.platform.permissions.branches import COMPANY_FIGURES, Branches as Scope, readable
from app.platform.tenancy.clock import TZ, TZ_NAME, day_start, today, week_start  # noqa: F401  (re-exported)
from app.platform.tenancy.context import current_tenant_id

FINANCE = COMPANY_FIGURES  # profit, cost, debts, cash flow, stock at cost, the company overview
MAX_RANGE_DAYS = 3700  # about ten years


def day_range(date_from: date, date_to: date) -> tuple[datetime, datetime]:
    """[start, end): the first moment of `date_from` and the first moment after `date_to`."""
    if date_to < date_from:
        raise BusinessError("تاريخ البداية بعد تاريخ النهاية")
    if (date_to - date_from).days > MAX_RANGE_DAYS:
        raise BusinessError("الفترة أطول من المسموح (عشر سنوات)")
    return day_start(date_from), day_start(date_to + timedelta(days=1))


def require_workspace() -> None:
    """Reports read other modules' tables with raw SQL: only ever with a workspace bound (RLS)."""
    if current_tenant_id.get() is None:
        raise ForbiddenError("لا توجد مساحة عمل محددة")


async def branch_scope(db: AsyncSession, user, warehouse_id: uuid.UUID | None = None) -> Scope:
    require_workspace()
    if warehouse_id is not None and \
            (await db.execute(text("SELECT 1 FROM warehouses WHERE id = :id"), {"id": warehouse_id})).first() is None:
        raise NotFoundError("الفرع غير موجود")
    return await readable(db, user, warehouse_id)


async def company_scope(db: AsyncSession, user) -> Scope:
    """Company-wide figures (safes, suppliers' debts): only for those who see every branch."""
    scope = await branch_scope(db, user)
    if not scope.everything:
        raise ForbiddenError("هذا التقرير يخص الشركة كلها، ويحتاج صلاحية الإشراف على كل الفروع")
    return scope
