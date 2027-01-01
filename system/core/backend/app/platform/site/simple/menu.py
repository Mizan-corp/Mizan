"""The Simple Studio's menu and page bottom (ADR-017 D5, Phase 3).

The header and footer are site settings, and site settings are live: every save reaches visitors
at once. So on a live site the Simple Studio keeps its edits as a **draft** in its own record
(`chrome_draft`, the whole settings value it will publish, and `chrome_base_token`, the live
settings token the draft started from). «انشر» applies the draft with the pages and refuses if the
live settings changed under it (an edit in the advanced Studio). On a site that is not live yet
nothing is public, so the screen writes the site settings directly, as the ADR says.

Rows the owner unticks are kept in the record too (`menu_parked`) so a link taken out of the menu
can be ticked back later. Pages need no parking: a page that is not in a list shows as an unticked
row of that list.

The kit uses `join_pages` so the pages it makes for visitors to reach (services, repair tracking,
the account, policies) are linked somewhere: added at the end of the menu, never moving or removing
what the owner has, and offered once per role (`menu_offered`), so a page the owner takes out of
the menu stays out.

The page bottom can follow the menu (`footer_follows`, the «زي القائمة» switch): its links are
then the menu's links, in the menu's order, followed by the page bottom's own links (policies,
WhatsApp, …). A page that joins the menu joins the page bottom with it. The kit turns it on for
the header and footer it writes; an owner's own footer is offered the switch, never switched.

The shop's name and logo («المحل», `put_shop`) are part of the header, so they wait in the same
draft and go out with the same «انشر».
"""
from __future__ import annotations

import copy
import hashlib
import json
import re

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.platform.site import service as site_service
from app.platform.site.spoken import spoken

DRAFT = "chrome_draft"
BASE = "chrome_base_token"
PARKED = "menu_parked"
OFFERED = "menu_offered"
FOLLOWS = "footer_follows"
TAKEN = "menu_services"  # where the links to the services page stood (service.services_in_menu)
KEEP_KEYS = (DRAFT, BASE, PARKED, OFFERED, FOLLOWS, TAKEN)

JOIN_ROLES = ("services", "track", "account", "policies")
HEADER_LIMIT, BAR_LIMIT, FOOTER_LIMIT, GROUP_LIMIT, GROUP_LINKS, LINES = 8, 12, 8, 4, 6, 4
LABEL_MAX, LINE_MAX = 40, 120

MSG_STALE = "القائمة اتغيّرت من مكان تاني. افتحها تاني."
MSG_NOT_BUILT = "اعمل الموقع الأول، وبعدين رتّب القائمة."
MSG_CONFLICT = ("القائمة اتعدّلت من الوضع المتقدّم بعد ما بدأت تعديلاتك هنا. افتح «القائمة وآخر الصفحة» "
                "واختار: تكمّل بتعديلاتك، ولا ترجع للي منشور.")
MSG_FOOTER_FULL = "آخر الصفحة كده فيه أكتر من {n} روابط. شيل رابط من القائمة أو من آخر الصفحة."
MSG_NO_NAME = "اكتب اسم المحل بالعربي أو بالإنجليزي."
ARABIC = re.compile(r"[\u0600-\u06FF]")


# --- The record ------------------------------------------------------------------------

def draft_of(record: dict | None) -> dict | None:
    value = (record or {}).get(DRAFT)
    return value if isinstance(value, dict) else None


def effective(snap) -> dict:
    """The header and footer the Simple Studio shows and «انشر» publishes."""
    return draft_of(snap.record) or snap.settings_value


def pending(snap) -> bool:
    draft = draft_of(snap.record)
    return draft is not None and draft != snap.settings_value


def conflict(snap) -> bool:
    """The live settings moved since the draft started: publishing it would undo that edit."""
    return pending(snap) and (snap.record or {}).get(BASE) != site_service.settings_token(snap.settings_value)


