"""What the settings' first page says of the plan (settings.json)."""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.plans import plans
from app.platform.billing.services.plan_gating import ends_at, get_tenant_by_id, lapse
from app.platform.printing.sheet import day
from app.platform.tenancy import clock
from app.platform.tenancy.context import current_tenant_id

ENDED = ("خلصت، والنظام للعرض بس", "Ended: the system is view only")


async def now(db: AsyncSession) -> dict[str, tuple[str, str]]:
    tenant = await get_tenant_by_id(db, current_tenant_id.get())
    if lapse(tenant):
        return {"plan": ENDED}
    name, end = next(p["short_name"] for p in plans() if p["id"] == tenant.plan), ends_at(tenant)
    if not end:
        return {"plan": (name["ar"], name["en"])}
    until = clock.local_date(end)
    return {"plan": (f"{name['ar']} · لحد {day(until, 'ar')}", f"{name['en']} · until {day(until, 'en')}")}
