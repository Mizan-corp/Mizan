"""«جرّب الشكل الجديد»: a shop's own site built from sections (ADR-021), for its owner alone to open.

The ERP hands out a link to the shop's own address that works for ten minutes; it leaves a cookie there, and whoever
holds it is served the site this module makes. Nothing is saved: the site, its header, footer and pages are made from the
published ones on every view (older_pages.py), so visitors go on seeing today's site and there is nothing to undo.

A page the new kind can't show whole stays as it is today, and the bar over every page says which those are and what of
the home page is not shown. An order or a message sent from a try-out is a real one."""
from __future__ import annotations

import hashlib
import hmac
import re
import time
import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from html import escape

from . import older_pages
from .documents import new_document
from .older_pages import Shop, Words, link_to

THEME = "tech"
LINK_SECONDS = 10 * 60
COOKIE = "mizan_tryout"
COOKIE_SECONDS = 12 * 60 * 60


# ---- Who may see it --------------------------------------------------------------------------

def _signature(purpose: str, tenant_id: str, until: str) -> str:
    from app.core.config import settings

    said = f"site-tryout|{purpose}|{tenant_id}|{until}".encode()
    return hmac.new(settings.SECRET_KEY.encode(), said, hashlib.sha256).hexdigest()


def pass_for(tenant_id: uuid.UUID, purpose: str, seconds: int) -> str:
    """`purpose`: "link" for the address the ERP hands out, "cookie" for what it leaves in the browser."""
    who, until = uuid.UUID(str(tenant_id)).hex, str(int(time.time()) + seconds)
    return f"{who}.{until}.{_signature(purpose, who, until)}"


def allows(value: str | None, tenant_id: uuid.UUID, purpose: str) -> bool:
    match = re.fullmatch(r"([0-9a-f]{32})\.(\d{10})\.([0-9a-f]{64})", value or "")
    if match is None:
        return False
    who, until, signature = match.groups()
    return (hmac.compare_digest(signature, _signature(purpose, who, until))
            and who == uuid.UUID(str(tenant_id)).hex and int(until) > time.time())


# ---- The site it shows -----------------------------------------------------------------------

@dataclass(frozen=True)
class Tried:
    site: dict
    groups: dict[str, dict]
    pages: dict[str, dict]  # a page's address segment → its document
    titles: dict[str, Words]
    missing: tuple[Words, ...]  # what of the home page is not shown
    light_logo: bool = False  # drawn for a light header: here it gets a light plate, or dark letters would vanish

    @property
    def today(self) -> list[str]:
        return [slug for slug in self.titles if slug not in self.pages]


def _both(ar: str, en: str) -> Words:
    return {"ar": ar, "en": en}


def _said(entry: Mapping, plain: str, by_language: str, languages: Iterable[str]) -> Words:
    """Words of today's header and footer: one string, and the same by language."""
    more = entry.get(by_language) if isinstance(entry.get(by_language), dict) else {}
    out = {lang: more.get(lang) or entry.get(plain) for lang in languages}
    return {k: v.strip() for k, v in out.items() if isinstance(v, str) and v.strip()}


def _section(uid: str, kind: str, variant: str, languages, content: dict, types, data: dict | None = None, **settings) -> dict:
    return {"id": f"s_try{uid}", "type": kind, "type_version": types[kind].version, "variant": variant, "variant_phone": None,
            "show_on": ["phone", "computer"], "languages": list(languages), "settings": settings,
            "content": {k: v for k, v in content.items() if v}, **({"data": data} if data else {})}


def _link(to: dict, label: Words, style: str = "link") -> dict:
    return {"to": to, "label": label, "style": style}


def _template(name: str) -> dict:
    return {"kind": "template", "template": name}


def _menu(theme: Mapping, shop: Shop) -> list[dict]:
    out = []
    for n, entry in enumerate((theme.get("header") or {}).get("links") or []):
        to = link_to(entry.get("href"), shop) if isinstance(entry, dict) else None
        label = _said(entry, "label", "labels", shop.languages) if to else {}
        if to and label and all(len(v) <= 40 for v in label.values()):
            out.append({"id": f"i_menu{n:02d}", "link": _link(to, label)})
    return out