def token(snap) -> str:
    record = snap.record or {}
    value = {"draft": record.get(DRAFT), "parked": record.get(PARKED), "follows": record.get(FOLLOWS),
             "settings": site_service.settings_token(snap.settings_value)}
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def with_draft(record: dict, value: dict | None, live_settings: dict) -> dict:
    """The record carrying `value` as the draft (or none when it equals what is live)."""
    out = dict(record)
    if value is None or value == live_settings:
        out.pop(DRAFT, None)
        out.pop(BASE, None)
        return out
    if draft_of(record) is None or BASE not in record:
        out[BASE] = site_service.settings_token(live_settings)
    out[DRAFT] = value
    return out


def _canon_labels(labels, plain) -> dict:
    labels = labels if isinstance(labels, dict) else {}
    plain = plain if isinstance(plain, str) else ""
    return {lang: spoken(labels.get(lang) or plain) for lang in ("ar", "en") if (labels.get(lang) or plain)}


def _canon_link(item):
    if not isinstance(item, dict):
        return item
    out = {k: v for k, v in item.items() if k not in ("label", "labels")}
    out["labels"] = _canon_labels(item.get("labels"), item.get("label"))
    return out


def visible(value) -> str:
    """What visitors read from a settings value, written one way: a link's plain label and its
    per-language labels, a name and its per-language names, an empty list and a missing one all
    read the same. Two values with the same `visible` look the same on the site, so saving one
    over the other changes nothing (round 6: «احفظ» with no change made a pending draft)."""
    v = copy.deepcopy(value) if isinstance(value, dict) else {}
    header = v.get("header") if isinstance(v.get("header"), dict) else {}
    shop = shop_view(header)
    for key in ("brand", "brand_labels", "logo", "logo_alt", "show_brand_with_logo"):
        header.pop(key, None)
    for key in ("links", "bar_links", "icons", "actions"):
        header[key] = [_canon_link(x) for x in (header.get(key) or [])]
    header["shop"] = shop
    footer = v.get("footer") if isinstance(v.get("footer"), dict) else {}
    for key in ("links", "socials"):
        footer[key] = [_canon_link(x) for x in (footer.get(key) or [])]
    footer["lines"] = [_canon_labels(x, x) if isinstance(x, str) else _canon_labels(x, "") for x in (footer.get("lines") or [])]
    footer["groups"] = [{"title": _canon_labels(g.get("title_labels"), g.get("title")),
                         "links": [_canon_link(x) for x in (g.get("links") or [])]}
                        for g in (footer.get("groups") or []) if isinstance(g, dict)]
    v["header"], v["footer"] = header, footer
    return json.dumps(v, sort_keys=True, ensure_ascii=False)


def unless_same(value: dict, current: dict) -> dict:
    """`current` itself when `value` reads the same to visitors: a save with no change writes
    no draft and leaves no pending change."""
    return current if visible(value) == visible(current) else value


def without_draft(record: dict) -> dict:
    out = dict(record)
    out.pop(DRAFT, None)
    out.pop(BASE, None)
    return out


# --- Links ------------------------------------------------------------------------------

def _path(href: str) -> str:
    cut = href.split("#")[0].split("?")[0]
    return (cut.rstrip("/") or "/") if cut.startswith("/") else cut


def linked_paths(value: dict) -> set[str]:
    """Every site address the header and footer link to, menus, icons and columns alike."""
    out: set[str] = set()
    header, footer = value.get("header") or {}, value.get("footer") or {}

    def add(items):
        for item in items if isinstance(items, list) else []:
            if isinstance(item, dict) and isinstance(item.get("href"), str):
                out.add(_path(item["href"]))
    if isinstance(header, dict):
        for key in ("links", "actions", "icons", "bar_links"):
            add(header.get(key))
        if isinstance(header.get("bar_cta_href"), str):
            out.add(_path(header["bar_cta_href"]))
    if isinstance(footer, dict):
        add(footer.get("links"))
        add(footer.get("socials"))
        for group in footer.get("groups") or []:
            if isinstance(group, dict):
                add(group.get("links"))
    return out


def _links(holder, key) -> list:
    items = holder.get(key) if isinstance(holder, dict) else None
    return [x for x in items if isinstance(x, dict) and isinstance(x.get("href"), str)] if isinstance(items, list) else []


