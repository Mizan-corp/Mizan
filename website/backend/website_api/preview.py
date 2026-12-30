"""/_preview/<pass>/<page id> on a site's host: the editor's preview (app/platform/site/preview.py)."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.platform.site import passes, preview
from app.platform.site.addresses import Addresses, is_clean
from app.platform.tenancy.context import bind_tenant

from .routers import public_pages as pp

router = APIRouter()


def headers(editor: str) -> dict[str, str]:
    """Only the editor that asked may frame it (this wins over X-Frame-Options), and nothing is sent from it."""
    policy = pp._SECTION_HEADERS["Content-Security-Policy"].replace("frame-ancestors 'none'", f"frame-ancestors {editor}")
    return {**pp._SECTION_HEADERS, "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex, nofollow",
            "Content-Security-Policy": policy.replace("form-action 'self'", "form-action 'none'")}


@router.get("/site/{slug}/_preview/{value}/{page_id}/section", response_class=HTMLResponse, include_in_schema=False)
async def preview_section(slug: str, value: str, page_id: uuid.UUID, request: Request, lang: str | None = None, section: str | None = None,
                          variant: str | None = None, type: str | None = None, preset: str | None = None, theme: str | None = None,
                          db: AsyncSession = Depends(get_db)):
    """The editor's pictures: one section alone, in a layout of it or ready to add, or the page in another theme."""
    return await _draw(slug, value, page_id, request, lang, db, {"section": section, "variant": variant, "kind": type, "preset": preset, "theme": theme})


@router.get("/site/{slug}/_preview/{value}/{page_id}", response_class=HTMLResponse, include_in_schema=False)
async def preview_page(slug: str, value: str, page_id: uuid.UUID, request: Request, lang: str | None = None,
                       version: uuid.UUID | None = None, db: AsyncSession = Depends(get_db)):
    """The page as its draft has it; `version`: with that older version of it, or of a part of every page, instead."""
    return await _draw(slug, value, page_id, request, lang, db, version=version)


async def _draw(slug: str, value: str, page_id: uuid.UUID, request: Request, lang: str | None, db: AsyncSession,
                one: dict[str, str | None] | None = None, version: uuid.UUID | None = None) -> HTMLResponse:
    host = pp._public_host(request)
    label = pp._workspace_gate(host, slug)
    found = passes.read(value, preview.PURPOSE)
    if found is None:  # an editor at work asks for more pages than any visitor, and its pass says who it is
        if not await pp._page_rate_ok(request, host):
            raise pp._slow_down()
        raise pp._not_found()
    from app.platform.settings.business_profile import ROWS_SQL
    await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
    shop = (await db.execute(text(
        f"SELECT t.id, t.slug, t.country, {ROWS_SQL.format(tenant='t.id')} AS profile FROM tenants t"
        " WHERE t.id = :t AND t.status = 'active'"), {"t": found.tenant_id})).first()
    await db.execute(text("SELECT set_config('app.bypass', 'off', true)"))
    if shop is None or (label is not None and shop.slug != slug):
        raise pp._not_found()
    await bind_tenant(db, shop.id)
    draft = await preview.drafts(db, page_id)
    if draft is None:
        raise pp._not_found()
    page, rows = draft
    if one is not None:
        rows = await preview.sample(db, page, rows, **one)
    elif version is not None:
        rows = await preview.older(db, rows, version)
    if rows is None:
        raise pp._not_found()
    from app.platform.site.assemble import public_html
    from app.platform.site.shop_details import contacts

    details = pp._shown_details(shop)
    base = Addresses(slug, pp._page_language(page.titles or {}, None), prefixed=is_clean(request)).root
    html = await public_html(
        db, tenant_id=shop.id, page_row=page, lang=lang, link_base=base, path=f"{base}/{page.slug}", canonical=None,
        contacts=contacts(details, None), details=details, allow_data=True, prefixed=is_clean(request), country=shop.country,
        rows=rows, editor=None if one else found.about)
    return HTMLResponse(html, headers=headers(found.about))
