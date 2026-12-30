"""What repairs keep on the settings pages (settings.json): the intake receipt's conditions and paper, which
receipt.py keeps and reads, and a page that says who sets a price."""
from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.repairs import receipt
from app.activities.general.modules.repairs.schemas import ReceiptSettings
from app.activities.general.modules.repairs.service import stages_of
from app.framework.settings import Preview, counted
from app.platform.permissions.access import names_holding
from app.platform.printing.roll import WIDTHS, roll_width

SHEETS = {"A5": (148, 210), "A4": (210, 297)}


async def _receipt(db: AsyncSession) -> dict[str, Any]:
    own = await receipt.settings_of(db)
    return {**own.model_dump(), "paper": own.paper if own.paper in SHEETS else "roll"}


async def values(db: AsyncSession) -> dict[str, Any]:
    names = await names_holding(db, "repairs:price")
    some, more = names[:2], len(names) - 2
    return {**await _receipt(db),
            "who_prices": {"ar": "، ".join(some) + (f" و{counted(more, 'واحد كمان', 'اتنين كمان', 'كمان', 'كمان')}" if more > 0 else ""),
                           "en": ", ".join(some) + (f" and {more} more" if more > 0 else "")} if names else {"ar": "محدش", "en": "Nobody"}}


async def now(db: AsyncSession) -> dict[str, tuple[str, str]]:
    n = sum(not stage["hidden"] for stage in await stages_of(db))
    paper = (await _receipt(db))["paper"]
    return {"repairs": (f"{counted(n, 'مرحلة واحدة', 'مرحلتين', 'مراحل', 'مرحلة')} · الإيصال على {'رول' if paper == 'roll' else paper}",
                        f"{n} stage{'' if n == 1 else 's'} · Receipt on {'a roll' if paper == 'roll' else paper}")}


async def save(db: AsyncSession, changes: dict[str, Any], user) -> None:
    wanted = {**await _receipt(db), **changes}
    await receipt.save_settings(db, _settings(wanted, await roll_width(db)))


async def preview(db: AsyncSession, section: str, values: dict[str, Any], lang: str, user) -> Preview:
    own = _settings({key: values[f"repairs.{key}"] for key in ReceiptSettings.model_fields}, values["printing.roll_width"])
    return Preview(await receipt.sample(db, own, lang), *(SHEETS.get(own.paper) or (WIDTHS[own.paper],)))


def _settings(values: dict[str, Any], roll: str) -> ReceiptSettings:
    """A roll is the shop's one roll, as wide as the printing page says."""
    return ReceiptSettings(**{**values, "paper": roll if values["paper"] == "roll" else values["paper"]})