def _groups(theme: Mapping, shop: Shop, titles: Mapping[str, Words], menu: list[dict], types) -> dict[str, dict]:
    langs = shop.languages
    header = theme.get("header") if isinstance(theme.get("header"), dict) else {}
    sells = "shop" in shop.pages
    hint = _said(header, "search_placeholder", "search_placeholder_labels", langs)

    def group(name: str, sections: list[dict]) -> dict:
        return {**new_document("group", name), "sections": [s for s in sections if s["type"] in types]}

    # On a computer the header's own row holds the search, so the menu goes on the row of categories below it.
    beside = [i for i in menu if i["link"]["to"] not in (_template("home"), _template("shop"))]
    top = [_section("header", "header", "two-row" if sells else "inline", langs, {
        "nav": "main", "actions": ["language", "account", "cart", "whatsapp"], "search_placeholder": hint}, types, surface="ink", sticky=True)]
    if sells and "category-bar" in types:
        top.append(_section("bar00", "category-bar", "pill-row", langs, {
            "all": _link(_template("shop"), _both("كل المنتجات", "All products")),
            "extra_links": [i for i in beside if all(len(v) <= 30 for v in i["link"]["label"].values())][:4]}, types,
            data={"nav": {"source": "inventory.shop_categories", "mode": "query", "limit": 12}}, surface="ink", show_from="tablet"))

    tabs = [("home", "home", "", _both("الرئيسية", "Home")), ("shop", "grid", "shop", _both("المتجر", "Shop")),
            ("service-list", "wrench", "services", _both("الخدمات", "Services")), ("cart", "cart", "cart", _both("السلة", "Cart")),
            ("account", "user", "account", _both("حسابي", "Account"))]
    shown = [{"id": f"i_tab{n}00", "icon": icon, "link": _link(_template(template), label), **({"badge": "cart"} if template == "cart" else {})}
             for n, (template, icon, slug, label) in enumerate(tabs) if not slug or slug in shop.pages]
    if len(shown) < 5 and "contact" in shop.pages:
        shown.append({"id": "i_tab900", "icon": "phone", "link": _link({"kind": "page", "page": shop.pages["contact"]}, _both("كلمنا", "Contact"))})
    phone = [_section("app00", "phone-app-bar", "home", langs, {"search_placeholder": hint}, types, surface="ink")]
    if len(shown) >= 3:
        phone.append(_section("tabs0", "tab-bar", "five-tabs", langs, {"tabs": shown}, types, surface="paper"))

    overlays = [_section("menu0", "nav-drawer", "full-screen-sheet", langs, {"nav": "main"}, types, surface="ink", show_account=True, show_contact=True)]
    if sells:
        overlays.append(_section("cats0", "nav-drawer", "category-sheet", langs, {
            "all": _link(_template("shop"), _both("كل المنتجات", "All products"), "primary")}, types,
            data={"categories": {"source": "inventory.shop_categories", "mode": "query", "limit": 24}}, surface="default"))
    overlays += [_section("toast", "toasts", "stack", langs, {}, types), _section("up000", "back-to-top", "floating", langs, {}, types)]
    return {"header": group("header", top), "phone": group("phone", phone), "overlays": group("overlays", overlays),
            "footer": group("footer", [_footer(theme, shop, titles, types)])}


