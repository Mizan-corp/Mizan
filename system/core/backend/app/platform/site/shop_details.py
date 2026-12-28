"""The shop's own details on its site (PLAN E1-07): what the business profile shows
(settings/business_profile.published), for the footer, the WhatsApp and phone links and the header.

What the owner wrote on the site itself wins: a detail is only added where the site has none of its
own. A page built from sections (`assemble.py`) takes them as footer lines and as the targets of links
that name no number; a page from before sections (`render.py`) takes them as footer lines and links,
until PLAN M1-40 removes it."""
from __future__ import annotations

import re
from collections.abc import Mapping
from urllib.parse import quote

WORDS = {
    "phone": ("اتصل بنا", "Call us"),
    "whatsapp": ("واتساب", "WhatsApp"),
    "email": ("راسلنا", "Email us"),
    "map": ("الموقع على الخريطة", "See the map"),
    "review": ("قيّمنا على جوجل", "Rate us on Google"),
    "facebook": ("فيسبوك", "Facebook"),
    "instagram": ("إنستجرام", "Instagram"),
    "register": ("سجل تجاري", "Commercial register"),
    "tax_number": ("الرقم الضريبي", "Tax number"),
}


def _words(key: str) -> dict[str, str]:
    return dict(zip(("ar", "en"), WORDS[key], strict=True))


def _pick(value: Mapping[str, str], lang: str) -> str:
    return value.get(lang) or value.get("ar") or value.get("en") or ""


def _number(value: str) -> str:
    """A number as it is written, inside Arabic too: without the isolate «062 333 4444» reads «4444 333 062»."""
    return f"\u2066{value}\u2069"


def _tel(number: str) -> str:
    return re.sub(r"[^+\d]", "", number)


def whatsapp_link(details: Mapping, lang: str | None = None) -> str | None:
    """The chat with the shop, opening with its greeting in `lang` (no greeting when None)."""
    wa = details.get("whatsapp")
    if not wa:
        return None
    greeting = _pick(wa["greeting"], lang) if lang else ""
    return f"https://wa.me/{wa['digits']}" + (f"?text={quote(greeting)}" if greeting else "")


# ---- Pages built from sections ---------------------------------------------------------------

def contacts(details: Mapping, own_whatsapp: str | None) -> dict:
    """What a link that names no number leads to; the site's own WhatsApp first."""
    phones = details.get("phones") or []
    greeting = (details.get("whatsapp") or {}).get("greeting")
    return {k: v for k, v in {
        "whatsapp": own_whatsapp or whatsapp_link(details), "greeting": None if own_whatsapp else greeting,
        "phone": phones[0] if phones else None, "email": details.get("email"), "map": details.get("map")}.items() if v}


def with_identity(site: Mapping | None, details: Mapping) -> dict | None:
    """The site document, with the shop's name and logo where its identity has none."""
    ours = {**({"name": details["name"]} if details.get("name") else {}),
            **({"logo": {"file": details["logo"]}} if details.get("logo") else {})}
    if not ours:
        return site
    own = site.get("identity") if isinstance(site, Mapping) and isinstance(site.get("identity"), Mapping) else {}
    return {**(site or {}), "identity": {**ours, **{k: v for k, v in own.items() if v}}}


def _line(icon: str | None, text: Mapping[str, str] | None, to: dict | None = None, label: Mapping[str, str] | None = None) -> dict:
    return {"icon": icon, "text": text, "link": {"to": to, "label": label, "style": "link"} if to else None}


def footer_lines(details: Mapping) -> list[dict]:
    """How to reach the shop, as the footer's own `contact` list writes it (sections/footer)."""
    same = lambda value: {"ar": value, "en": value}  # noqa: E731
    out = [_line("phone", _words("phone"), {"kind": "phone", "number": n}, same(_number(n))) for n in details.get("phones") or []]
    if details.get("whatsapp"):
        out.append(_line("whatsapp", _words("whatsapp"), {"kind": "whatsapp"}, same(_number(details["whatsapp"]["number"]))))
    if details.get("email"):
        out.append(_line(None, _words("email"), {"kind": "email", "address": details["email"]}, same(details["email"])))
    address, map_to = details.get("address"), {"kind": "map"} if details.get("map") else None
    if address or map_to:
        out.append(_line(None, address or None, map_to, _words("map")))
    if details.get("review"):
        out.append(_line(None, None, {"kind": "outside", "url": details["review"]}, _words("review")))
    return out


def footer_socials(details: Mapping) -> list[dict]:
    return [{"network": n, "link": {"to": {"kind": "outside", "url": details[n]}, "label": _words(n)}}
            for n in ("facebook", "instagram") if details.get(n)]


