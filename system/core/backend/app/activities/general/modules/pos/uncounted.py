"""A shift that closed without anyone counting its drawer.

The nightly job closes a shift left open for over 24 hours (platform/automation_worker). It has the cash the drawer
should hold and nothing else: no counted figure, no difference, no ledger entry for one. A manager enters the count
later, once, and only then is there a difference, posted on the day of the count. The cashier's pay isn't touched:
the drawer wasn't counted in front of them.
"""
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.pos.models import Shift, ShiftStatus
from app.activities.general.modules.pos.service import can_approve, compute_summary
from app.core.exceptions import BusinessError, ForbiddenError, NotFoundError
from app.framework.events import notify
from app.platform.audit.service import log as audit_log


async def enter_count(db: AsyncSession, shift_id: uuid.UUID, counted: Decimal, user) -> Shift:
    shift = await db.scalar(select(Shift).where(Shift.id == shift_id).with_for_update())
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
