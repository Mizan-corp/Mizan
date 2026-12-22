"""One saved page drawn exactly as a visitor gets it, for the Simple Studio's preview.

`POST /site/simple/preview {page_id, language, device}` resolves the page's draft (or its
published tree when it has no draft) with the signed-in data preview's context, the same way
`POST /site/data/preview` does, and renders it with `render_document` and the site settings a
visitor gets. The Studio shows the answer in a sandboxed frame, so the owner sees the site's own
styles (product links, cards, the header and footer) instead of the editor's canvas approximation.
Nothing is written and nothing becomes public.
"""
from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm

router = APIRouter(prefix="/site/simple", tags=["Site Simple Studio"])


class PreviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    page_id: uuid.UUID
    language: Literal["ar", "en"] = "ar"
    device: Literal["desktop", "mobile"] = "desktop"


async def _sample_route_category(db, ctx, tree):
    """The category page reads the category its address names; the preview has no address, so
    it shows one real category the visitor could open (the same probe the publish approval uses),
    the way the data preview shows one real product on the product page."""
    from dataclasses import replace
    from app.platform.site import service
    from app.platform.site.storefront.registry import route_probe
    refs = service.route_references(tree).get("c") or set()
    sample = route_probe(db)
    for module, source in sorted(refs):
        keys = await sample(ctx, "c", module, source)
        if keys:
            return replace(ctx, route_item=keys[0])
    return ctx


@router.post("/preview")
async def preview_page(data: PreviewIn, db: AsyncSession = Depends(get_db), _=Depends(require_perm("site.manage"))):
    from app.framework.manifest import page_problems
    from app.framework.storefront_runtime import ProjectionInvalid, SourceUnavailable
    from app.platform.site import service
    from app.platform.site.models import SitePage
    from app.platform.site.render import render_document
    from app.platform.site.simple_flag import simple_studio_enabled
    from app.platform.site.storefront.bindings import resolve_tree
    from app.platform.site.storefront.card_runtime import has_card, resolve_cards
    from app.platform.site.storefront.registry import collection_registry, item_resolver, scalar_registry
    from app.platform.site.storefront.repeats import has_repeat
    from app.platform.site.storefront.router import _sample_route_item, context

    if not await simple_studio_enabled(db):
        raise HTTPException(404, "غير متاح")
    page = await db.get(SitePage, data.page_id)
    if page is None or page.status == "archived":
        raise HTTPException(404, "الصفحة مش موجودة")
    draft = page.draft_tree is not None and page.draft_tree != page.published_tree
    tree = page.draft_tree if page.draft_tree is not None else page.published_tree
    out = {"status": page.status, "draft": draft, "html": ""}
    if tree is None:
        return out
    await service.check_bound_tree(db, tree)
    lang = data.language
    ctx = await context(db, lang)
    try:
        ctx = await _sample_route_item(db, ctx, tree)
        if getattr(ctx, "route_item", None) is None:
            ctx = await _sample_route_category(db, ctx, tree)
        if has_card(tree):
            resolved, _listing = await resolve_cards(db, tree, ctx, page=1)
        elif has_repeat(tree):
            from app.platform.site.storefront.composition import resolve_composition
            resolved = await resolve_composition(tree, scalar_registry(db), collection_registry(db), ctx, item_resolver(db))
        else:
            resolved = await resolve_tree(tree, scalar_registry(db), ctx, lambda t: page_problems(t, ("en", "ar")),
                                          item_resolver(db))
    except SourceUnavailable:
        raise HTTPException(422, "بيانات الصفحة مش متاحة دلوقتي.") from None
    except ProjectionInvalid:
        raise HTTPException(503, "مقدرناش نتأكد من بيانات الصفحة. جرّب تاني.") from None
    titles = page.titles if isinstance(page.titles, dict) else {}
    languages = [k for k in titles if k in ("ar", "en")] or [lang]
    meta = {"canonical": "", "titles": titles, "descriptions": {}, "languages": languages,
            "default_language": "ar" if "ar" in languages else languages[0], "noindex": True}
    theme = await service.resolved_settings(db)
    out["html"] = render_document(resolved, meta, theme if isinstance(theme, dict) else None, lang=lang,
                                  device=data.device)
    return out