def _lists(value: dict) -> list[tuple[list, list, int]]:
    """Every list of links the menu screen writes, as (its address in `value`, the list, the most it takes)."""
    footer = value.get("footer") if isinstance(value.get("footer"), dict) else {}
    out = [([part, key], (value.get(part) or {}).get(key), limit) for part, key, limit in (
        ("header", "links", HEADER_LIMIT), ("header", "bar_links", BAR_LIMIT), ("footer", "links", FOOTER_LIMIT))]
    for n, group in enumerate(footer.get("groups") or []):
        out.append((["footer", "groups", n], group.get("links") if isinstance(group, dict) else None, GROUP_LINKS))
    return [(at, items, limit) for at, items, limit in out if isinstance(items, list)]


def _leads_to(item, path: str) -> bool:
    return isinstance(item, dict) and isinstance(item.get("href"), str) and _path(item["href"]) == path


def in_menu(value: dict, path: str) -> bool:
    return any(_leads_to(item, path) for _, items, _ in _lists(value) for item in items)


def take_out(value: dict, path: str) -> tuple[dict, list]:
    """`value` with no link to `path` in the menu or the page bottom, and where each one stood."""
    value, places = copy.deepcopy(value), []
    for at, items, _ in _lists(value):
        for n in reversed(range(len(items))):
            if _leads_to(items[n], path):
                places.append({"at": at, "index": n, "link": items.pop(n)})
    return value, places


def put_back(value: dict, places) -> dict:
    """The links `take_out` took, where they stood. A list that is full by now, or gone, stays as it is."""
    value = copy.deepcopy(value)
    for place in reversed(places if isinstance(places, list) else []):
        for at, items, limit in _lists(value):
            if at == place["at"] and len(items) < limit:
                items.insert(min(place["index"], len(items)), copy.deepcopy(place["link"]))
    return value


def footer_own(value: dict) -> list:
    """The page bottom's own links: the ones the menu does not have."""
    menu_paths = {_path(x["href"]) for x in _links(value.get("header"), "links")}
    return [x for x in _links(value.get("footer"), "links") if _path(x["href"]) not in menu_paths]


def follow(value: dict, own: list | None = None) -> dict | None:
    """`value` with the page bottom's links = the menu's links then `own` (default: the page
    bottom's own links now). None when that is more links than the page bottom takes."""
    out = copy.deepcopy(value)
    own = footer_own(out) if own is None else own
    menu_links = _links(out.get("header"), "links")
    seen = {_path(x["href"]) for x in menu_links}
    links = [copy.deepcopy(x) for x in menu_links]
    for item in own:
        if _path(item["href"]) not in seen:
            seen.add(_path(item["href"]))
            links.append(copy.deepcopy(item))
    if len(links) > FOOTER_LIMIT:
        return None
    footer = out.get("footer") if isinstance(out.get("footer"), dict) else {"lines": []}
    footer["links"] = links
    out["footer"] = footer
    return out


def following(value: dict, flag) -> bool:
    """The switch is on and the page bottom still starts with the menu, in its order (an edit in
    the advanced Studio can break that; the screen then shows the switch off)."""
    if flag is not True:
        return False
    menu_paths = [_path(x["href"]) for x in _links(value.get("header"), "links")]
    footer_paths = [_path(x["href"]) for x in _links(value.get("footer"), "links")]
    return footer_paths[:len(menu_paths)] == menu_paths


def _labels_for(page, languages) -> dict:
    titles = page.titles if isinstance(page.titles, dict) else {}
    out = {}
    for lang in languages:
        text = titles.get(lang)
        if isinstance(text, str) and text.strip():
            out[lang] = spoken(text.strip())[:LABEL_MAX]
    return out


