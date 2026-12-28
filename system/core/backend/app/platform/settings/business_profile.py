"""The business profile (PLAN E1-07, ERP-GAPS G33): what a shop says of itself, written in one place.

The details documents print stay in the settings they always were (`store_name`, `store_phone`,
`store_address`, `tax_number`, the logo, the names of the sign-in page), so invoices and receipts read
them as before; the others, and which details are shown, are the JSON setting `business_profile`.

The details are written on the shop's own settings page (settings.py). Each has its own switch, declared
by the website module and off until the owner turns it on: they were typed for invoices, not for
strangers (docs/core-site-reflection-scope.md). `published()` is the only reader for the public site
and returns the switched-on details alone. A detail emptied is switched off, so writing another one
there later doesn't publish it.
"""
from __future__ import annotations

import json
import re
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.framework.settings import Refused, picture
from app.platform.settings import vat
from app.platform.settings.countries import phone as phones
from app.platform.settings.countries import workspace_country
from app.platform.tenancy.context import bound_tenant_id

KEY = "business_profile"
# Kept in the setting the documents read.
SETTINGS = {"name": "store_name", "name_ar": "company_name_ar", "name_en": "company_name_en", "logo_url": "logo_url",
            "phone": "store_phone", "address": "store_address", "tax_number": "tax_number"}
# Kept in the profile's own setting.
OWN = ("phone2", "whatsapp", "greeting_ar", "greeting_en", "email", "address_en", "map_url", "facebook", "instagram",
       "review_url", "commercial_register")
# What each switch shows; it can be on only while one of these is written.
DETAILS = {"name": ("name", "name_ar", "name_en"), "logo": ("logo_url",), "phone": ("phone",), "phone2": ("phone2",),
           "whatsapp": ("whatsapp",), "email": ("email",), "address": ("address", "address_en"), "map": ("map_url",),
           "facebook": ("facebook",), "instagram": ("instagram",), "review": ("review_url",),
           "register": ("commercial_register",), "tax_number": ("tax_number",)}

_EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]{2,}$")
_PHONE = re.compile(r"^[+()\d٠-٩][\d٠-٩\s()\-/+]*$")

PROBLEMS = {
    "name": ("اكتب اسم المحل.", "Write the shop's name."),
    "phone": ("اكتب رقم التليفون أرقام بس، زي 062 333 4444 أو 19123.", "Write the phone number in digits, like 062 333 4444 or 19123."),
    "whatsapp": ("رقم الواتساب لازم يكون موبايل، زي 01012345678، أو رقم دولي يبدأ بـ +.",
                 "The WhatsApp number must be a mobile, like 01012345678, or an international number starting with +."),
    "email": ("اكتب الإيميل كامل، زي shop@example.com.", "Write the full email, like shop@example.com."),
    "map_url": ("انسخ رابط المحل من خرائط جوجل (زرار «مشاركة»).", "Copy the shop's link from Google Maps (its Share button)."),
    "facebook": ("الرابط لازم يكون صفحة على فيسبوك.", "The link must be a Facebook page."),
    "instagram": ("الرابط لازم يكون حساب على إنستجرام.", "The link must be an Instagram account."),
    "review_url": ("انسخ رابط التقييم من حساب المحل على جوجل.", "Copy the review link from the shop's Google profile."),
}


def _link(value: str) -> str:
    """An address as an owner pastes it, with or without https://."""
    return value if re.match(r"^[a-z][a-z0-9+.\-]*:", value, re.I) else f"https://{value}"


def _whatsapp_digits(value: str, country: str) -> str | None:
    """The number's digits for wa.me: a mobile of the shop's country, or a written-out foreign number."""
    local = phones.normalize(value, country)
    if local:
        return local[1:]
    digits = phones.wa_digits(value, country) or ""
    return digits if value.strip().startswith(("+", "00")) and 8 <= len(digits) <= 15 else None


def is_phone(value: str) -> bool:
    return bool(_PHONE.match(value)) and len(re.findall(r"\d", value)) >= 5


def _clean(field: str, value: str, country: str) -> str | None:
    """One detail, written the way it is kept; '' when empty, None when it is wrong (PROBLEMS says how)."""
    from app.platform.site import outside_links as links

    v = value.strip()
    if not v:
        return None if field == "name" else ""
    if field in ("phone", "phone2"):
        return v if is_phone(v) else None
    if field == "whatsapp":
        return v if _whatsapp_digits(v, country) else None
    if field == "email":
        return v.lower() if _EMAIL.match(v) else None
    allowed = {"map_url": links.google_maps_link, "facebook": links.facebook_link, "instagram": links.instagram_link,
               "review_url": links.google_review_link}.get(field)
    if allowed:
        return _link(v) if allowed(_link(v)) else None
    return v


def names(values: dict[str, str]) -> tuple[str, str]:
    """The shop's name in Arabic and in English, as its papers print it ("" when it has none in English).
    There were three fields: the papers' own name, kept still, and one for each language."""
    ar = values["name_ar"] or values["name"]
    return ar, values["name_en"] or (values["name"] if values["name"] != ar else "")


def _filled(detail: str, values: dict[str, str]) -> bool:
    """Whether the detail has something to show. The site draws its own uploads only, so a logo kept as
    an address elsewhere can't be shown until it's uploaded."""
    if detail == "logo":
        return values["logo_url"].startswith("/uploads/")
    return any(values[f].strip() for f in DETAILS[detail])