def _footer(theme: Mapping, shop: Shop, titles: Mapping[str, Words], types) -> dict:
    langs = shop.languages
    footer = theme.get("footer") if isinstance(theme.get("footer"), dict) else {}
    lines = [{lang: v.strip() for lang, v in (x if isinstance(x, dict) else dict.fromkeys(langs, x)).items() if lang in langs and isinstance(v, str) and v.strip()}
             for x in footer.get("lines") or []]
    # A line that is only a WhatsApp number is the button above it.
    lines = [x for x in lines if x and not older_pages.only_whatsapp(x)]
    about = lines.pop(0) if lines and all(len(v) <= 240 for v in lines[0].values()) else None

    def links(entries, start: str) -> list[dict]:
        out = []
        for n, entry in enumerate(entries or []):
            to = link_to(entry.get("href"), shop) if isinstance(entry, dict) else None
            label = _said(entry, "label", "labels", langs) if to else {}
            if to and to["kind"] != "whatsapp" and label and all(len(v) <= 40 for v in label.values()):
                out.append({"id": f"i_{start}{n:02d}", "link": _link(to, label)})
        return out[:10]

    columns = [{"id": f"i_col{n}0", "title": _said(g, "title", "title_labels", langs), "links": links(g.get("links"), f"col{n}")}
               for n, g in enumerate(footer.get("groups") or []) if isinstance(g, dict)]
    own = links(footer.get("links"), "foot")
    if own:
        columns.append({"id": "i_site00", "title": _both("الموقع", "The site"), "links": own})
    socials = [{"id": f"i_soc{n:02d}", "network": s["icon"], "link": {"to": {"kind": "outside", "url": s["href"]}}}
               for n, s in enumerate(footer.get("socials") or [])
               if isinstance(s, dict) and s.get("icon") in ("facebook", "instagram") and (link_to(s.get("href"), shop) or {}).get("kind") == "outside"]
    ask = {"cta_title": _both("اسألنا على واتساب.", "Ask us on WhatsApp."),
           "cta_actions": [{"id": "i_ctawa0", "icon": "MessageCircle",
                            "link": _link({"kind": "whatsapp"}, _both("كلمنا على واتساب", "Chat on WhatsApp"), "whatsapp")}]} if shop.whatsapp else {}
    return _section("foot0", "footer", "cta-columns" if ask else "stacked", langs, {
        **ask, "about": about, "columns": [c for c in columns if c["links"] and c["title"]][:5], "socials": socials[:3],
        "contact": [{"id": f"i_line{n}0", "text": x} for n, x in enumerate(lines[:6]) if all(len(v) <= 160 for v in x.values())],
        "bottom_text": dict.fromkeys(langs, "© {year} {shop.name}")}, types, surface="ink", show_logo=True, show_language=False)


def _open_with(document: dict, hero: Mapping, shop: Shop, titles: Mapping[str, Words], name: Words) -> None:
    """The home page's opening as allwirya.live's: what the shop does on one card and what it sells on the other."""
    opening = next(s for s in document["sections"] if s["type"] == "hero")
    does = {k: v.strip().removesuffix(".") for k, v in hero["does"].items()}
    # The header says the shop's name already: a title that only repeats it gives its place to what the shop does.
    first = shop.languages[0]
    if does and set(does) == set(hero["title"]) and all(len(v) <= 120 for v in does.values()) and name.get(first) == hero["title"].get(first):
        opening["content"] = {**opening["content"], "title": does, "eyebrow": hero["eyebrow"] or hero["title"]}
        opening["content"].pop("lead", None)
    points = [{"id": p["id"], "text": p["title"]} for p in hero["points"]] if all(
        not p["text"] and all(len(v) <= 60 for v in p["title"].values()) for p in hero["points"]) else []
    cards, data = [], {}
    if "services" in shop.pages:
        cards.append({"id": "i_does00", "tone": "dark", "icon": "Wrench", "title": titles["services"], "points": points,
                      "actions": [{"id": "i_does01", "link": _link(_template("service-list"), _both("شوف الخدمات", "See the services"), "primary")}]})
        data["cards.i_does00.services"] = {"source": "helpdesk.service_prices", "mode": "query", "limit": 3}
    if "shop" in shop.pages:
        cards.append({"id": "i_sells0", "tone": "light" if cards else "dark", "icon": "ShoppingBag", "title": titles["shop"], "points": [] if cards else points,
                      "actions": [{"id": "i_sells1", "link": _link(_template("shop"), _both("تسوّق دلوقتي", "Shop now"), "primary")}]})
        data["cards.i_sells0.products"] = {"source": "inventory.products", "mode": "query", "limit": 3}
    asked = next((a for a in hero["actions"] if a["to"]["kind"] == "whatsapp"), None)
    if cards and asked:
        cards[0]["actions"].append({"id": "i_does02", "icon": "MessageCircle", "link": asked})
    opening["content"]["cards"] = [{k: v for k, v in c.items() if v} for c in cards]
    if data:
        opening["data"] = data


