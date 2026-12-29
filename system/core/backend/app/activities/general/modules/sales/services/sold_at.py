"""When a sale was made.

A till that lost its connection sends its sales later, maybe after midnight, and their money belongs to the
day they were made. The till says when that was (`created_at` in the request), and it is taken when it can be
true (pos/offline.within): not in the future, not older than the prices the till may sell at, not before the
shift it was sold in opened, and not in a closed accounting month. The sale, its stock movements, payments,
drawer and wallet rows and its ledger entry then all carry that time.
Otherwise the sale is dated when it arrived; it is never refused for its time, and the audit log keeps what
the till said. `received_at` is always when it arrived.
"""
import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.finance.services.periods import is_closed
from app.activities.general.modules.pos.models import Shift
from app.activities.general.modules.pos.offline import within
from app.platform.tenancy.clock import local_date
from app.platform.tenancy.context import bound_tenant_id


async def sold_time(db: AsyncSession, claimed: datetime | None, shift_id: uuid.UUID | None, now: datetime) -> datetime | None:
    """`claimed` when it can be true of a sale made in this shift, else None: it is dated now."""
    opened = await db.scalar(select(Shift.started_at).where(Shift.id == shift_id)) if claimed and shift_id else None
    at = within(claimed, opened, now)
    if at is None or await is_closed(db, bound_tenant_id(), local_date(at)):
        return None
    return at
