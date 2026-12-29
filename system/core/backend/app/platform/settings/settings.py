"""The tax page's values (settings.json): the workspace's own settings, which documents read (vat.py); and
what the first page says of the shop's details, its extra fields and its stages."""
from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.framework import fields, layouts, stages
from app.framework.activation import get_active_modules
from app.framework.hooks import workspace_activity
from app.framework.screens import installed
from app.framework.settings import Check, Refused, counted
from app.platform.settings import business_profile, countries, vat
from app.platform.settings.branding import upsert_setting
from app.platform.settings.shop_name import shop_of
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


NO_ADDRESS = "shop_has_no_address"  # the shop's own answer to "write the address"


async def _heading(db: AsyncSession) -> tuple[dict[str, str], tuple[str, str] | None]:
    """The shop's name in each language, and what its papers are headed with but nobody wrote: not the
    address of a shop that has none. (The name is never one of them: a shop that wrote none goes by its
    workspace's.)"""
    ar, en = [await shop_of(db, lang) for lang in ("ar", "en")]
    phone, address = bool(ar["phone"]), bool(ar["address"]) or await _has_no_address(db)
    missing = None if phone and address else ("عنوان المحل", "address") if phone else ("تليفون المحل", "phone") if address \
        else ("تليفون المحل وعنوانه", "phone and address")
    return {"ar": ar["name"], "en": en["name"]}, missing


async def _has_no_address(db: AsyncSession) -> bool:
    return await db.scalar(text("SELECT value FROM store_settings WHERE tenant_id = :t AND key = :k"),
                           {"t": bound_tenant_id(), "k": NO_ADDRESS}) == "true"


async def none(db: AsyncSession, has_none: bool) -> None:
    await upsert_setting(db, NO_ADDRESS, "true" if has_none else "false")
    await db.flush()


async def now(db: AsyncSession) -> dict[str, tuple[str, str]]:
    name, missing = await _heading(db)
    activity, active = await workspace_activity(db), await get_active_modules(db)
    extra = sum([len(await fields.fields_for(db, record, activity)) for record in layouts.forms() if record in fields.RECORDS])
    moving = [stages.RECORD_LABELS.get(r, (r, r)) for r, module in stages.stage_records().items() if installed(module, active)]
    return {"shop": (f"{name['ar']} · ناقص {missing[0]}", f"{name['en']} · no {missing[1].replace(' and ', ' or ')}") if missing else (name["ar"], name["en"]),
            "fields": (counted(extra, "خانة واحدة", "خانتين", "خانات", "خانة"), f"{extra} field{'' if extra == 1 else 's'}")
            if extra else ("مفيش", "None"),
            "stages": ("، ".join(ar for ar, _ in moving), ", ".join(en for _, en in moving))}


async def checks(db: AsyncSession) -> list[Check]:
    _, missing = await _heading(db)
    ar, en = missing or ("", "")
    ask_none = ("مفيش عنوان للمحل", "The shop has no address") if "address" in en else ("", "")
    out = [Check("shop", not missing, "بيانات المحل", "Shop details", f"اكتب {ar}", f"Write the shop's {en}",
                 "بيتطبع على كل إيصال وفاتورة، ومكانه فاضي دلوقتي.", "It is printed on every receipt and invoice, and its place is empty now.",
                 *ask_none)]
    v = await vat.vat_settings(db)
    if v.registered:  # an old shop may be registered without its number
        out.append(Check("tax", bool(v.tax_number), "الضريبة", "Tax", "اكتب رقم التسجيل الضريبي", "Write the tax registration number",
                         "بيتطبع على كل فاتورة ضريبية.", "It is printed on every tax invoice."))
    return out