def make(pages: Iterable, theme: Mapping, *, served: set[str], whatsapp: bool, details: Mapping, types: Mapping) -> Tried | None:
    """The site as sections from today's published pages (id, slug, is_home, titles, tree); None when it can't be: no home
    page, or a site that is built from sections already."""
    from .documents import is_schema2

    pages = [p for p in pages if p.slug in served]
    home = next((p for p in pages if p.is_home), None)
    if home is None or is_schema2(home.tree):
        return None
    languages = tuple(k for k in ("ar", "en") if (home.titles or {}).get(k)) or tuple(home.titles or {}) or ("ar",)
    shop = Shop(languages, {p.slug: str(p.id) for p in pages}, whatsapp)
    pages.sort(key=lambda p: not p.is_home)
    titles = {p.slug: {k: v for k, v in (p.titles or {}).items() if k in languages and v} for p in pages}

    header = theme.get("header") if isinstance(theme.get("header"), dict) else {}
    name = _said(header, "brand", "brand_labels", languages) or details.get("name") or {}

    made, missing = {}, []
    for n, page in enumerate(pages):
        found, hero = older_pages.page(page.tree, shop, types, home=page.is_home, prefix=f"try{n:02d}")
        if page.is_home:
            missing = found.missing
            if hero:
                _open_with(found.document, hero, shop, titles, name)
            trust = _trust(theme, shop, types)
            if trust:
                found.document["sections"].append(trust)
        elif found.missing or not found.document["sections"]:
            continue
        made[page.slug] = found.document

    menu = _menu(theme, shop)
    logo = header.get("logo") or details.get("logo")
    identity: dict = {"name": name}
    if isinstance(logo, str) and older_pages.UPLOAD.match(logo):
        identity["logo"] = identity["logo_on_dark"] = {"file": logo, "kind": "image", "alt": identity["name"]}
    site = {"schema": 2, "theme": {"id": THEME, "overrides": {}}, "identity": identity, "menus": {"main": {"items": menu}},
            "shell": {}, "analytics": {}, "languages": {"list": list(languages), "default": languages[0]}, "search_engines": False}
    return Tried(site, _groups(theme, shop, titles, menu, types), made, titles, tuple(missing), light_logo="logo" in identity and header.get("surface") != "dark")


def _trust(theme: Mapping, shop: Shop, types) -> dict | None:
    items = []
    for n, fact in enumerate(((theme.get("storefront") or {}).get("trust") or [])[:6]):
        title = _said(fact, "title", "title_labels", shop.languages)
        if title and all(len(v) <= 60 for v in title.values()):
            items.append({k: v for k, v in {"id": f"i_fact{n}0", "icon": fact.get("icon"), "title": title,
                                            "text": _said(fact, "text", "text_labels", shop.languages)}.items() if v})
    return _section("facts", "trust-strip", "icon-strip", shop.languages, {"items": items}, types, surface="paper") if items else None


async def site_for(db, tenant_id: uuid.UUID, *, served: set[str], theme: Mapping, whatsapp: bool, details: Mapping) -> Tried | None:
    """The workspace is bound."""
    from sqlalchemy import text

    from app.framework.activation import get_active_modules

    from .sections import registry

    rows = (await db.execute(text(
        "SELECT id, slug, is_home, COALESCE(published_titles, titles) AS titles, published_tree AS tree FROM site_pages"
        " WHERE tenant_id = :t AND kind = 'page' AND status = 'published' AND published_tree IS NOT NULL ORDER BY created_at, id"
    ), {"t": tenant_id})).all()
    return make(rows, theme, served=served, whatsapp=whatsapp, details=details, types=registry().available(await get_active_modules(db)))


# ---- The bar over every page ------------------------------------------------------------------