def join_pages(value: dict, candidates, languages, offered, follows: bool = False) -> tuple[dict, list, list, list]:
    """Link each candidate page nobody links to yet: at the end of the menu, or of the footer
    when the menu is full. With `follows`, the page bottom follows the menu afterwards, so a page
    that joined the menu is in the page bottom too. Returns (value, added, full, offered roles now)."""
    value = copy.deepcopy(value)
    own = footer_own(value) if follows else None
    linked = linked_paths(value)
    added, full, now = [], [], list(offered)
    for role, page in candidates:
        if role in offered:
            continue
        now.append(role)
        href = "/" + page.slug
        if href in linked:
            continue
        labels = _labels_for(page, languages)
        if not labels:
            continue
        default = "ar" if "ar" in labels else next(iter(labels))
        item = {"label": labels[default], "labels": labels, "href": href}
        header = value.setdefault("header", {})
        if not isinstance(header, dict):
            continue
        links = header.setdefault("links", [])
        if len(links) < HEADER_LIMIT:
            links.append(item)
            added.append({"role": role, "slug": page.slug, "where": "header"})
        else:
            footer = value.setdefault("footer", {"lines": [], "links": []})
            footer_links = footer.setdefault("links", [])
            if len(footer_links) < FOOTER_LIMIT:
                footer_links.append(item)
                if own is not None:
                    own.append(item)
                added.append({"role": role, "slug": page.slug, "where": "footer"})
            else:
                full.append(role)
                now.remove(role)
        linked.add(href)
    if own is not None and added:
        # Past the page bottom's limit it keeps the links it had (the screen then shows the
        # switch off and the owner chooses).
        value = follow(value, own) or value
    return value, added, full, now


# --- The screen --------------------------------------------------------------------------

class LabelsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ar: str | None = Field(default=None, max_length=LINE_MAX)
    en: str | None = Field(default=None, max_length=LINE_MAX)


class LinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    href: str = Field(min_length=1, max_length=200)
    labels: LabelsIn


class GroupIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: LabelsIn
    links: list[LinkIn] = Field(default_factory=list, max_length=GROUP_LINKS)


class HeaderIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    links: list[LinkIn] = Field(default_factory=list, max_length=HEADER_LIMIT)
    bar_links: list[LinkIn] = Field(default_factory=list, max_length=BAR_LIMIT)


class FooterIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lines: list[LabelsIn] = Field(default_factory=list, max_length=LINES)
    # With `follows` on, `links` are only the page bottom's own links; the menu's come first.
    # Left out, the switch stays as it is and `links` are the whole list.
    links: list[LinkIn] = Field(default_factory=list, max_length=FOOTER_LIMIT)
    groups: list[GroupIn] = Field(default_factory=list, max_length=GROUP_LIMIT)
    follows: bool | None = None


class ParkedIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    header: list[LinkIn] = Field(default_factory=list, max_length=20)
    bar: list[LinkIn] = Field(default_factory=list, max_length=40)
    footer: list[LinkIn] = Field(default_factory=list, max_length=20)


class MenuIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(pattern=r"^[0-9a-f]{64}$")
    header: HeaderIn
    footer: FooterIn
    parked: ParkedIn = Field(default_factory=ParkedIn)


def _clean_labels(labels: LabelsIn, limit: int) -> dict:
    out = {}
    for lang in ("ar", "en"):
        text = getattr(labels, lang)
        if isinstance(text, str) and text.strip():
            if len(text.strip()) > limit:
                raise HTTPException(422, "الاسم أطول من المسموح.")
            out[lang] = text.strip()
    return out


def _link(link: LinkIn) -> dict:
    labels = _clean_labels(link.labels, LABEL_MAX)
    if not labels:
        raise HTTPException(422, "كل رابط محتاج اسم بالعربي أو بالإنجليزي.")
    href = link.href.strip()
    if not href.startswith(("/", "https://", "#")):
        raise HTTPException(422, "الرابط لازم يكون صفحة من موقعك أو عنوان يبدأ بـ https://")
    default = "ar" if "ar" in labels else "en"
    return {"label": labels[default], "labels": labels, "href": href}


