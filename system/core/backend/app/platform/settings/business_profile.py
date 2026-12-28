"""The business profile (PLAN E1-07, ERP-GAPS G33): what a shop says of itself, written in one place.

The details documents print stay in the settings they always were (`store_name`, `store_phone`,
`store_address`, `tax_number`, the logo, the names of the sign-in page), so invoices and receipts read
them as before; the others, and which details are shown, are the JSON setting `business_profile`.

Each detail has its own switch, off until the owner turns it on: they were typed for invoices, not for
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

from app.platform.settings import vat
from app.platform.settings.countries import phone as phones
from app.platform.settings.countries import workspace_country

KEY = "business_profile"
# Kept in the setting the documents read.
SETTINGS = {"name": "store_name", "name_ar": "company_name_ar", "name_en": "company_name_en", "logo_url": "logo_url",
            "phone": "store_phone", "address": "store_address", "tax_number": "tax_number"}
# Kept in the profile's own setting, with the longest each may be.
OWN = {"phone2": 40, "whatsapp": 40, "greeting_ar": 300, "greeting_en": 300, "email": 200, "address_en": 300, "map_url": 500,
       "facebook": 300, "instagram": 300, "review_url": 500, "commercial_register": 40}
LONGEST = {"name": 120, "name_ar": 120, "name_en": 120, "logo_url": 500, "phone": 40, "address": 300, "tax_number": 20, **OWN}
# What each switch shows; it can be on only while one of these is written.
DETAILS = {"name": ("name", "name_ar", "name_en"), "logo": ("logo_url",), "phone": ("phone",), "phone2": ("phone2",),
           "whatsapp": ("whatsapp",), "email": ("email",), "address": ("address", "address_en"), "map": ("map_url",),
           "facebook": ("facebook",), "instagram": ("instagram",), "review": ("review_url",),
           "register": ("commercial_register",), "tax_number": ("tax_number",)}

_EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]{2,}$")
_PHONE = re.compile(r"^[+()\d٠-٩][\d٠-٩\s()\-/+]*$")

PROBLEMS = {
    "long": ("{field}: أقصى طول {n} حرف", "{field}: at most {n} characters"),
    "unknown": ("خانة غير معروفة: {field}", "Unknown field: {field}"),
    "phone": ("اكتب رقم التليفون أرقام بس، زي 062 333 4444 أو 19123", "Write the phone number in digits, like 062 333 4444 or 19123"),
    "whatsapp": ("رقم الواتساب لازم يكون موبايل، زي 01012345678، أو رقم دولي يبدأ بـ +",
                 "The WhatsApp number must be a mobile, like 01012345678, or an international number starting with +"),
    "email": ("اكتب البريد كامل، زي shop@example.com", "Write the full email, like shop@example.com"),
    "map_url": ("انسخ رابط المحل من خرائط جوجل (زرار «مشاركة»)", "Copy the shop's link from Google Maps (its Share button)"),
    "facebook": ("الرابط لازم يكون صفحة على فيسبوك", "The link must be a Facebook page"),
    "instagram": ("الرابط لازم يكون حساب على إنستجرام", "The link must be an Instagram account"),
    "review_url": ("انسخ رابط التقييم من حساب المحل على جوجل", "Copy the review link from the shop's Google profile"),
    "tax_number": ("رقم التسجيل الضريبي يتكون من 9 أرقام، زي 123-456-789", "The tax number is 9 digits, like 123-456-789"),
    "vat": ("المحل مسجل في ضريبة القيمة المضافة: الرقم الضريبي ماينفعش يبقى فاضي",
            "The shop is registered for VAT, so the tax number can't be empty"),
    "logo_url": ("ارفع الشعار من زرار الرفع", "Upload the logo with its button"),
}


class ProfileError(ValueError):
    """A detail that can't be saved: `field`, and why in the screen's language."""

    def __init__(self, field: str, problem: str, lang: str = "ar", **words):
        self.field = field
        super().__init__(PROBLEMS[problem][1 if lang == "en" else 0].format(field=field, **words))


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


def clean(field: str, value: object, country: str, lang: str = "ar") -> str:
    """One detail, checked and written the way it is kept; '' when empty. Raises ProfileError."""
    from app.platform.site import outside_links as links

    if field not in LONGEST:
        raise ProfileError(field, "unknown", lang)
    v = str(value if value is not None else "").strip()
    if len(v) > LONGEST[field]:
        raise ProfileError(field, "long", lang, n=LONGEST[field])
    if not v:
        return ""
    if field in ("phone", "phone2") and not (_PHONE.match(v) and len(re.findall(r"\d", v)) >= 5):
        raise ProfileError(field, "phone", lang)
    if field == "whatsapp" and not _whatsapp_digits(v, country):
        raise ProfileError(field, "whatsapp", lang)
    if field == "email":
        v = v.lower()
        if not _EMAIL.match(v):
            raise ProfileError(field, "email", lang)
    for name, allowed in (("map_url", links.google_maps_link), ("facebook", links.facebook_link),
                          ("instagram", links.instagram_link), ("review_url", links.google_review_link)):
        if field == name:
            v = _link(v)
            if not allowed(v):
                raise ProfileError(field, name, lang)
    if field == "tax_number":
        try:
            v = vat.clean_tax_number(v)
        except ValueError:
            raise ProfileError(field, "tax_number", lang) from None
    return v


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


async def load(db: AsyncSession, tenant_id: uuid.UUID) -> dict:
    """What the settings screen shows: every detail, and which are on the site."""
    values, show = await _read(db, tenant_id)
    return {"values": {**values, "tax_number": vat.format_tax_number(values["tax_number"])}, "show": show}


async def save(db: AsyncSession, tenant_id: uuid.UUID, values: dict, show: dict, lang: str = "ar") -> None:
    """Write the details and switches given, leaving the others. All of it or, on a ProfileError, none."""
    from app.platform.settings.branding import upsert_setting

    country = await workspace_country(db, tenant_id)
    now, shown = await _read(db, tenant_id)
    new = {field: clean(field, value, country, lang) for field, value in values.items()}
    for detail in show:
        if detail not in DETAILS:
            raise ProfileError(detail, "unknown", lang)
    if new.get("logo_url") and new["logo_url"] != now["logo_url"]:
        raise ProfileError("logo_url", "logo_url", lang)  # only its upload writes one
    if new.get("tax_number") == "" and now["tax_number"] and (await vat.vat_settings(db)).registered:
        raise ProfileError("tax_number", "vat", lang)
    for field, key in SETTINGS.items():
        if field in new and new[field] != now[field]:
            await upsert_setting(db, key, new[field])
    await _write(db, {**now, **new}, {**shown, **{d: value is True for d, value in show.items()}})


async def _write(db: AsyncSession, values: dict, show: dict) -> None:
    from app.platform.settings.branding import upsert_setting

    switches = {d: on and _filled(d, values) for d, on in show.items()}
    await upsert_setting(db, KEY, json.dumps({"values": {k: values[k] for k in OWN if values[k]}, "show": switches}, ensure_ascii=False))


async def settle(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    """After the general settings changed a detail kept there: one emptied is switched off for good."""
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
