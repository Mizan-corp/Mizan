"""/sitemap.xml on a shop's own host (ADR-021 D11, PLAN M1-09b): what a search engine may list.

It exists only while robots.txt allows crawling (`public_robots.site_indexable`: the site is live and
every public page carries «يظهر في جوجل»); otherwise, and on every other host, it is a 404. robots.txt
names it in its `Sitemap:` line.

It lists, once per language with the others as alternates:
- every page the site serves on this host, except a visitor's own (cart, checkout, account, repair
  tracking) and the product and category pages, which show nothing without a record;
- every product a visitor can open, and every category holding one, at its own address, when the
  product or the category page is served;
- every page a module brings (public_module_pages.py), unless a page of the shop's own has its address.
A page's `lastmod` is when it was last published, a product's when it last changed, a category's when
one of its products did.
"""
from __future__ import annotations

import logging
from datetime import timezone
from xml.sax.saxutils import escape

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.framework import public_pages
from app.framework.activation import get_active_modules
from app.framework.storefront_runtime import SourceContext, SourceUnavailable
from app.platform.site.addresses import Addresses, encoded
from app.platform.site.module_pages import offered
from app.platform.tenancy.context import bind_tenant, current_tenant_id

from . import public_pages as pp
from .public_robots import site_indexable

log = logging.getLogger(__name__)
router = APIRouter(tags=["Public site pages"])

MAX_URLS = 50_000  # the sitemap protocol's limit for one file


async def _entries(db: AsyncSession, host: str, slug: str) -> list[tuple[str, tuple[str, ...], object]]:
    """[(path in the default language, the languages it is served in, when it changed)]."""
    from app.activities.general.modules.inventory.storefront.cards import public_addresses, public_category_addresses
    from app.platform.site.render import visitor_only_page

    await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
    try:
        served = (await db.execute(text(
            "SELECT a.tenant_id, a.page_path, a.allow_connected_data FROM site_activation a"
            " JOIN tenants t ON t.id = a.tenant_id"
            " WHERE a.host = :h AND a.slug = :s AND a.enabled IS TRUE AND t.slug = :s AND t.status = 'active'"
        ), {"h": host, "s": slug})).all()
    finally:
        await db.execute(text("SELECT set_config('app.bypass', 'off', true)"))
    if not served:
        return []
    tid = served[0].tenant_id
    connected = {r.page_path for r in served if r.allow_connected_data}
    await bind_tenant(db, tid)
    pages = (await db.execute(text(
        "SELECT p.slug, p.is_home, COALESCE(p.published_titles, p.titles) AS titles, p.published_tree,"
        " (SELECT max(r.created_at) FROM site_page_revisions r WHERE r.tenant_id = :t AND r.page_id = p.id) AS published_at"
        " FROM site_pages p WHERE p.tenant_id = :t AND p.kind = 'page' AND p.status = 'published'"
        " AND p.published_tree IS NOT NULL AND p.slug = ANY(:paths) ORDER BY p.is_home DESC, p.slug"
    ), {"t": tid, "paths": [r.page_path for r in served]})).all()
    out = []
    for page in pages:
        if visitor_only_page(page.published_tree) or pp._reads_url_record(page.published_tree):
            continue
        out.append(("/" if page.is_home else f"/{page.slug}", await pp._page_languages(db, page), page.published_at))
    modules = frozenset(await get_active_modules(db))
    for path, read in (("category", public_category_addresses), ("product", public_addresses)):
        page = next((p for p in pages if p.slug == path and p.slug in connected), None)
        if page is None:
            continue
        languages = await pp._page_languages(db, page)
        try:
            records = await read(db, SourceContext(tid, languages[0], modules, audience="public"))
        except SourceUnavailable as err:
            log.warning("sitemap of %s: no %s pages: %s", slug, path, err)
            continue
        out += [(f"/{path}/{segment}", languages, changed) for segment, changed in records]
    front = pages[0] if pages else None
    if front is not None:
        out += await _module_entries(db, tid, modules, await pp._page_languages(db, front), {path for path, *_ in out})
    return out


async def _module_entries(db: AsyncSession, tid, modules, site_languages, taken) -> list[tuple[str, tuple[str, ...], object]]:
    out = []
    for pages in public_pages.pages(modules):
        try:
            entries = await pages.entries(db, SourceContext(tid, site_languages[0], modules, audience="public"))
        except SourceUnavailable as err:
            log.warning("sitemap: no %s pages: %s", pages.prefix, err)
            continue
        at = {f"/{pages.prefix}" + (f"/{e.rest}" if e.rest else ""): e for e in entries}
        out += [(path, offered(e.languages, site_languages), e.changed) for path, e in at.items() if path not in taken]
    return out


def sitemap(host: str, slug: str, entries) -> str:
    """The sitemap document: one <url> per page and language, each naming all of the page's."""
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">']
    count = 0
    for path, languages, changed in entries:
        if count + len(languages) > MAX_URLS:
            log.warning("sitemap of %s: cut at %d addresses", slug, count)
            break
        site = Addresses(slug, languages[0], prefixed=True)
        at = {lang: escape(f"https://{host}{encoded(site.page(path, lang))}") for lang in languages}
        lastmod = (f"<lastmod>{changed.astimezone(timezone.utc):%Y-%m-%dT%H:%M:%SZ}</lastmod>" if changed else "")
        alternates = "".join(f'<xhtml:link rel="alternate" hreflang="{lang}" href="{url}"/>' for lang, url in at.items()
                             ) if len(at) > 1 else ""
        out += [f"<url><loc>{url}</loc>{lastmod}{alternates}</url>" for url in at.values()]
        count += len(at)
    return "\n".join([*out, "</urlset>", ""])


@router.api_route("/sitemap.xml", methods=["GET", "HEAD"], include_in_schema=False)
async def sitemap_xml(request: Request, db: AsyncSession = Depends(get_db)):
    host = pp._public_host(request)
    slug = pp._workspace_label(host)
    if slug is None:
        raise pp._not_found()
    if not await pp._page_rate_ok(request, host):
        raise pp._slow_down()
    if not await site_indexable(db, host, slug):
        raise pp._not_found()
    try:
        body = sitemap(host, slug, await _entries(db, host, slug))
    finally:
        current_tenant_id.set(None)
    # The file itself stays out of search results (SiteRobots' noindex); its addresses do not.
    return Response(body, media_type="application/xml",
                    headers={"Cache-Control": "public, max-age=300", "X-Content-Type-Options": "nosniff"})