def _record(raw: str | None) -> tuple[dict[str, str], dict[str, bool]]:
    """The profile's own values and its switches, from its setting; anything unreadable is empty and off."""
    try:
        record = json.loads(raw or "{}")
    except ValueError:
        record = {}
    record = record if isinstance(record, dict) else {}
    values = record.get("values") if isinstance(record.get("values"), dict) else {}
    show = record.get("show") if isinstance(record.get("show"), dict) else {}
    return ({k: values[k] if isinstance(values.get(k), str) else "" for k in OWN}, {k: show.get(k) is True for k in DETAILS})


def _parse(rows: dict[str, str]) -> tuple[dict[str, str], dict[str, bool]]:
    """Every detail and its switch, from the settings they are kept in ({key: value})."""
    own, show = _record(rows.get(KEY))
    values = {**{field: str(rows.get(key) or "") for field, key in SETTINGS.items()}, **own}
    return values, {d: show[d] and _filled(d, values) for d in DETAILS}


async def _read(db: AsyncSession, tenant_id: uuid.UUID) -> tuple[dict[str, str], dict[str, bool]]:
    return _parse(dict((await db.execute(text("SELECT key, value FROM store_settings WHERE tenant_id = :t AND key = ANY(:keys)"),
                                         {"t": tenant_id, "keys": [KEY, *SETTINGS.values()]})).all()))


async def load(db: AsyncSession) -> tuple[dict[str, str], dict[str, bool]]:
    """Every detail, and which of them the site shows."""
    return await _read(db, bound_tenant_id())


async def save(db: AsyncSession, values: dict[str, str]) -> None:
    """Write the details given (a "logo_url" as the new picture, or ""), leaving the others and the
    switches. All of them or, Refused, none; the caller commits."""
    from app.platform.settings.branding import store_logo, upsert_setting

    country = await workspace_country(db, bound_tenant_id())
    now, shown = await load(db)
    new = {field: _clean(field, value, country) for field, value in values.items() if field != "logo_url"}
    if wrong := {field: PROBLEMS["phone" if field == "phone2" else field] for field, value in new.items() if value is None}:
        raise Refused(wrong)
    if "name" in new or "name_en" in new:
        ar, en = names(now)
        new["name"] = new["name_ar"] = new.get("name", ar)
        new.setdefault("name_en", en)
    if "logo_url" in values:
        new["logo_url"] = await store_logo(db, *picture(values["logo_url"])) if values["logo_url"] else ""
    for field, key in SETTINGS.items():
        if field in new and new[field] != now[field]:
            await upsert_setting(db, key, new[field])
    await _write(db, {**now, **new}, shown)
    await db.flush()


async def show(db: AsyncSession, switches: dict[str, bool]) -> None:
    """Show these details on the site, or not. One with nothing to show is Refused."""
    values, shown = await load(db)
    if empty := {d: ("اكتبه الأول.", "Write it first.") if d != "logo" else ("ارفعه الأول.", "Upload it first.")
                 for d, on in switches.items() if on and not _filled(d, values)}:
        raise Refused(empty)
    await _write(db, values, {**shown, **switches})
    await db.flush()


async def _write(db: AsyncSession, values: dict, show: dict) -> None:
    from app.platform.settings.branding import upsert_setting

    switches = {d: on and _filled(d, values) for d, on in show.items()}
    await upsert_setting(db, KEY, json.dumps({"values": {k: values[k] for k in OWN if values[k]}, "show": switches}, ensure_ascii=False))


async def settle(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    """After a detail kept in a setting of its own was changed there: one emptied is switched off for good."""
    values, show = await _read(db, tenant_id)
    if any(show.values()) or await db.scalar(text("SELECT 1 FROM store_settings WHERE tenant_id = :t AND key = :k"),
                                             {"t": tenant_id, "k": KEY}):
        await _write(db, values, show)


# The settings above as one JSON object, for a query that already reads the workspace `{tenant}`: the
# public site takes them with the site's own row, so a page view costs no more reads.
ROWS_SQL = ("(SELECT jsonb_object_agg(s.key, s.value) FROM store_settings s WHERE s.tenant_id = {tenant} AND s.key IN ("
            + ", ".join(f"'{k}'" for k in (KEY, *SETTINGS.values())) + "))")


def published(rows: dict[str, str] | None, country: str | None) -> dict:
    """The details the owner shows on the site, and nothing else. Each is absent when it is off:
    {"name": {"ar", "en"}, "logo", "phones": [...], "whatsapp": {"digits", "number", "greeting"}, "email",
    "address": {"ar", "en"}, "map", "facebook", "instagram", "review", "register", "tax_number"}."""
    v, show = _parse(rows if isinstance(rows, dict) else {})
    out: dict = {}
    if show["name"]:
        out["name"] = _both(v["name_ar"] or v["name"], v["name_en"] or v["name"])
    if show["logo"]:
        out["logo"] = v["logo_url"]
    numbers = [v[p] for p in ("phone", "phone2") if show[p]]
    if numbers:
        out["phones"] = numbers
    digits = _whatsapp_digits(v["whatsapp"], country) if show["whatsapp"] else None
    if digits:
        out["whatsapp"] = {"digits": digits, "number": v["whatsapp"], "greeting": _both(v["greeting_ar"], v["greeting_en"])}
    if show["address"]:
        out["address"] = _both(v["address"], v["address_en"])
    for detail, field in (("email", "email"), ("map", "map_url"), ("facebook", "facebook"), ("instagram", "instagram"),
                          ("review", "review_url"), ("register", "commercial_register")):
        if show[detail]:
            out[detail] = v[field]
    if show["tax_number"]:
        out["tax_number"] = vat.format_tax_number(v["tax_number"])
    return out


def _both(ar: str, en: str) -> dict[str, str]:
    return {lang: words for lang, words in (("ar", ar.strip()), ("en", en.strip())) if words}
