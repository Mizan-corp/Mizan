"""A shift that closed without anyone counting its drawer.

The nightly job closes a shift left open for over 24 hours (platform/automation_worker). It has the cash the drawer
should hold and nothing else: no counted figure, no difference, no ledger entry for one. A manager enters the count
later, once, and only then is there a difference, posted on the day of the count. The cashier's pay isn't touched:
the drawer wasn't counted in front of them.
"""
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.pos.left_in_drawer import followed
from app.activities.general.modules.pos.models import Shift, ShiftStatus
from app.activities.general.modules.pos.schemas import ShiftOut, UncountedDrawers
from app.activities.general.modules.pos.service import can_approve, compute_summary, locked
from app.core.exceptions import BusinessError, ForbiddenError, NotFoundError
from app.framework.events import notify
from app.platform.audit.service import log as audit_log
from app.platform.auth.models.user import User
from app.platform.permissions.branches import Branches
from app.platform.tenancy.context import bound_tenant_id


async def waiting(db: AsyncSession, branches: Branches) -> UncountedDrawers:
    """The drawers nobody has counted yet, and the cash they should hold. An open drawer's cash is in the shop's totals and theirs
    is not, though the books keep it as cash until the count. What the next shift opened with is that same money, and is in the
    totals again: it is left out here."""
    nobody = (Shift.tenant_id == bound_tenant_id(), Shift.status == ShiftStatus.closed, Shift.closing_balance.is_(None))
    first = branches.limit(select(Shift.warehouse_id, func.min(Shift.started_at).label("at")).where(*nobody, Shift.warehouse_id.is_not(None)),
                           Shift.warehouse_id).group_by(Shift.warehouse_id).subquery()
    since = select(Shift).join(first, first.c.warehouse_id == Shift.warehouse_id).where(
        Shift.tenant_id == bound_tenant_id(), or_(Shift.closed_at.is_(None), Shift.closed_at >= first.c.at))
    shifts: dict[uuid.UUID, list[Shift]] = {}
    for shift in (await db.execute(since)).scalars():
        shifts.setdefault(shift.warehouse_id, []).append(shift)
    held = []
    for theirs in shifts.values():
        opened = {closed.id: later.initial_amount for closed, later in followed(theirs)[1]}
        for s in theirs:
            if s.status != ShiftStatus.closed or s.closing_balance is not None:
                continue
            cash = (s.expected_balance or Decimal("0")) - opened.get(s.id, Decimal("0"))
            if cash > 0:
                held.append((s, cash))
    if not held:
        return UncountedDrawers()
    oldest = min((s for s, _ in held), key=lambda s: s.started_at)
    out = ShiftOut.model_validate(oldest)
    out.cashier_name = await db.scalar(select(User.full_name).where(User.id == oldest.cashier_id))
    return UncountedDrawers(count=len(held), total=sum((cash for _, cash in held), Decimal("0")), oldest=out)


async def enter_count(db: AsyncSession, shift_id: uuid.UUID, counted: Decimal, user) -> Shift:
    shift = await db.scalar(locked(shift_id))
    if shift is None:
        raise NotFoundError("الوردية غير موجودة")
    if not can_approve(user):
        raise ForbiddenError("إدخال عدّ وردية أُغلقت من غير عدّ متاح للمدير فقط")
    if shift.status != ShiftStatus.closed:
        raise BusinessError("الوردية ما زالت مفتوحة، ويُدخل العدّ عند إغلاقها")
    if shift.closing_balance is not None:
        raise BusinessError("عدّ هذه الوردية مسجَّل بالفعل")
    shift.expected_balance = (await compute_summary(db, shift.id))["expected_balance"]
    shift.closing_balance = shift.next_day_drawer = counted
    shift.difference = counted - shift.expected_balance
    shift.counted_by, shift.counted_at = user.id, datetime.now(UTC)
    await audit_log(db, "shift", "count", user.id, user.full_name or "", shift.id,
                    {"closing_balance": str(counted), "expected_balance": str(shift.expected_balance), "difference": str(shift.difference)},
                    "عُدّ درج وردية كانت أُغلقت من غير عدّ", branch_id=shift.warehouse_id)
    await notify("shift.closed", db, shift=shift, user_id=user.id)
    await db.commit()
    await db.refresh(shift)
    return shift
