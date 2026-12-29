"""Sales a stopped cashier's till never sent.

A till keeps what it sold without a connection, and sends it as the cashier who sold it. Once their access is
stopped they can't sign in to do that, so whoever approves at the counter (shift_service.can_approve) sends it
from the same device. The sale stays the cashier's, in their shift (`sales.cashier_id`), and the one who sent it
is `sales.sent_by` and in the audit log. A cashier who can sign in sends their own: nobody records a sale in
the name of someone who is at work.
"""
import uuid

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.pos.service import can_approve
from app.platform.auth.models.user import User
from app.platform.tenancy.context import bound_tenant_id


async def stopped_among(db: AsyncSession, by, ids: list[uuid.UUID]) -> list[User]:
    """Of these users, the ones whose sales `by` may send."""
    if not can_approve(by) or not ids:
        return []
    return list((await db.execute(select(User).where(User.id.in_(ids), User.tenant_id == bound_tenant_id(), User.is_active.is_(False))
                                  .order_by(User.full_name))).scalars())


async def stand_in(db: AsyncSession, by, cashier_id: uuid.UUID) -> User:
    """The cashier whose sale or shift `by` sends."""
    if not can_approve(by):
        raise HTTPException(403, "إرسال فواتير موظف آخر للمشرف أو المدير فقط")
    found = await stopped_among(db, by, [cashier_id])
    if not found:
        raise HTTPException(403, "لا تُرسل فواتير موظف آخر إلا بعد إيقاف دخوله. من يعمل يرسل فواتيره بحسابه")
    return found[0]
