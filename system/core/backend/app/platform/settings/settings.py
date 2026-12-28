"""The tax page's values (settings.json): the workspace's own settings, which documents read (vat.py)."""
from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.framework.settings import Refused
from app.platform.settings import business_profile, countries, vat
from app.platform.settings.branding import upsert_setting
from app.platform.tenancy.context import bound_tenant_id


async def values(db: AsyncSession) -> dict[str, Any]:
    v = await vat.vat_settings(db)
    written = await db.scalar(text("SELECT value FROM store_settings WHERE tenant_id = :t AND key = 'currency'"),
                              {"t": bound_tenant_id()})
    symbol = countries.profile(await countries.workspace_country(db))["currency"]["symbol"]
    return {"vat_registered": v.registered, "prices_include_vat": v.prices_include_vat,
            "tax_number": vat.format_tax_number(v.tax_number), "currency": written or symbol}


async def save(db: AsyncSession, changes: dict[str, Any], user) -> None:
    now = await vat.vat_settings(db)
    try:
        number = vat.clean_tax_number(changes.get("tax_number", now.tax_number))
    except ValueError as e:
        raise Refused({"tax_number": (str(e), "A tax registration number is 9 digits, like 123-456-789.")}) from None
    if changes.get("vat_registered", now.registered) and not number:
        raise Refused({"tax_number": ("اكتب رقم التسجيل الضريبي، أو اقفل الضريبة.",
                                      "Write the tax registration number, or turn VAT off.")})
    for key in ("vat_registered", "prices_include_vat"):
        if key in changes:
            await upsert_setting(db, key, "true" if changes[key] else "false")
    if "tax_number" in changes:
        await upsert_setting(db, "tax_number", number)
        await db.flush()
        await business_profile.settle(db, user.tenant_id)
