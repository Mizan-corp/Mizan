"""The editor's preview (ADR-021 D10, PLAN M1-27): a page as its saved draft has it, drawn by the site's own renderer on the
site's own host, so what the owner sees is what visitors will get and the page's script never runs beside his ERP session.

The ERP hands the editor an address signed for its own origin (POST /site/preview); only that origin may put it in a frame.
The website draws it (website_api/preview.py). The runtime's `editor-bridge` tells the editor what was pressed."""
from __future__ import annotations

import uuid
from types import SimpleNamespace
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.origins import cors_allows
from app.db.base import get_db
from app.dependencies import require_perm
from app.platform.tenancy.context import bound_tenant_id

from . import passes, service

PURPOSE = "preview"
SECONDS = 60 * 60

preview_router = APIRouter(prefix="/site/preview", tags=["Site pages"], dependencies=[Depends(require_perm("site.design"))])


class PreviewOut(BaseModel):
    base: str  # a page's preview is at <base>/<its id>?lang=ar
    minutes: int


@preview_router.post("", response_model=PreviewOut)
async def open_preview(request: Request, db: AsyncSession = Depends(get_db)):
    origin = request.headers.get("origin")
    # On a shop's own server the ERP and its API share one address, which no list names.
    if not origin or not (cors_allows(origin) or urlsplit(origin).netloc == request.headers.get("host")):
        raise HTTPException(400, "المعاينة بتفتح من ميزان بس")
    host = service._public_host_for(await service._tenant_site_slug(db))
    if not host:
        raise HTTPException(409, "موقعك لسه مالوش عنوان، فالمعاينة مش هتفتح")
    value = passes.issue(PURPOSE, bound_tenant_id(), SECONDS, about=origin)
    return {"base": service.public_address(host, await service._site_slug(db), f"/_preview/{value}"), "minutes": SECONDS // 60}


async def drafts(db: AsyncSession, page_id: uuid.UUID) -> tuple[SimpleNamespace, list[SimpleNamespace]] | None:
    """(the page, every document of the site) as the drafts have them; None when that page isn't one made of sections.
    The workspace is bound."""
    from sqlalchemy import text

    from .documents import is_schema2

    rows = [SimpleNamespace(**r._mapping) for r in (await db.execute(text(
        "SELECT id, kind, template, slug, is_home, titles, COALESCE(draft_tree, published_tree) AS published_tree FROM site_pages"
        " WHERE tenant_id = :t AND kind <> 'template' AND status <> 'archived' AND COALESCE(draft_tree, published_tree) IS NOT NULL"
    ), {"t": bound_tenant_id()})).all()]
    page = next((r for r in rows if r.id == page_id and r.kind == "page"), None)
    return (page, rows) if page is not None and is_schema2(page.published_tree) else None