# What a `contact` or `form` section can show of the profile, in the order it is drawn when none is chosen.
FACTS = ("phone", "whatsapp", "email", "address", "hours", "socials")
_TITLES = {"phone": ("phone", "الهاتف", "Phone"), "whatsapp": ("whatsapp", "واتساب", "WhatsApp"),
           "email": ("Mail", "البريد الإلكتروني", "Email"), "address": ("MapPin", "العنوان", "Address"),
           "hours": ("Clock", "مواعيد العمل", "Opening hours"), "socials": ("Globe", "تابعنا", "Follow us")}
_OPEN_MAP = {"ar": "افتح الموقع على الخريطة", "en": "Open the map"}


def facts(details: Mapping, show=None, hours=None) -> list[dict]:
    """How to reach the shop, one fact at a time: {"kind", "icon", "title", "links": [(words, target)], "text",
    "rows"}. Only what the profile shows; `hours` (rows of {"days", "time"}) are the section's own words until
    the ERP keeps opening hours (ERP-GAPS G27)."""
    same = lambda value: {"ar": value, "en": value}  # noqa: E731
    found = {
        "phone": {"links": [(same(_number(n)), {"kind": "phone", "number": n}) for n in details.get("phones") or []]},
        "whatsapp": {"links": [(same(_number(details["whatsapp"]["number"])), {"kind": "whatsapp"})] if details.get("whatsapp") else []},
        "email": {"links": [(same(details["email"]), {"kind": "email", "address": details["email"]})] if details.get("email") else []},
        "address": {"text": details.get("address"), "links": [(_OPEN_MAP, {"kind": "map"})] if details.get("map") else []},
        "hours": {"rows": list(hours or [])},
        "socials": {"links": [(_words(n), {"kind": "outside", "url": details[n]}, n) for n in ("facebook", "instagram") if details.get(n)]},
    }
    out = []
    for kind in show or FACTS:
        fact = found.get(kind)
        if fact and any(fact.values()):
            icon, ar, en = _TITLES[kind]
            out.append({"kind": kind, "icon": icon, "title": {"ar": ar, "en": en}, "text": None, "links": [], "rows": [], **fact})
    return out


def legal_lines(details: Mapping, lang: str) -> list[tuple[str, str]]:
    """The register and tax numbers with their names, for the footer's last row."""
    return [(_pick(_words(k), lang), details[k]) for k in ("register", "tax_number") if details.get(k)]


# ---- Pages from before sections --------------------------------------------------------------

def with_brand(theme: Mapping, details: Mapping) -> dict:
    """The site's chrome settings with the details beside them, and the shop's name and logo in a header
    that has neither."""
    out = {**theme, "shop_details": dict(details)}
    header = theme.get("header")
    if isinstance(header, Mapping):
        header = dict(header)
        if details.get("name") and not (header.get("brand") or header.get("brand_labels")):
            header.update(brand=_pick(details["name"], "ar"), brand_labels=dict(details["name"]))
        if details.get("logo") and not header.get("logo"):
            header["logo"] = details["logo"]
        out["header"] = header
    return out


def of_theme(theme) -> Mapping:
    details = theme.get("shop_details") if isinstance(theme, Mapping) else None
    return details if isinstance(details, Mapping) else {}


def chrome_links(theme: Mapping, lang: str, own_text: str, own_links: list[str], own_whatsapp: bool) -> list[tuple[str | None, str]]:
    """(address or None, words) for each detail the site's footer and header don't already give: a number
    or an address written in them, or a link to the same network, is the owner's and isn't repeated."""
    d = of_theme(theme)
    if not d:
        return []
    digits = re.sub(r"\D", "", own_text + " ".join(own_links))
    out: list[tuple[str | None, str]] = []
    for number in d.get("phones") or []:
        tel = _tel(number)
        if tel.lstrip("+")[-9:] not in digits:
            out.append((f"tel:{tel}", number))
    if d.get("whatsapp") and not own_whatsapp:
        out.append((whatsapp_link(d, lang), _pick(_words("whatsapp"), lang)))
    if d.get("email") and d["email"] not in (own_text + " ".join(own_links)).lower():
        out.append((f"mailto:{d['email']}", d["email"]))
    address = _pick(d.get("address") or {}, lang)
    if address and address not in own_text:
        out.append((None, address))
    if d.get("map") and not any("/maps" in h or "maps." in h for h in own_links):
        out.append((d["map"], _pick(_words("map"), lang)))
    for network in ("facebook", "instagram"):
        if d.get(network) and not any(f"{network}.com" in h for h in own_links):
            out.append((d[network], _pick(_words(network), lang)))
    if d.get("review"):
        out.append((d["review"], _pick(_words("review"), lang)))
    out += [(None, f"{name}: {_number(value)}") for name, value in legal_lines(d, lang)]
    return out
