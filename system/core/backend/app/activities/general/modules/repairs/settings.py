"""The intake receipt's settings (settings.json): its conditions and the paper it prints on, which
receipt.py keeps and reads."""
from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.repairs import receipt
from app.activities.general.modules.repairs.schemas import ReceiptSettings
from app.framework.settings import Preview
from app.platform.printing.roll import WIDTHS, roll_width

SHEETS = {"A5": (148, 210), "A4": (210, 297)}


async def values(db: AsyncSession) -> dict[str, Any]:
    own = await receipt.settings_of(db)
    return {**own.model_dump(), "paper": own.paper if own.paper in SHEETS else "roll"}


async def save(db: AsyncSession, changes: dict[str, Any], user) -> None:
    wanted = {**await values(db), **changes}
    await receipt.save_settings(db, _settings(wanted, await roll_width(db)))


async def preview(db: AsyncSession, section: str, values: dict[str, Any], lang: str, user) -> Preview:
    own = _settings({key: values[f"repairs.{key}"] for key in ReceiptSettings.model_fields}, values["printing.roll_width"])
    return Preview(await receipt.sample(db, own, lang), *(SHEETS.get(own.paper) or (WIDTHS[own.paper],)))


def _settings(values: dict[str, Any], roll: str) -> ReceiptSettings:
    """A roll is the shop's one roll, as wide as the printing page says."""
    return ReceiptSettings(**{**values, "paper": roll if values["paper"] == "roll" else values["paper"]})
