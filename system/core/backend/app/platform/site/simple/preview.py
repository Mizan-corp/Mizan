"""One saved page drawn exactly as a visitor gets it, for the Simple Studio's preview.

`POST /site/simple/preview {page_id, language, device, tree?}` resolves the page's draft (or its
published tree when it has no draft; or `tree`, the on-page editor's unsaved draft of that page) with the signed-in data preview's context, the same way
`POST /site/data/preview` does, and renders it with `render_document` and the site settings a
visitor gets. The Studio shows the answer in a sandboxed frame, so the owner sees the site's own
styles (product links, cards, the header and footer) instead of the editor's canvas approximation.
Nothing is written and nothing becomes public.

The answer also names the product behind every product card it drew (`products`: the card's
node id to the product id its add-to-cart entry carries), so the on-page editor can open the
product's own sheet when the owner taps a card (ADR-017 D5, Phase 4).
"""
from __future__ import annotations

import re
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
    # The on-page editor's draft of this page, drawn before its autosave lands. It passes the
    # same check as a saved draft (check_bound_tree) and is written nowhere.
    tree: dict | None = None


async def shop_categories(db, ctx, theme):
    """The shop's categories for the storefront bar and footer, as the visitor route passes them."""
    from sqlalchemy import select
    from app.platform.site.models import SitePage
    from app.platform.site.render import storefront_of
    header = theme.get("header") if isinstance(theme, dict) and isinstance(theme.get("header"), dict) else {}
    own = [e for e in header.get("bar_links") or [] if isinstance(e, dict)]
    if storefront_of(theme) is None or "inventory" not in ctx.active_modules or (own and not any(
            str(e.get("href") or "").startswith("/category/c/") for e in own)):
        return None
    if await db.scalar(select(SitePage.id).where(SitePage.slug == "category", SitePage.status == "published")) is None:
        return None
    from app.activities.general.modules.inventory.storefront import cards as inventory_cards
    from app.framework.storefront_runtime import SourceUnavailable
    try:
        rows = await inventory_cards.site_categories(db, ctx)
    except SourceUnavailable:
        return None
    return inventory_cards.category_links(rows)


_EMBED = re.compile(r'(<div class="mz-embed" data-aspect="(\d+):(\d+)">)<iframe src="https://([^/"]+)[^>]*></iframe>')
_STILL = {"video": {"ar": "الفيديو بيظهر هنا لزوار موقعك", "en": "Your visitors see the video here"},
          "map": {"ar": "الخريطة بتظهر هنا لزوار موقعك", "en": "Your visitors see the map here"}}


def still_embeds(html: str, lang: str) -> str:
    """The Studio's frame runs no scripts, so a video in it draws the player's error and a map nothing: a box that
    says what visitors see there takes the place of each."""
    def box(m):
        words = _STILL["video" if "youtube" in m[4] else "map"][lang]
        return (f'{m[1]}<div style="display:grid;place-items:center;aspect-ratio:{m[2]}/{m[3]};padding:16px;text-align:center;'
                f'border:1px dashed currentColor;border-radius:12px;opacity:.7">{words}</div>')
    return _EMBED.sub(box, html)


def card_products(tree) -> dict[str, str]:
    """Each drawn product card's node id → the product it shows. The projection appends one
    add-to-cart entry to every card it fills (card_projection, collection_projection); its
    `product` is the consent-checked product id, so a card is known by the entry it holds."""
    out: dict[str, str] = {}

    def walk(node):
        if not isinstance(node, dict):
            return
        for child in node.get("children") or []:
            if isinstance(child, dict) and child.get("type") == "add_to_cart" and isinstance(node.get("id"), str):
                for copy in (child.get("content") or {}).values():
                    product = copy.get("product") if isinstance(copy, dict) else None
                    if isinstance(product, str) and product:
                        out[node["id"]] = product
                        break
            walk(child)

    walk(tree)
    return out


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
async def preview_page(data: PreviewIn, db: AsyncSession = Depends(get_db), _=Depends(require_perm("site.design"))):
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
    from app.platform.site.storefront.shop import category_card_photos

    if not await simple_studio_enabled(db):
        raise HTTPException(404, "غير متاح")
    page = await db.get(SitePage, data.page_id)
    if page is None or page.status == "archived":
        raise HTTPException(404, "الصفحة مش موجودة")
    draft = page.draft_tree is not None and page.draft_tree != page.published_tree
    tree = page.draft_tree if page.draft_tree is not None else page.published_tree
    if data.tree is not None:
        tree = data.tree
        draft = tree != page.published_tree
    out = {"status": page.status, "draft": draft, "html": "", "products": {}}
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
    from app.platform.site.simple.menu import preview_settings
    # The menu and page bottom as the owner left them in the Simple Studio (Phase 3 draft).
    theme = await preview_settings(db)
    from app.platform.site.module_pages import strips
    out["products"] = card_products(resolved)
    out["html"] = render_document(resolved, meta, theme if isinstance(theme, dict) else None, lang=lang,
                                  device=data.device, page_path=getattr(page, "slug", None),
                                  is_home=bool(getattr(page, "is_home", False)),
                                  module_strips=await strips(db, resolved, ctx),
                                  # A product page drawn with a sample product, as visitors get it.
                                  route_kind="p" if "p" in service.route_references(tree) and service.route_references(tree)["p"]
                                  and getattr(ctx, "route_item", None) else None,
                                  categories=await shop_categories(db, ctx, theme),
                                  category_photos=await category_card_photos(db, resolved, ctx))
    out["html"] = still_embeds(out["html"], lang)
    return out
