"""What the settings' first page says of the modules (settings.json)."""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.framework.activation import get_active_modules
from app.framework.loader import registry


async def now(db: AsyncSession) -> dict[str, tuple[str, str]]:
    # Those a shop turns on and off itself, as its page counts them.
    chosen = {m.id for m in registry.get_all_manifests() if not (m.kind == "platform" or m.is_core)}
    on = len(chosen & set(await get_active_modules(db)))
    return {"modules": (f"{on} شغّالة", f"{on} on")}
