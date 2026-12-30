"""The shop's details (business_profile.py) and the tax page's values (vat.py), which documents read; and what
the first page says of them, of the extra fields and of the stages."""
from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.framework import fields, layouts, stages
from app.framework.activation import get_active_modules
from app.framework.hooks import workspace_activity
from app.framework.screens import installed
from app.framework.settings import Check, Refused, counted, picture
from app.platform.settings import business_profile, countries, vat
from app.platform.settings.branding import SIGN_IN_LOOKS, store_cover, upsert_setting
from app.platform.settings.shop_name import shop_name, shop_of
from app.platform.tenancy.context import bound_tenant_id


# The sign-in page, as store_settings keeps it (system_api/routers/tenants.py tells it before anyone signs in).
SIGN_IN = ("login_look", "login_title", "login_subtitle", "login_support_contact", "login_cover_url")
CREDIT = "login_show_powered_by"
DETAILS = ("logo_url", "phone", "whatsapp", "address", "address_en", "phone2", "email", "map_url", "facebook", "instagram",
           "review_url", "commercial_register")


async def values(db: AsyncSession) -> dict[str, Any]:
    v = await vat.vat_settings(db)
    kept = dict((await db.execute(text("SELECT key, value FROM store_settings WHERE tenant_id = :t AND key = ANY(:keys)"),
                                  {"t": bound_tenant_id(), "keys": ["currency", CREDIT, *SIGN_IN]})).tuples().all())
    symbol = countries.profile(await countries.workspace_country(db))["currency"]["symbol"]
    details, _ = await business_profile.load(db)
    ar, en = business_profile.names(details)
    return {**{key: details[key] for key in DETAILS}, "name": ar or await shop_name(db, None), "name_en": en,
            "vat_registered": v.registered, "prices_include_vat": v.prices_include_vat,
            "tax_number": vat.format_tax_number(v.tax_number), "currency": kept.get("currency") or symbol,
            **{key: kept.get(key) or "" for key in SIGN_IN}, CREDIT: kept.get(CREDIT) != "false",
            "login_look": kept.get("login_look") if kept.get("login_look") in SIGN_IN_LOOKS else SIGN_IN_LOOKS[0]}


async def save(db: AsyncSession, changes: dict[str, Any], user) -> None:
    if mine := {key: value for key, value in changes.items() if key in ("name", "name_en", *DETAILS)}:
        await business_profile.save(db, mine)
    if "logo_url" in mine:  # a site that wears the workspace's look wears its logo
        from app.platform.site.service import refresh_activation_themes

        await refresh_activation_themes(db, commit=False)
    page = {key: value for key, value in changes.items() if key in (CREDIT, *SIGN_IN)}
    if page.get("login_cover_url"):
        page["login_cover_url"] = await store_cover(db, *picture(page["login_cover_url"]))
    for key, value in page.items():
        await upsert_setting(db, key, value if key != CREDIT else "true" if value else "false")
    if set(changes) - set(mine) - set(page):
        await _save_tax(db, changes, user)


async def _save_tax(db: AsyncSession, changes: dict[str, Any], user) -> None:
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


async def _heading(db: AsyncSession) -> tuple[dict[str, str], tuple[str, ...]]:
    """The shop's name in each language, and what its papers are headed with but nobody wrote: not the
    address of a shop that has none. (The name is never one of them: a shop that wrote none goes by its
    workspace's.)"""
    ar, en = [await shop_of(db, lang) for lang in ("ar", "en")]
    there = {"phone": ar["phone"], "address": ar["address"] or await _has_no_address(db)}
    return {"ar": ar["name"], "en": en["name"]}, tuple(key for key, written in there.items() if not written)


MISSING = {("phone",): ("تليفون المحل", "phone"), ("address",): ("عنوان المحل", "address"),
           ("phone", "address"): ("تليفون المحل وعنوانه", "phone and address")}


async def _has_no_address(db: AsyncSession) -> bool:
    return await db.scalar(text("SELECT value FROM store_settings WHERE tenant_id = :t AND key = :k"),
                           {"t": bound_tenant_id(), "k": NO_ADDRESS}) == "true"


async def none(db: AsyncSession, has_none: bool) -> None:
    await upsert_setting(db, NO_ADDRESS, "true" if has_none else "false")
    await db.flush()


async def now(db: AsyncSession) -> dict[str, tuple[str, str]]:
    name, missing = await _heading(db)
    activity, active = await workspace_activity(db), await get_active_modules(db)
    extra = sum([len(await fields.fields_for(db, record, activity)) for record, form in layouts.forms().items() if record in fields.RECORDS and installed(form["module"], active)])
    moving = [stages.RECORD_LABELS.get(r, (r, r)) for r in stages.records_on(active)]
    lacks = MISSING.get(missing)
    return {"shop": (f"{name['ar']} · ناقص {lacks[0]}", f"{name['en']} · no {lacks[1].replace(' and ', ' or ')}") if lacks else (name["ar"], name["en"]),
            "fields": (counted(extra, "خانة واحدة", "خانتين", "خانات", "خانة"), f"{extra} field{'' if extra == 1 else 's'}")
            if extra else ("مفيش", "None"),
            "stages": ("، ".join(ar for ar, _ in moving), ", ".join(en for _, en in moving)) if moving else ("مفيش", "None")}


async def checks(db: AsyncSession) -> list[Check]:
    _, missing = await _heading(db)
    ar, en = MISSING.get(missing, ("", ""))
    ask_none = ("مفيش عنوان للمحل", "The shop has no address") if "address" in missing else ("", "")
    out = [Check("shop", not missing, "بيانات المحل", "Shop details", f"اكتب {ar}", f"Write the shop's {en}",
                 "بيتطبع على كل إيصال وفاتورة، ومكانه فاضي دلوقتي.", "It is printed on every receipt and invoice, and its place is empty now.",
                 *ask_none, missing)]
    v = await vat.vat_settings(db)
    if v.registered:  # an old shop may be registered without its number
        out.append(Check("tax", bool(v.tax_number), "الضريبة", "Tax", "اكتب رقم التسجيل الضريبي", "Write the tax registration number",
                         "بيتطبع على كل فاتورة ضريبية.", "It is printed on every tax invoice.",
                         missing=() if v.tax_number else ("tax_number",)))
    return out