def apply(base: dict, body: MenuIn) -> dict:
    """`base` with the menu, the category bar and the footer the screen sent, validated by the
    same check_settings every settings save goes through. Everything else stays as it is."""
    value = copy.deepcopy(base) if isinstance(base, dict) else {}
    header = value.get("header") if isinstance(value.get("header"), dict) else {"brand": "", "actions": []}
    header["links"] = [_link(x) for x in body.header.links]
    if body.header.bar_links or "bar_links" in header:
        header["bar_links"] = [_link(x) for x in body.header.bar_links]
    value["header"] = header
    footer = value.get("footer") if isinstance(value.get("footer"), dict) else {}
    lines = []
    for line in body.footer.lines:
        pair = _clean_labels(line, LINE_MAX)
        if pair:
            lines.append(pair)
    footer["lines"] = lines
    footer["links"] = [_link(x) for x in body.footer.links]
    groups = []
    for group in body.footer.groups:
        title = _clean_labels(group.title, LABEL_MAX)
        if not title:
            raise HTTPException(422, "كل عمود محتاج عنوان بالعربي أو بالإنجليزي.")
        groups.append({"title": "", "title_labels": title, "links": [_link(x) for x in group.links]})
    if groups:
        footer["groups"] = groups
    else:
        footer.pop("groups", None)
    value["footer"] = footer
    if body.footer.follows:
        followed = follow(value, footer["links"])
        if followed is None:
            raise HTTPException(422, MSG_FOOTER_FULL.format(n=FOOTER_LIMIT))
        value = followed
    return site_service.check_settings(value)


def _labels_view(raw, plain) -> dict:
    """{ar, en} for the screen. A plain label with no per-language labels is what visitors read
    in every language, so it fills both boxes (saving it changes nothing a visitor sees); next
    to per-language labels it fills the language it is written in, if that one is empty."""
    out = {k: spoken(v) for k, v in (raw or {}).items() if k in ("ar", "en") and isinstance(v, str) and v} if isinstance(raw, dict) else {}
    if isinstance(plain, str) and plain.strip():
        plain = spoken(plain.strip())
        if not out:
            return {"ar": plain.strip(), "en": plain.strip()}
        lang = "ar" if ARABIC.search(plain) else "en"
        out.setdefault(lang, plain.strip())
    return out


def _links_view(items) -> list:
    return [{"href": x["href"], "labels": _labels_view(x.get("labels"), x.get("label"))}
            for x in items if isinstance(x, dict) and isinstance(x.get("href"), str)] if isinstance(items, list) else []


def view(snap, languages: list[str]) -> dict:
    from app.platform.site.simple import kit
    value = effective(snap)
    header = value.get("header") if isinstance(value.get("header"), dict) else {}
    footer = value.get("footer") if isinstance(value.get("footer"), dict) else {}
    parked = (snap.record or {}).get(PARKED) or {}
    lines = []
    for line in footer.get("lines") or []:
        lines.append(_labels_view(line, None) if isinstance(line, dict) else _labels_view(None, line))
    groups = [{"title": _labels_view(g.get("title_labels"), g.get("title")), "links": _links_view(g.get("links"))}
              for g in footer.get("groups") or [] if isinstance(g, dict)]
    answers = (snap.record or {}).get("answers") or {}
    follows = following(value, (snap.record or {}).get(FOLLOWS))
    footer_links = footer_own(value) if follows else footer.get("links")
    return {
        "live": snap.live,
        "built": snap.record is not None,
        "draft": pending(snap),
        "conflict": conflict(snap),
        "token": token(snap),
        "languages": languages,
        "shop": {**shop_view(header), "storefront": isinstance(value.get("storefront"), dict),
                 "google": site_service.search_indexable(value)},
        "header": {"links": _links_view(header.get("links")), "bar_links": _links_view(header.get("bar_links"))},
        # `follows`: the page bottom shows the menu's links first, and `links` are its own after them.
        "footer": {"lines": lines, "links": _links_view(footer_links), "groups": groups, "follows": follows},
        "parked": {k: _links_view(parked.get(k)) for k in ("header", "bar", "footer")},
        "pages": [{"id": str(p.id), "slug": p.slug, "titles": {k: spoken(v) for k, v in (p.titles or {}).items()}, "status": p.status,
                   "is_home": bool(p.is_home)} for p in snap.pages if p.status != "archived"]
        # What a module brings can be linked like a page of the shop's own, which wins its address.
        + [{"id": address, "slug": address, "titles": {"ar": ar, "en": en}, "status": "published", "is_home": False}
           for address, (ar, en) in snap.module_pages if address not in {p.slug for p in snap.pages if p.status != "archived"}],
        "categories": [{"id": str(cid), "name": name} for cid, name in snap.categories],
        "whatsapp": kit.whatsapp_digits(answers.get("whatsapp") if isinstance(answers, dict) else None)
        or kit.whatsapp_digits(snap.store_phone),
        "limits": {"header": HEADER_LIMIT, "bar": BAR_LIMIT, "footer": FOOTER_LIMIT, "groups": GROUP_LIMIT,
                   "group_links": GROUP_LINKS, "lines": LINES},
    }


