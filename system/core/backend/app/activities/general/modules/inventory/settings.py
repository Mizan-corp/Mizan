"""What the settings' first page says of the branches (settings.json)."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models.warehouse import Warehouse


async def now(db: AsyncSession) -> dict[str, tuple[str, str]]:
    names = (await db.scalars(select(Warehouse.name).where(Warehouse.is_active).order_by(Warehouse.code, Warehouse.name))).all()
    if len(names) > 3:
        return {"branches": (f"{len(names)} فروع ومخازن", f"{len(names)} branches and stores")}
    return {"branches": ("، ".join(names), ", ".join(names))}
