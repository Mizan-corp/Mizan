"""The look's page (settings.json): the system's colours and its font, kept with the workspace (service.wear)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.framework.settings import Refused
from app.platform.tenancy.context import bound_tenant_id
from app.platform.tenancy.models import Tenant
from app.platform.themes import service

HOUSE = "mizan"  # the font of Mizan's own theme; any other is a family's name


async def _shop(db: AsyncSession) -> Tenant:
    return await db.get(Tenant, bound_tenant_id())


async def values(db: AsyncSession) -> dict[str, Any]:
    tenant = await _shop(db)
    chosen = service.check_font_choice((tenant.palette or {}).get("fonts"))
    if service.current_id(tenant) == service.DEFAULT and not chosen:
        font = HOUSE
    else:
        fonts = (await service.resolved(db, tenant)).get("fonts") or {}
        font = chosen.get("body") or fonts.get("body_arabic") or fonts.get("body") or ""
    return {"theme": service.worn(tenant), "font": font}


async def save(db: AsyncSession, changes: dict[str, Any], user) -> None:
    tenant, now = await _shop(db), await values(db)
    theme, font = changes.get("theme", now["theme"]), changes.get("font", now["font"])
    if theme not in {t["id"] for t in await service.offered(db, tenant)}:
        raise Refused({"theme": ("الألوان دي مش متاحة.", "These colours aren't available.")})
    if not service.is_palette(theme):  # another theme comes with its font
        if changes.get("font") == HOUSE:
            raise Refused({"font": ("الشكل ده ليه خط بتاعه، وخط ميزان مش بيشتغل معاه.", "This theme has a font of its own, and Mizan's doesn't work with it.")})
        font = changes.get("font", "" if theme != now["theme"] else font)
    await service.wear(db, tenant, theme, None if font in (HOUSE, "") else font)


async def now(db: AsyncSession) -> dict[str, tuple[str, str]]:
    tenant = await _shop(db)
    worn = next((t for t in await service.offered(db, tenant) if t["id"] == service.worn(tenant)), None)
    return {"look": (worn["name"], worn.get("name_en") or worn["name"])} if worn else {}