# --- The shop: name and logo ------------------------------------------------------------

NAME_MAX = 80


class ShopNameIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ar: str | None = Field(default=None, max_length=NAME_MAX)
    en: str | None = Field(default=None, max_length=NAME_MAX)


class ShopIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(pattern=r"^[0-9a-f]{64}$")
    name: ShopNameIn
    # A site address (/…) or https://; empty or left out: no logo, the name shows in its place.
    logo: str | None = Field(default=None, max_length=300)
    show_name: bool = False
    # «شكل المتجر الجديد» (ADR-020 D9): true turns the storefront chrome on, false off, left out
    # leaves it as it is.
    storefront: bool | None = None
    # «يظهر في جوجل» (search.py): the same three ways.
    google: bool | None = None


def storefront_for_site(value: dict, slugs: set[str], languages) -> dict:
    """`value` with the storefront chrome on: the opt-in with the promises this site keeps (cash
    on delivery when it has a checkout, its WhatsApp number, repair tracking), and the header
    search on the shop when the site has one and the header has no search yet. Everything else in
    the owner's header and footer stays as the owner left it."""
    from app.platform.site.simple import kit
    out = copy.deepcopy(value)
    header = out.get("header") if isinstance(out.get("header"), dict) else None
    langs = [lang for lang in languages if lang in ("ar", "en")] or ["ar"]
    if header is not None and "shop" in slugs and header.get("search_enabled") is not True:
        labels = {lang: kit._pick(kit.COPY["search_placeholder"], lang) for lang in langs}
        header.update({"search_enabled": True, "search_target": "/shop",
                       "search_placeholder": labels[kit.default_language(langs)], "search_placeholder_labels": labels})
    whatsapp = None
    for icon in (header or {}).get("icons") or []:
        if isinstance(icon, dict) and icon.get("icon") == "whatsapp" and isinstance(icon.get("href"), str):
            digits = "".join(ch for ch in icon["href"].split("?")[0] if ch.isdigit())
            whatsapp = ("0" + digits[2:]) if digits.startswith("20") and len(digits) == 12 else (digits or None)
    roles = [r for r in ("checkout", "track") if r in slugs]
    out["storefront"] = kit.storefront_settings({"languages": langs, "whatsapp": whatsapp}, roles)
    return out


def shop_view(header: dict) -> dict:
    """The name each language's visitors read in the header, the logo, and whether the name
    shows next to it: the same rule render.py's header follows (`_site_chrome`)."""
    plain = header.get("brand") if isinstance(header.get("brand"), str) else ""
    labels = header.get("brand_labels") if isinstance(header.get("brand_labels"), dict) else {}
    name = {}
    for lang in ("ar", "en"):
        text = labels.get(lang) if isinstance(labels.get(lang), str) and labels.get(lang) else plain
        if text and text.strip():
            name[lang] = text.strip()
    logo = header.get("logo") if isinstance(header.get("logo"), str) and header.get("logo") else None
    return {"name": name, "logo": logo, "show_name": logo is not None and header.get("show_brand_with_logo") is True}


