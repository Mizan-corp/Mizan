"""The pages a module brings to the shop's site (app/framework/public_pages.py), at /<prefix> and /<prefix>/<rest>.

public_pages.py asks here when none of the shop's own pages answers an address, so a shop's page with that address
wins. The page wears the theme, header and footer of the site's front page; on a site built from sections it is made
of the site's own sections (module_sections.py). The service or product it leads to is shown only on a site that shows
the shop's connected data somewhere. Its languages are those it is written in that the site has too: the first is at
the bare address, and any other language's address leads to it.
"""
import logging
from dataclasses import replace

from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.framework import public_pages
from app.framework.activation import get_active_modules
from app.framework.storefront_runtime import ProjectionInvalid, SourceContext, SourceUnavailable
from app.platform.settings import countries
from app.platform.site import module_pages
from app.platform.site.addresses import Addresses, encoded, is_clean
from app.platform.site.lang_switch import title_languages
from app.platform.site.module_sections import as_page
from app.platform.site.service import search_indexable
from app.platform.site.service import site_languages as site_languages_of
from app.platform.tenancy.context import current_tenant_id

from . import public_pages as pp

logger = logging.getLogger(__name__)
MAX_ADDRESS = 300


async def respond(db: AsyncSession, request: Request, host: str, slug: str, address: str) -> Response | None:
    """The page at this address, or None: no module of this shop has one there."""
    prefix, _, rest = address.partition("/")
    if len(address) > MAX_ADDRESS or prefix not in public_pages.prefixes():
        return None
    try:
        tid, row, front, rows = await pp._front(db, host, slug)
        active = frozenset(await get_active_modules(db))
        pages = public_pages.at(prefix, active)
        if pages is None:
            return None
        site_languages = (await site_languages_of(db) if front.sections is True else ()) or title_languages(front.titles)
        asked, clean = request.query_params.get("lang"), is_clean(request)
        lang = asked if asked in site_languages else site_languages[0]
        page = await pages.read(db, SourceContext(tid, lang, active, audience="public"), rest)
        if page is None:
            return None
        languages = module_pages.offered(page.languages, site_languages)
        if clean and asked and asked not in languages[1:]:
            from app.platform.site.lang_switch import switch_href

            return RedirectResponse(switch_href(pp._here(request), languages[0], languages[0], "/", prefixed=True), status_code=302)
        if lang not in languages:
            lang = languages[0]
            page = await pages.read(db, SourceContext(tid, lang, active, audience="public"), rest)
            if page is None:
                return None
        theme = row.activation_theme if isinstance(row.activation_theme, dict) else {}
        indexable = pp._workspace_label(host) is not None and search_indexable(theme)
        page = replace(page, languages=languages, record=page.record if any(r.allow_data for r in rows) else None)
        if front.sections is True:
            module_pages.hold(pages, page)
            shown, made = as_page(pages, page, rest, lang, await module_pages.record_of(db, page.record, lang))
            html = await pp.section_page(db, request, row, shown, slug, front.slug, lang=lang, canonical_host=host,
                                         address=address, indexable=indexable, made=made)
            return _answer(request, html, indexable, pp._SECTION_HEADERS)
        theme = pp._with_details(theme, pp._shown_details(row))
        site = Addresses(slug, languages[0], prefixed=clean)
        link_base = site.link_base(lang)
        html = await module_pages.draw(
            db, pages, page, rest, lang, theme,
            {"canonical": f"https://{host}{encoded(f'{site.root}/{address}')}", "default_language": languages[0],
             ("index" if indexable else "noindex"): True, "here": pp._here(request), "prefixed": clean},
            link_base=link_base, brand_href=(link_base or "/") if front.is_home else None,
            country=countries.known(row.country), categories=await pp._shop_categories(db, host, slug, tid, theme),
            cart_count=await pp._cart_quantity(db, (getattr(request, "cookies", None) or {}).get("mizan_cart")))
    except (SourceUnavailable, ProjectionInvalid, ValueError) as err:
        logger.warning("page %s of module pages unavailable: %s: %s", prefix, type(err).__name__, err)
        raise pp._unavailable() from None
    finally:
        current_tenant_id.set(None)
    return _answer(request, html, indexable, pp._HEADERS)


def _answer(request: Request, html: str, indexable: bool, headers) -> Response:
    if indexable:
        from .public_robots import allow_indexing

        allow_indexing(request)
    return HTMLResponse(html, headers=headers)
