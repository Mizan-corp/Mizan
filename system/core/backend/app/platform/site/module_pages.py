"""Draws the pages a module brings to the shop's site (framework/public_pages.py) on today's pages: its list, one of
them, and their cards, in the shop's own theme, header and footer. A page is drawn from what the module gives at
that moment; nothing of it is saved among the site's pages."""
from __future__ import annotations

import html
import logging
import math
import re
from collections.abc import Mapping
from contextvars import ContextVar
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy.ext.asyncio import AsyncSession

from app.framework import site_records
from app.framework.activation import get_active_modules
from app.framework.manifest import page_problems
from app.framework.public_pages import Card, PublicPage, PublicPages
from app.framework.storefront_runtime import SourceContext, SourceUnavailable
from app.platform.site import render as R
from app.platform.site import service
from app.platform.tenancy.context import bound_tenant_id

log = logging.getLogger(__name__)
_asking: ContextVar[bool] = ContextVar("asking_modules_for_pages", default=False)
CSS = R._minify_css((Path(__file__).parent / "assets" / "module-pages.css").read_text(encoding="utf-8"))
MAX_STRIPS, STRIP_CARDS = 4, 3
CONTENTS_FROM = 3  # headings: a shorter page is seen whole
WORDS_A_MINUTE = 200
MONTHS = {"ar": ("يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"),
          "en": ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")}
WORDS = {
    "contents": ("في الصفحة دي", "On this page"),
    "all": ("عرض الكل", "See all"),
    "product": ("شوف المنتج", "See the product"),
    "form": ("اطلب الخدمة", "Ask for this service"),
    "whatsapp": ("اطلبها على واتساب", "Ask for it on WhatsApp"),
    "phone": ("اتصل واطلبها", "Call and ask for it"),
}
_TAGS = re.compile(r"<[^>]*>")
_PHOTO_SIZES = "(max-width:768px) calc(100vw - 48px), 720px"
_CARD_SIZES = "(max-width:768px) 70vw, 360px"


def say(pair: tuple[str, str], lang: str) -> str:
    """A pair is (Arabic, English); one that isn't written is said in the other."""
    return (pair[1] or pair[0]) if lang == "en" else (pair[0] or pair[1])


def _words(nodes) -> int:
    text = " ".join(_TAGS.sub(" ", v) for n in nodes for copy in (n.get("content") or {}).values() if isinstance(copy, Mapping)
                    for v in (copy.get("text"), copy.get("html")) if isinstance(v, str))
    return len(html.unescape(text).split())


def reading_time(nodes, lang: str) -> str:
    n = max(1, math.ceil(_words(nodes) / WORDS_A_MINUTE))
    if lang == "en":
        return f"{n} min read"
    return "قراءة دقيقة" if n == 1 else "قراءة دقيقتين" if n == 2 else f"قراءة {n} {'دقايق' if n <= 10 else 'دقيقة'}"


def day(at: datetime, lang: str) -> str:
    return f"{at.day} {MONTHS['en' if lang == 'en' else 'ar'][at.month - 1]} {at.year}"


def _photo(src: str | None, alt: str, sizes: str, photos: Mapping, after: str = ' decoding="async"') -> str:
    from app.platform.site.photos import photo_html

    src = R._safe_src(src)
    return photo_html(R._esc(src), photos.get(src), sizes=sizes, alt=R._esc(alt), after=after) if src else ""


def cards_html(cards, prefix: str, level: int, link, photos: Mapping) -> str:
    """`link` makes an address of the site from one that starts at its root."""
    out = []
    for card in cards:
        photo = _photo(card.photo, "", _CARD_SIZES, photos, ' decoding="async" loading="lazy"')
        out.append(f'<a class="mz-mp-card" href="{R._esc(link(f"/{prefix}/{card.rest}"))}">'
                   + (f'<span class="mz-mp-card-photo">{photo}</span>' if photo else "")
                   + f'<span class="mz-mp-card-words"><h{level} dir="auto">{R._esc(card.title)}</h{level}>'
                   + (f'<span dir="auto">{R._esc(card.line)}</span>' if card.line else "") + '</span></a>')
    return f'<div class="mz-mp-cards">{"".join(out)}</div>' if out else ""


def offered(written, site_languages) -> tuple[str, ...]:
    """The languages a page has an address in: those it is written in that the site has too, the site's first one
    first. One written in none of them keeps its own first."""
    return tuple(lang for lang in site_languages if lang in written) or tuple(written[:1])


def _one_column(nodes) -> dict:
    return {"id": "n_module0root", "type": "section", "settings": {}, "content": {}, "children": [
        {"id": "n_module0cols", "type": "columns", "settings": {"desktop": {"columns": 1}}, "content": {}, "children": [
            {"id": "n_module00col", "type": "column", "settings": {}, "content": {}, "children": list(nodes)}]}]}


async def record_of(db: AsyncSession, ref: tuple[str, str] | None, lang: str) -> dict | None:
    """The service or product a page leads to as the site shows it now, with its button; None when it doesn't."""
    if ref is None:
        return None
    source = next((s for s in site_records.sources(await get_active_modules(db)) if s.id == ref[0]), None)
    found = (await source.read(db, [ref[1]])).get(ref[1]) if source else None
    if found is None or not found.on_site:
        return None
    name, button = say(found.name, lang), None
    if source.kind == "service":
        from app.platform.site.service_ask import way

        ask = await way(db, found.id, lang, name)
        button = (say(WORDS[ask.by], lang), ask.href) if ask else None
    elif found.path:
        button = (say(WORDS["product"], lang), found.path)
    return {"kind": source.kind, "name": name, "price": say(found.price, lang) if found.price else "", "photo": found.photo, "button": button}


def _record_html(record: dict, link, photos: Mapping) -> str:
    photo = _photo(record["photo"], "", "96px", photos)
    button = ""
    if record["button"]:
        words, href = record["button"]
        button = (f'<a class="mz-button mz-button-primary" href="{R._esc(link(href))}"{R._new_tab(href)}>{R._esc(words)}</a>')
    return ('<div class="mz-mp-record">' + (f'<span class="mz-mp-record-photo">{photo}</span>' if photo else "")
            + f'<p class="mz-mp-record-name" dir="auto">{R._esc(record["name"])}</p>'
            + (f'<p class="mz-mp-record-price"><bdi>{R._esc(record["price"])}</bdi></p>' if record["price"] else "") + button + '</div>')


def _body(page: PublicPage, prefix: str, lang: str, record: dict | None, link, link_base: str | None,
          link_lang: str | None, photos: Mapping) -> str:
    parts, contents = [], []
    for i, node in enumerate(page.nodes):
        drawn = R._render_node(node, lang, "desktop", link_base=link_base, link_lang=link_lang)
        words = ((node.get("content") or {}).get(lang) or {}).get("text")
        if node["type"] == "heading" and drawn and isinstance(words, str) and words.strip():
            if (node.get("settings") or {}).get("desktop", {}).get("level") != 3:
                contents.append(f'<li><a href="#mz-part-{i}" dir="auto">{R._esc(_TAGS.sub("", words).strip())}</a></li>')
            drawn = f'<div id="mz-part-{i}" class="mz-mp-part">{drawn}</div>'
        parts.append(drawn)
    facts = ([f'<time datetime="{page.published:%Y-%m-%d}">{R._esc(day(page.published, lang))}</time>',
              f"<span>{R._esc(reading_time(page.nodes, lang))}</span>"] if page.published and parts else [])
    photo = _photo(page.photo, page.title, _PHOTO_SIZES, photos)
    main = ((f'<p class="mz-mp-facts">{"".join(facts)}</p>' if facts else "") + (f'<figure class="mz-mp-photo">{photo}</figure>' if photo else "")
            + (f'<div class="mz-mp-body">{"".join(parts)}</div>' if parts else ""))
    label = R._esc(say(WORDS["contents"], lang))
    side = ((f'<nav class="mz-mp-contents" aria-label="{label}"><h2>{label}</h2><ol>{"".join(contents)}</ol></nav>'
             if len(contents) >= CONTENTS_FROM else "") + (_record_html(record, link, photos) if record else ""))
    article = (f'<article class="mz-mp-page{" mz-mp-sided" if side else ""}"><div class="mz-mp-main">{main}</div>'
               + (f'<aside class="mz-mp-side">{side}</aside>' if side else "") + '</article>' if main or side else "")
    title = f'<h2 class="mz-mp-more" dir="auto">{R._esc(page.cards_title)}</h2>' if page.cards and page.cards_title else ""
    cards = cards_html(page.cards, prefix, 3 if title else 2, link, photos)
    return f'<div class="mz-mp">{article}{title}{cards}</div>'


def hold(pages: PublicPages, page: PublicPage) -> None:
    """To what a saved page is held to: a module's words never bring a block or a link a shop's page can't have."""
    problems = page_problems(_one_column(page.nodes), service.LANGUAGES) if page.nodes else ()
    if problems:
        raise ValueError(f"{pages.module}: {problems[0]}")


async def draw(db: AsyncSession, pages: PublicPages, page: PublicPage, rest: str, lang: str, theme: dict | None, meta: dict,
               *, link_base: str | None = None, **frame) -> str:
    """The whole document. `meta` and `frame` are render_document's; `rest` is "" for the list."""
    from app.platform.site.assemble import media_facts, media_files

    hold(pages, page)
    record = await record_of(db, page.record, lang)
    photos = await media_facts(db, bound_tenant_id(), media_files(
        theme, [page.photo, *(c.photo for c in page.cards), record["photo"] if record else None]))
    band = {"id": "n_module0band", "type": "page_band", "settings": {"desktop": {"size": "compact"}}, "content": {}}
    link_lang = lang if lang != meta.get("default_language") and not meta.get("prefixed") else None

    def link(href: str) -> str:
        return R._site_link(href, link_base, link_lang)

    return R.render_document(
        _one_column([band]), {**meta, "titles": {lang: page.title}, "descriptions": {lang: page.description} if page.description else {},
               "languages": list(page.languages), "image": page.photo,
               "crumb": (say(pages.name, lang), f"/{pages.prefix}") if rest else None},
        theme, lang=lang, link_base=link_base, page_path=pages.prefix, photos=photos,
        module_page=_body(page, pages.prefix, lang, record, link, link_base, link_lang, photos), **frame)


async def to_link(db: AsyncSession, active_modules) -> list[tuple[str, tuple[str, str]]]:
    """[(address, name)] of what the shop's modules have to show now: what its menu can lead to. Nothing while a module
    is being asked: one that looks the site up for its answer would otherwise be asked again, without end."""
    from app.framework import public_pages

    if _asking.get():
        return []
    found, token = [], _asking.set(True)
    try:
        for pages in public_pages.pages(active_modules):
            try:
                if await pages.entries(db, SourceContext(bound_tenant_id(), "ar", frozenset(active_modules), audience="public")):
                    found.append((pages.prefix, pages.name))
            except SourceUnavailable as err:
                log.warning("menu: no %s pages: %s", pages.prefix, err)
    finally:
        _asking.reset(token)
    return found


async def _prepared(db: AsyncSession) -> SimpleNamespace:
    """The site as the shop has it so far, while none is live: what `service_ask.live_pages` says of a front page, from
    the drafts, and the site document and groups of one built from sections."""
    from sqlalchemy import text

    from app.platform.settings.business_profile import ROWS_SQL
    from app.platform.site.documents import is_schema2
    from app.platform.site.simple.menu import preview_settings

    tid = bound_tenant_id()
    shop = (await db.execute(text(f"SELECT country, {ROWS_SQL.format(tenant='tenants.id')} AS profile FROM tenants WHERE id = :t"), {"t": tid})).one()
    rows = (await db.execute(text(
        "SELECT kind, template, titles, is_home, COALESCE(draft_tree, published_tree) AS tree FROM site_pages"
        " WHERE tenant_id = :t AND kind <> 'template' AND status <> 'archived' ORDER BY is_home DESC, slug"), {"t": tid})).all()
    front = next((r for r in rows if r.kind == "page"), None)
    return SimpleNamespace(
        is_home=True, titles=front.titles if front else {}, sections=front is not None and is_schema2(front.tree),
        theme=await preview_settings(db), country=shop.country, allow_data=True, profile=shop.profile,
        drafts=SimpleNamespace(site=next((r.tree for r in rows if r.kind == "site"), None),
                               groups={r.template: r.tree for r in rows if r.kind == "group"}))


def _whole(document: str) -> str:
    """A page built from sections, holding its stylesheets itself: the ERP doesn't serve the site's files. Its scripts
    are left out, as nothing runs in a preview."""
    from app.platform.site.runtime_files import PREFIX, lookup

    def sheet(match) -> str:
        found = lookup(*match.groups())
        return f"<style>{found[0].decode()}</style>" if found else ""

    document = re.sub(rf'<link rel="stylesheet" href="{PREFIX}([0-9a-f]+)/([\w-]+\.css)">', sheet, document)
    return re.sub(rf'<script type="module" src="{PREFIX}[^"]*"></script>\n?|<link rel="modulepreload" href="{PREFIX}[^"]*">\n?', "", document)


async def preview(db: AsyncSession, prefix: str, page: PublicPage, language: str) -> str:
    """The page as the shop's site would show it, from what the module has now, saved or not: for the module's own
    editor in the ERP, half written too. A module's page goes on the live site the moment it is published, so it wears
    what visitors see there now, and not what the shop changed since; what the shop has prepared, while no site is live.
    Whoever calls it has checked who asks."""
    from app.framework import public_pages
    from app.platform.settings import countries
    from app.platform.settings.business_profile import published
    from app.platform.site.addresses import Addresses
    from app.platform.site.assemble import public_html
    from app.platform.site.lang_switch import title_languages
    from app.platform.site.module_sections import as_page
    from app.platform.site.service_ask import live_pages
    from app.platform.site.shop_details import contacts, with_brand
    from app.platform.site.simple.preview import shop_categories

    active = frozenset(await get_active_modules(db))
    pages = public_pages.at(prefix, active)
    if pages is None:
        raise ValueError(f"no active module has pages at {prefix}")
    live = await live_pages(db)
    front = live[0] if live else await _prepared(db)
    on_site = (await service.site_languages(db, draft=not live) if front.sections else ()) or (
        title_languages(front.titles) if front.titles else service.LANGUAGES)
    # In a language it isn't written in yet, the page is drawn as it will be; one the site doesn't have, by itself.
    languages = offered(tuple(dict.fromkeys((*page.languages, language))), on_site)
    page = replace(page, languages=languages if language in languages else (language,),
                   record=page.record if not live or any(r.allow_data for r in live) else None)
    details = published(front.profile, front.country)
    theme = front.theme if isinstance(front.theme, dict) else {}
    # Its own address isn't settled while it is written.
    path = f"/{prefix}/preview"
    canonical = f"https://{live[0].host if live else 'preview.invalid'}{path}"
    if front.sections:
        hold(pages, page)
        row, made = as_page(pages, page, "preview", language, await record_of(db, page.record, language))
        return _whole(await public_html(
            db, tenant_id=bound_tenant_id(), page_row=row, lang=language, link_base="", path=path, canonical=canonical,
            contacts=contacts(details, R._whatsapp_href(theme)), details=details, served={r.slug for r in live},
            allow_data=bool(front.allow_data), here=path, prefixed=True, country=front.country, made=made,
            tried=None if live else front.drafts))
    theme = with_brand(theme, details) if details else theme
    base = Addresses("", page.languages[0], prefixed=True).link_base(language)
    return await draw(
        db, pages, page, "preview", language, theme,
        {"canonical": canonical, "default_language": page.languages[0], "noindex": True, "here": path, "prefixed": True},
        link_base=base, brand_href=(base or "/") if front.is_home else None, country=countries.known(front.country),
        categories=await shop_categories(db, SourceContext(bound_tenant_id(), "ar", active, audience="public"), theme))


def _strip_nodes(tree) -> list[dict]:
    found, stack = [], [tree]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            if node.get("type") == "module_strip" and isinstance(node.get("id"), str):
                found.append(node)
            stack.extend(node.get("children") or [])
    return found


async def strips(db: AsyncSession, tree, ctx: SourceContext) -> dict[str, tuple[PublicPages, list[Card]]]:
    """What each strip on a page of the shop's own shows now: {node id: (whose, the cards)}. One whose module is off,
    or has nothing in this language, isn't in it and draws nothing."""
    from app.framework import public_pages

    out = {}
    for node in _strip_nodes(tree)[:MAX_STRIPS]:
        desktop = (node.get("settings") or {}).get("desktop") or {}
        pages = public_pages.at(str(desktop.get("pages") or ""), ctx.active_modules)
        if pages is None or pages.strip is None:
            continue
        limit = desktop.get("limit") if type(desktop.get("limit")) is int else STRIP_CARDS
        try:
            cards = await pages.strip.read(db, ctx, min(max(limit, 2), 6))
        except SourceUnavailable as err:
            log.warning("strip: no %s pages: %s", pages.prefix, err)
            continue
        if cards:
            out[node["id"]] = (pages, cards)
    return out


def strip_photos(found: Mapping) -> list:
    return [card.photo for _, cards in found.values() for card in cards]


def strip_html(node: dict, content: Mapping, lang: str) -> str:
    """The newest few of a module's pages, on a page of the shop's own."""
    page = R._PAGE_CTX.get() or {}
    pages, cards = (page.get("module_strips") or {}).get(node.get("id")) or (None, None)
    if not cards:
        return ""

    def link(href: str) -> str:
        return R._site_link(href, page.get("link_base"), page.get("link_lang"))

    typed = content.get("title")
    title = typed.strip() if isinstance(typed, str) and typed.strip() else say(pages.strip.title, lang)
    return (f'<section class="mz-mp mz-mp-strip"><div class="mz-mp-head"><h2 dir="auto">{R._esc(title)}</h2>'
            f'<a href="{R._esc(link(f"/{pages.prefix}"))}">{say(WORDS["all"], lang)}</a></div>'
            f'{cards_html(cards, pages.prefix, 3, link, page.get("photos") or {})}</section>')
