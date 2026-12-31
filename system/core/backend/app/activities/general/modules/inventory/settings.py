"""What the settings' first page says of the branches, and of the notice about low items (settings.json)."""
from __future__ import annotations

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models.warehouse import Warehouse
from app.framework.loader import registry
from app.platform.permissions.branches import in_order


async def now(db: AsyncSession) -> dict[str, tuple[str, str]]:
    names = (await db.scalars(select(Warehouse.name).where(Warehouse.is_active).order_by(text(in_order("warehouses"))))).all()
    low = (await registry.get_settings(db, "inventory"))["values"].get("enable_reorder_alerts", True)
    return {
        "branches": (f"{len(names)} فروع ومخازن", f"{len(names)} branches and stores") if len(names) > 3 else ("، ".join(names), ", ".join(names)),
        "notifications": ("تنبيه النواقص شغّال", "Low-stock notice on") if low else ("تنبيه النواقص مقفول", "Low-stock notice off"),
    }