def apply_shop(base: dict, body: ShopIn, languages) -> dict:
    """`base` with the header's name per language, logo and «show the name next to the logo»,
    through check_settings. The plain name is the default language's; a language whose name
    differs gets its own (`brand_labels`)."""
    from . import kit
    names = {}
    for lang in ("ar", "en"):
        text = getattr(body.name, lang)
        if isinstance(text, str) and text.strip():
            names[lang] = text.strip()
    if not names:
        raise HTTPException(422, MSG_NO_NAME)
    langs = [lang for lang in languages if lang in ("ar", "en")] or ["ar"]
    default = kit.default_language(langs)
    plain = names.get(default) or names.get("ar") or names.get("en")
    value = copy.deepcopy(base) if isinstance(base, dict) else {}
    header = value.get("header") if isinstance(value.get("header"), dict) else {"links": [], "actions": []}
    old_names = {header.get("brand")} | set((header.get("brand_labels") or {}).values())
    header["brand"] = plain
    labels = {lang: text for lang, text in names.items() if text != plain}
    if labels:
        header["brand_labels"] = labels
    else:
        header.pop("brand_labels", None)
    logo = (body.logo or "").strip()
    # The logo's alt text is the name in the page's language when none is set (render.py), so an
    # alt that is only one of the names is dropped; one the owner wrote in the advanced Studio stays.
    if header.get("logo_alt") in old_names | set(names.values()):
        header.pop("logo_alt", None)
    if logo:
        header["logo"] = logo
        if body.show_name:
            header["show_brand_with_logo"] = True
        else:
            header.pop("show_brand_with_logo", None)
    else:
        for key in ("logo", "logo_alt", "show_brand_with_logo"):
            header.pop(key, None)
    value["header"] = header
    return site_service.check_settings(value)


def _answers_with_shop(answers, header: dict) -> dict | None:
    """The wizard's answers with the name and logo the card saved, so «غيّر إجاباتك» starts from them."""
    if not isinstance(answers, dict):
        return None
    out = copy.deepcopy(answers)
    labels = header.get("brand_labels") or {}
    languages = out.get("languages") or ["ar"]
    name = {lang: text for lang, text in shop_view(header)["name"].items()
            if lang in languages or lang in labels}
    if name:
        out["name"] = name
    logo = header.get("logo")
    if logo:
        out["logo"] = {"kind": "upload", "url": logo}
    elif isinstance(out.get("logo"), dict) and out["logo"].get("kind") == "upload":
        out["logo"] = {"kind": "none"}
    return out


async def put_shop(db, body: ShopIn, user) -> dict:
    """«المحل»: the name per language and the logo. A draft on a live site, like the menu."""
    from app.platform.audit import service as audit
    from .publish import site_languages
    from .service import load_snapshot
    snap = await load_snapshot(db, lock=True)
    if snap.record is None:
        await db.rollback()
        raise HTTPException(409, MSG_NOT_BUILT)
    if body.token != token(snap):
        await db.rollback()
        raise HTTPException(409, MSG_STALE)
    languages = site_languages(snap, [p for p in snap.pages if p.status != "archived"])
    try:
        shaped = apply_shop(effective(snap), body, languages)
        if body.storefront is True and not isinstance(shaped.get("storefront"), dict):
            slugs = {p.slug for p in snap.pages if p.status != "archived"}
            shaped = site_service.check_settings(storefront_for_site(shaped, slugs, languages))
        elif body.storefront is False:
            shaped.pop("storefront", None)
        if body.google is not None:
            from .search import with_google
            shaped = with_google(shaped, body.google)
        value = unless_same(shaped, effective(snap))
    except HTTPException:
        await db.rollback()
        raise
    record = dict(snap.record)
    answers = _answers_with_shop(record.get("answers"), value["header"])
    if answers is not None:
        record["answers"] = answers
    outcome = await write_chrome(db, snap, record, value)
    await audit.log(db, "site_simple_shop", outcome, user.id, getattr(user, "full_name", None), changes={
        "names": sorted(shop_view(value["header"])["name"]), "logo": bool(value["header"].get("logo")),
        "show_name": value["header"].get("show_brand_with_logo") is True, "live": snap.live,
        "storefront": isinstance(value.get("storefront"), dict),
        "google": site_service.search_indexable(value)})
    await db.commit()
    fresh = await load_snapshot(db)
    out = view(fresh, site_languages(fresh, [p for p in fresh.pages if p.status != "archived"]))
    out["outcome"] = outcome
    return out


async def get_menu(db) -> dict:
    from .publish import site_languages
    from .service import load_snapshot
    snap = await load_snapshot(db)
    if snap.record is None:
        raise HTTPException(409, MSG_NOT_BUILT)
    return view(snap, site_languages(snap, [p for p in snap.pages if p.status != "archived"]))