_SAY = {
    "title": ("تجربة الشكل الجديد", "Trying the new look"),
    "new": ("تجربة، إنت بس اللي شايفها", "A try-out only you see"),
    "old": ("الصفحة دي لسه بشكلها الحالي", "Still in today's look"),
    "visitors": ("زوارك شايفين موقعك زي ما هو.", "Your visitors still see your site as it is."),
    "more": ("إيه اللي اتغيّر؟", "What changed?"),
    "made": ("بالشكل الجديد", "In the new look"),
    "around": ("أول الصفحة وآخرها والقايمة", "The top, the bottom and the menu"),
    "today": ("لسه بشكلها الحالي", "Still in today's look"),
    "missing": ("في صفحتك الرئيسية ومش ظاهر هنا", "On your home page and not shown here"),
    "whole": ("كل اللي في صفحتك الرئيسية ظاهر هنا.", "Everything on your home page is shown here."),
    "real": ("أي طلب أو رسالة تبعتها من هنا حقيقية وبتوصل لمحلك.", "An order or a message you send from here is real and reaches your shop."),
    "leave": ("ارجع لموقعك", "Back to your site"),
}
_STYLE = (  # closed, it is two lines with the way back beside them, on a phone too
    ".mz-try{background:#FFD84D;color:#1A1A1A;font:500 15px/22px system-ui,'Segoe UI',Tahoma,sans-serif;padding:6px 0;position:relative;z-index:1}"
    ".mz-try *{box-sizing:border-box}.mz-try>div{max-width:var(--mz-wrap,1200px);margin:auto;padding-inline:var(--mz-gutter,16px);display:grid;grid-template-columns:minmax(0,1fr) auto;gap:0 12px}"
    ".mz-try p,.mz-try dl{margin:0 0 8px}.mz-try .mz-try-say{margin:0;font-weight:700}"
    ".mz-try a{position:relative;z-index:1;grid-column:2;grid-row:1/3;align-self:start;min-height:44px;display:inline-flex;align-items:center;border:2px solid;border-radius:8px;padding:0 12px;color:inherit;font-weight:700;text-decoration:none}"
    ".mz-try details{grid-column:1/-1;grid-row:2}.mz-try summary{position:relative;display:inline-block;font-size:13px;text-decoration:underline;text-underline-offset:4px;cursor:pointer;list-style:none}"
    ".mz-try summary::after{content:'';position:absolute;inset:-14px -12px -8px}.mz-try summary::-webkit-details-marker{display:none}.mz-try :focus-visible{outline:3px solid #1A1A1A;outline-offset:2px}"
    ".mz-try dl{margin-top:12px;display:grid;gap:8px 32px;grid-template-columns:repeat(auto-fit,minmax(min(100%,240px),1fr))}"
    ".mz-try dt{font-weight:700}.mz-try dd{margin:0;overflow-wrap:anywhere}@media print{.mz-try{display:none}}"
)
_LOGO_PLATE = ".mz-brand img{box-sizing:content-box;padding:.25rem .5rem;border-radius:.5rem;background:#fff}"


def _pick(value: Mapping[str, str], lang: str) -> str:
    return value.get(lang) or next(iter(value.values()), "")


def bar(tried: Tried, lang: str, slug: str | None, leave: str) -> str:
    """`lang`: the page's own language. `slug`: the page under the bar."""
    lang = "ar" if lang == "ar" else "en"

    def say(key: str) -> str:
        return escape(_SAY[key][0 if lang == "ar" else 1])

    def names(values: Iterable[Words]) -> str:
        return (("، " if lang == "ar" else ", ").join(f"<bdi>{escape(_pick(v, lang))}</bdi>" for v in values))

    parts = [("made", f"{names(tried.titles[s] for s in tried.titles if s in tried.pages)}{'، ' if lang == 'ar' else ', '}{say('around')}")]
    if tried.today:
        parts.append(("today", names(tried.titles[s] for s in tried.today)))
    if tried.missing:
        parts.append(("missing", names(tried.missing)))
    listed = "".join(f"<div><dt>{say(k)}</dt><dd>{v}</dd></div>" for k, v in parts)
    whole = "" if tried.missing else f"<p>{say('whole')}</p>"
    return (f'<style>{_STYLE}{_LOGO_PLATE if tried.light_logo else ""}</style><aside class="mz-try" dir="{"rtl" if lang == "ar" else "ltr"}" lang="{lang}" aria-label="{say("title")}"><div>'
            f'<p class="mz-try-say">{say("new" if slug in tried.pages else "old")}</p>'
            f'<a href="{escape(leave)}">{say("leave")}</a>'
            f'<details><summary>{say("more")}</summary><dl>{listed}</dl>{whole}<p>{say("visitors")} {say("real")}</p></details></div></aside>')
