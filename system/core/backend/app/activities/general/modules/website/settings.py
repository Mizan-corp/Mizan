"""Which of the shop's details its website shows (settings.json), and the first WhatsApp message a visitor
finds written: kept with the details themselves (platform/settings/business_profile.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.framework.settings import Refused
from app.platform.settings import business_profile
from app.platform.site.service import get_settings

GREETINGS = ("greeting_ar", "greeting_en")


async def _wears_logo(db: AsyncSession, details: dict[str, str]) -> bool:
    """A site that follows the workspace's look (a switch in the Studio) wears its logo by itself."""
    return bool(details["logo_url"]) and (await get_settings(db)).get("follow_workspace") is True


async def values(db: AsyncSession) -> dict[str, Any]:
    details, shown = await business_profile.load(db)
    return {**shown, "logo": shown["logo"] or await _wears_logo(db, details), **{key: details[key] for key in GREETINGS}}


async def save(db: AsyncSession, changes: dict[str, Any], user) -> None:
    if greetings := {key: value for key, value in changes.items() if key in GREETINGS}:
        await business_profile.save(db, greetings)
    if changes.get("logo") is False and await _wears_logo(db, (await business_profile.load(db))[0]):
        raise Refused({"logo": ("موقعك واخد شكل النظام، فاللوجو ظاهر فيه. تقدر تغيّر ده من الاستوديو.",
                                "Your website follows the system's look, so it shows the logo. You can change that in the Studio.")})
    if switches := {key: value for key, value in changes.items() if key not in GREETINGS}:
        await business_profile.show(db, switches)
