"""The words on the sale's receipt (settings.json): kept with the workspace's printer settings, where the
receipt reads them, and shown on the receipt itself before they are saved."""
from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.sales.services import receipts
from app.framework.settings import Preview
from app.platform.printing.roll import WIDTHS, receipt_words, set_receipt_words


async def values(db: AsyncSession) -> dict[str, Any]:
    above, below = await receipt_words(db)
    return {"header_note": above or "", "footer_note": below or ""}


async def save(db: AsyncSession, changes: dict[str, Any], user) -> None:
    await set_receipt_words(db, **{**await values(db), **changes})


async def preview(db: AsyncSession, section: str, values: dict[str, Any], lang: str, user) -> Preview:
    width = values["printing.roll_width"]
    html = await receipts.sample(db, width=width, lang=lang, notes=(values["sales.header_note"], values["sales.footer_note"]),
                                 cashier=user.full_name or user.username or "")
    return Preview(html, WIDTHS[width])
