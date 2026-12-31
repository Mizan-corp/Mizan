"""Repairs: what a repair's invoice says besides what was sold (framework/printed.py)."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.repairs import warranty
from app.activities.general.modules.repairs.models import RepairTicket
from app.platform.tenancy.context import bound_tenant_id


async def lines(db: AsyncSession, record_id: uuid.UUID, lang: str) -> list[str]:
    """Its warranty, once the device is handed over; an invoice made before that has no date to give yet."""
    until = await db.scalar(select(RepairTicket.warranty_until).where(
        RepairTicket.tenant_id == bound_tenant_id(), RepairTicket.id == record_id))
    return [warranty.on_paper(until, lang)] if until else []
