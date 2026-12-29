"""What sales keeps elsewhere than its own store (settings.json): the words on the sale's receipt, with the
workspace's printer settings where the receipt reads them, shown on the receipt itself before they are saved;
and each role's maximum discount (services/discounts.py)."""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.sales.services import discounts, receipts
from app.framework.settings import Preview
from app.platform.printing.roll import WIDTHS, receipt_words, set_receipt_words


async def values(db: AsyncSession) -> dict[str, Any]:
    above, below = await receipt_words(db)
    most = {f"{discounts.SETTING}@{code}": float(percent) for code, percent in (await discounts.limits(db)).items()}
    return {"header_note": above or "", "footer_note": below or "", **most}


async def save(db: AsyncSession, changes: dict[str, Any], user) -> None:
    most = {name.partition("@")[2]: Decimal(str(changes.pop(name))) for name in list(changes) if name.startswith(f"{discounts.SETTING}@")}
    if most:
        await discounts.set_limits(db, most, user)
    if changes:
        kept = await values(db)
        await set_receipt_words(db, **{key: changes.get(key, kept[key]) for key in ("header_note", "footer_note")})


async def preview(db: AsyncSession, section: str, values: dict[str, Any], lang: str, user) -> Preview:
    width = values["printing.roll_width"]
    html = await receipts.sample(db, width=width, lang=lang, notes=(values["sales.header_note"], values["sales.footer_note"]),
                                 cashier=user.full_name or user.username or "")
    return Preview(html, WIDTHS[width])
