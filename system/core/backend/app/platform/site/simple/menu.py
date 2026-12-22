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
"""
from __future__ import annotations

import copy
import hashlib
import json
import re

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.platform.site import service as site_service

DRAFT = "chrome_draft"
BASE = "chrome_base_token"
PARKED = "menu_parked"
OFFERED = "menu_offered"
KEEP_KEYS = (DRAFT, BASE, PARKED, OFFERED)

JOIN_ROLES = ("services", "track", "account", "policies")
HEADER_LIMIT, BAR_LIMIT, FOOTER_LIMIT, GROUP_LIMIT, GROUP_LINKS, LINES = 8, 12, 8, 4, 6, 4
LABEL_MAX, LINE_MAX = 40, 120

MSG_STALE = "القائمة اتغيّرت من مكان تاني. افتحها تاني."
MSG_NOT_BUILT = "اعمل الموقع الأول، وبعدين رتّب القائمة."
MSG_CONFLICT = ("القائمة اتعدّلت من الوضع المتقدّم بعد ما بدأت تعديلاتك هنا. افتح «القائمة وآخر الصفحة» "
                "واختار: تكمّل بتعديلاتك، ولا ترجع للي منشور.")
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
    value = {"draft": record.get(DRAFT), "parked": record.get(PARKED),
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


def _labels_for(page, languages) -> dict:
    titles = page.titles if isinstance(page.titles, dict) else {}
    out = {}
    for lang in languages:
        text = titles.get(lang)
        if isinstance(text, str) and text.strip():
            out[lang] = text.strip()[:LABEL_MAX]
    return out


def join_pages(value: dict, candidates, languages, offered) -> tuple[dict, list, list, list]:
    """Link each candidate page nobody links to yet: at the end of the menu, or of the footer
    when the menu is full. Returns (value, added, full, offered roles now)."""
    value = copy.deepcopy(value)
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
                added.append({"role": role, "slug": page.slug, "where": "footer"})
            else:
                full.append(role)
                now.remove(role)
        linked.add(href)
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
    links: list[LinkIn] = Field(default_factory=list, max_length=FOOTER_LIMIT)
    groups: list[GroupIn] = Field(default_factory=list, max_length=GROUP_LIMIT)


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
    return site_service.check_settings(value)


def _labels_view(raw, plain) -> dict:
    """{ar, en} for the screen. A plain label with no per-language labels is what visitors read
    in every language, so it fills both boxes (saving it changes nothing a visitor sees); next
    to per-language labels it fills the language it is written in, if that one is empty."""
    out = {k: v for k, v in (raw or {}).items() if k in ("ar", "en") and isinstance(v, str) and v} if isinstance(raw, dict) else {}
    if isinstance(plain, str) and plain.strip():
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
    return {
        "live": snap.live,
        "built": snap.record is not None,
        "draft": pending(snap),
        "conflict": conflict(snap),
        "token": token(snap),
        "languages": languages,
        "header": {"links": _links_view(header.get("links")), "bar_links": _links_view(header.get("bar_links"))},
        "footer": {"lines": lines, "links": _links_view(footer.get("links")), "groups": groups},
        "parked": {k: _links_view(parked.get(k)) for k in ("header", "bar", "footer")},
        "pages": [{"id": str(p.id), "slug": p.slug, "titles": p.titles or {}, "status": p.status,
                   "is_home": bool(p.is_home)} for p in snap.pages if p.status != "archived"],
        "categories": [{"id": str(cid), "name": name} for cid, name in snap.categories],
        "whatsapp": kit.whatsapp_digits(answers.get("whatsapp") if isinstance(answers, dict) else None)
        or kit.whatsapp_digits(snap.store_phone),
        "limits": {"header": HEADER_LIMIT, "bar": BAR_LIMIT, "footer": FOOTER_LIMIT, "groups": GROUP_LIMIT,
                   "group_links": GROUP_LINKS, "lines": LINES},
    }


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
        value = apply(effective(snap), body)
        parked = {"header": [_link(x) for x in body.parked.header], "bar": [_link(x) for x in body.parked.bar],
                  "footer": [_link(x) for x in body.parked.footer]}
    except HTTPException:
        await db.rollback()
        raise
    record = dict(snap.record)
    record[PARKED] = parked
    outcome = await write_chrome(db, snap, record, value)
    await audit.log(db, "site_simple_menu", outcome, user.id, getattr(user, "full_name", None), changes={
        "header_links": len(value["header"]["links"]), "bar_links": len(value["header"].get("bar_links", [])),
        "footer_links": len(value["footer"]["links"]), "footer_groups": len(value["footer"].get("groups", [])),
        "live": snap.live})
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