async def write_chrome(db, snap, record: dict, value: dict | None) -> str:
    """Store `value` the way the site's state asks: a draft on a live site, the settings
    themselves on a site nobody sees yet. Returns "draft", "saved" or "unchanged"."""
    from app.platform.settings.models import StoreSetting
    from app.platform.site.models import SiteSettings
    from app.platform.tenancy.context import current_tenant_id
    from .service import RECORD_KEY
    if value is not None and not snap.live and value != snap.settings_value:
        if snap.settings_row is None:
            db.add(SiteSettings(value=value))
        else:
            snap.settings_row.value = value
        record = without_draft(record)
        outcome = "saved"
    elif snap.live:
        record = with_draft(record, value, snap.settings_value)
        outcome = "draft" if DRAFT in record else "unchanged"
    else:
        outcome = "unchanged"
    encoded = json.dumps(record, sort_keys=True)
    if snap.record_row is None:
        db.add(StoreSetting(tenant_id=current_tenant_id.get(), key=RECORD_KEY, value=encoded))
    elif snap.record_row.value != encoded:
        snap.record_row.value = encoded
    return outcome


async def put_menu(db, body: MenuIn, user) -> dict:
    from app.platform.audit import service as audit
    from .publish import site_languages
    from .service import load_snapshot
    snap = await load_snapshot(db, lock=True)
    if snap.record is None:
        await db.rollback()
        raise HTTPException(409, MSG_NOT_BUILT)
    if body.token != token(snap):
        await db.rollback()
        raise HTTPException(409, MSG_STALE)
    try:
        value = unless_same(apply(effective(snap), body), effective(snap))
        parked = {"header": [_link(x) for x in body.parked.header], "bar": [_link(x) for x in body.parked.bar],
                  "footer": [_link(x) for x in body.parked.footer]}
    except HTTPException:
        await db.rollback()
        raise
    record = dict(snap.record)
    record[PARKED] = parked
    if body.footer.follows is not None:
        record[FOLLOWS] = body.footer.follows
    outcome = await write_chrome(db, snap, record, value)
    await audit.log(db, "site_simple_menu", outcome, user.id, getattr(user, "full_name", None), changes={
        "header_links": len(value["header"]["links"]), "bar_links": len(value["header"].get("bar_links", [])),
        "footer_links": len(value["footer"]["links"]), "footer_groups": len(value["footer"].get("groups", [])),
        "footer_follows": record.get(FOLLOWS), "live": snap.live})
    await db.commit()
    fresh = await load_snapshot(db)
    out = view(fresh, site_languages(fresh, [p for p in fresh.pages if p.status != "archived"]))
    out["outcome"] = outcome
    return out


async def discard(db, user) -> dict:
    """Throw the draft away: the screen shows the live menu again."""
    from app.platform.audit import service as audit
    from .publish import site_languages
    from .service import load_snapshot
    snap = await load_snapshot(db, lock=True)
    if snap.record is None:
        await db.rollback()
        raise HTTPException(409, MSG_NOT_BUILT)
    record = without_draft(dict(snap.record))
    await write_chrome(db, snap, record, None)
    await audit.log(db, "site_simple_menu", "discard", user.id, getattr(user, "full_name", None), changes={})
    await db.commit()
    fresh = await load_snapshot(db)
    return view(fresh, site_languages(fresh, [p for p in fresh.pages if p.status != "archived"]))


async def preview_settings(db) -> dict:
    """The settings the Simple Studio's preview draws with: the menu draft when there is one,
    resolved the way a visitor's would be."""
    from sqlalchemy import select
    from app.platform.settings.models import StoreSetting
    from app.platform.tenancy.context import current_tenant_id
    from .service import RECORD_KEY
    row = (await db.execute(select(StoreSetting).where(StoreSetting.tenant_id == current_tenant_id.get(),
                                                       StoreSetting.key == RECORD_KEY))).scalars().first()
    try:
        record = json.loads(row.value) if row is not None else None
    except (TypeError, ValueError):
        record = None
    draft = draft_of(record if isinstance(record, dict) else None)
    if draft is None:
        return await site_service.resolved_settings(db)
    if draft.get("follow_workspace") is not True:
        return draft
    return site_service._merge_site_settings(await site_service.workspace_theme_base(db), draft)
