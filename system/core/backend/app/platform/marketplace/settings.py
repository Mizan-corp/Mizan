"""What the settings' first page says of «شكل الشغل» (settings.json)."""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.framework import shape


async def now(db: AsyncSession) -> dict[str, tuple[str, str]]:
    # The parts that are on, as its page lists them.
    on = [s.label for s in (await shape.drawn(db, await shape.play(db)))[0] if s.on]
    return {"work": ("، ".join(n[0] for n in on), ", ".join(n[1] for n in on))}
