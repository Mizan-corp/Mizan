"""What the settings' first page says of the look (settings.json)."""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.tenancy.context import bound_tenant_id
from app.platform.tenancy.models import Tenant
from app.platform.themes import service


async def now(db: AsyncSession) -> dict[str, tuple[str, str]]:
    theme = await service.resolved(db, await db.get(Tenant, bound_tenant_id()))
    return {"look": (theme["name"], theme.get("name_en") or theme["name"])}
