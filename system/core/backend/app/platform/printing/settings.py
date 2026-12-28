"""The printing engine's values (settings.json): the roll's width is on the workspace's printer profile,
the paper of PDF documents among its settings."""
from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.printing.roll import roll_width, set_roll_width
from app.platform.printing.routes import get_paper_size
from app.platform.settings.branding import upsert_setting


async def values(db: AsyncSession) -> dict[str, Any]:
    # The paper used to be written by hand; whatever wasn't A4 has always printed as a roll (pdf_css).
    paper = await get_paper_size(db) or ""
    return {"roll_width": await roll_width(db), "paper_size": "A4" if paper.upper() == "A4" else "80mm"}


async def save(db: AsyncSession, changes: dict[str, Any], user) -> None:
    if "roll_width" in changes:
        await set_roll_width(db, changes["roll_width"])
    if "paper_size" in changes:
        await upsert_setting(db, "paper_size", changes["paper_size"])
