"""The shop's blocks get their records here, before rendering (ADR-020 P2-D3).

`resolve_shop` walks a page tree for product_listing, product_detail, product_rail and
category_tiles, reads each block's records through inventory's consent-checked catalogue reader
(inventory/storefront/catalog.py) and returns what render_document(shop=...) draws:

    {"blocks": {node_id: records}, "product_page": bool, "delivery": {...} | None,
     "wished": [product ids], "account_href": str | None}

A block whose read fails, or a page without Inventory, gets no records, and the renderer draws
nothing for it on the public site. The Studio canvas and exports pass no `shop` at all and get the
inert sample.
"""
from __future__ import annotations

import logging
import re
from decimal import Decimal

from app.framework.storefront_runtime import SourceUnavailable

SHOP_BLOCKS = ("product_listing", "product_detail", "product_rail", "category_tiles")
MAX_SHOP_BLOCKS = 6
logger = logging.getLogger(__name__)


def shop_nodes(tree) -> list[dict]:
    out: list[dict] = []

    def visit(node):
        if not isinstance(node, dict):
            return
        if node.get("type") in SHOP_BLOCKS and isinstance(node.get("id"), str):
            out.append(node)
        for child in node.get("children") or []:
            visit(child)

    visit(tree)
    return out


def has_shop_block(tree) -> bool:
    return bool(shop_nodes(tree))


CATEGORY_PAGE = re.compile(r"/category/c/([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})")


def _category_of(card) -> str | None:
    """The category a card of «تسوّق بالفئة» leads to (simple/sections.py): a name over one button to its page."""
    kids = card.get("children") if isinstance(card, dict) and card.get("type") == "column" else None
    if [k.get("type") for k in kids or [] if isinstance(k, dict)] != ["heading", "button"]:
        return None
    if _setting(card, "background") != "card" or not isinstance(card.get("id"), str):
        return None
    found = {m[1] for c in (kids[1].get("content") or {}).values() if isinstance(c, dict)
             if (m := CATEGORY_PAGE.fullmatch(c.get("href") or ""))}
    return found.pop() if len(found) == 1 else None


def category_row(node) -> dict | None:
    """{card id: category id} when this node is a row of such cards and nothing else."""
    kids = node.get("children") or []
    if node.get("type") != "columns" or not kids:
        return None
    of = {k["id"]: cid for k in kids if (cid := _category_of(k))}
    return of if len(of) == len(kids) else None


def category_rows(tree) -> list[dict]:
    """Every row of such cards on the page."""
    out, stack = [], [tree]
    while stack:
        node = stack.pop()
        if not isinstance(node, dict):
            continue
        of = category_row(node)
        if of:
            out.append(of)
        else:
            stack.extend(node.get("children") or [])
    return out


async def category_card_photos(db, tree, context) -> dict:
    """The photo each card of «تسوّق بالفئة» draws over its name: {card id: photo or None}. A row where no category has
    a photo isn't in it and stays as it was; in the others a card without one gets a plate of the same size."""
    rows = category_rows(tree)
    if not rows or "inventory" not in context.active_modules:
        return {}
    from app.activities.general.modules.inventory.storefront import cards, catalog

    wanted = {cid for of in rows for cid in of.values()}
    try:
        shown = [x["id"] for x in await cards.site_categories(db, context, None) if x["id"] in wanted]
        photos = await catalog.category_photos(db, context, shown) if shown else {}
    except SourceUnavailable as exc:
        logger.warning("category photos unavailable: %s", exc)
        return {}
    return {card: catalog.media_value(photos[cid], "", context.tenant_id) if cid in photos else None
            for of in rows if any(cid in photos for cid in of.values()) for card, cid in of.items()}


def _setting(node: dict, key: str, default=None):
    desktop = ((node.get("settings") or {}).get("desktop") or {})
    value = desktop.get(key, default)
    return default if value is None else value


async def delivery_summary(db) -> dict | None:
    """What the product page's delivery box says: how many zones, the lowest fee and pickup."""
    from app.platform.site import delivery
    try:
        options = await delivery.checkout_options(db)
    except Exception:  # the box is a courtesy; a page never fails on it
        logger.warning("delivery summary unavailable", exc_info=True)
        return None
    if options is None:
        return None
    fees = [Decimal(z["fee"]) for z in options["zones"]]
    pickup = options.get("pickup") or None
    return {"zones": len(options["zones"]), "from": str(min(fees)) if fees else None,
            "free": any(z.get("free_above") is not None for z in options["zones"]),
            # Each zone as the box lists it: its name in both languages, fee, free-above and days,
            # with the calendar its dates are counted on.
            "list": [{k: z.get(k) for k in ("name", "name_en", "fee", "free_above", "days_min", "days_max", "calendar")}
                     for z in options["zones"]],
            "pickup": bool(pickup), "pickup_show_ready": (pickup or {}).get("show_ready") is not False,
            "pickup_address": (pickup or {}).get("address"), "pickup_address_en": (pickup or {}).get("address_en")}


async def promises_summary(db) -> dict | None:
    """The shop's warranty and returns lines for the product page, or None (a courtesy, like the
    delivery box: a page never fails on it)."""
    from app.platform.site import delivery
    try:
        return await delivery.promises(db)
    except Exception:
        logger.warning("shop promises unavailable", exc_info=True)
        return None


async def resolve_shop(db, tree, context, params=None, *, route_kind: str | None = None,
                       wished=(), account_href: str | None = None, shop_path: str | None = None,
                       category_path: str | None = None, policies_href: str | None = None) -> dict | None:
    """The records every shop block on `tree` draws, or None when the tree has none."""
    nodes = shop_nodes(tree)
    if not nodes:
        return None
    from app.activities.general.modules.inventory.storefront import catalog
    from .card_runtime import product_page_published

    blocks: dict = {}
    route_title = route_image = None
    if "inventory" in context.active_modules:
        for node in nodes[:MAX_SHOP_BLOCKS]:
            kind = node["type"]
            try:
                if kind == "product_listing":
                    per_page = int(_setting(node, "per_page", "12")) if str(_setting(node, "per_page", "12")) in ("12", "24") else 12
                    query = catalog.listing_query(params or {})
                    if not (params and params.get("sort") in catalog.SORTS):
                        default_sort = _setting(node, "sort", "new")
                        query.sort = default_sort if default_sort in catalog.SORTS else "new"
                    scope = None
                    if _setting(node, "scope") == "route":
                        if route_kind != "c" or not context.route_item:
                            continue
                        scope = context.route_item
                    blocks[node["id"]] = await catalog.read_listing(db, context, query, per_page=per_page,
                                                                    scope_category=scope)
                    if blocks[node["id"]].get("scope_name"):
                        route_title, route_image = blocks[node["id"]]["scope_name"], blocks[node["id"]].get("scope_image")
                elif kind == "product_detail":
                    if route_kind == "p" and context.route_item:
                        related = 4 if _setting(node, "related", True) is not False else 0
                        record = await catalog.read_detail(db, context, context.route_item, related=related)
                        if record is not None:
                            blocks[node["id"]] = record
                elif kind == "product_rail":
                    limit = _setting(node, "limit", 8)
                    limit = limit if isinstance(limit, int) and not isinstance(limit, bool) else 8
                    blocks[node["id"]] = {"items": await catalog.read_rail(
                        db, context, "category" if _setting(node, "source") == "category" else "new",
                        _setting(node, "category"), limit)}
                elif kind == "category_tiles":
                    limit = _setting(node, "limit", 8)
                    limit = limit if isinstance(limit, int) and not isinstance(limit, bool) else 8
                    blocks[node["id"]] = {"items": await catalog.read_tiles(db, context, limit)}
            except SourceUnavailable as exc:
                logger.warning("shop block %s unavailable: %s", kind, exc)
    details = any(n["type"] == "product_detail" for n in nodes)
    return {"blocks": blocks,
            "product_page": await product_page_published(db, context),
            "delivery": await delivery_summary(db) if details and blocks else None,
            "promises": await promises_summary(db) if details and blocks else None,
            "policies_href": policies_href,
            "wished": [str(w) for w in wished or ()],
            "route_title": route_title, "route_image": route_image,
            "account_href": account_href, "shop_path": shop_path, "category_path": category_path}


# ---- the Studio canvas (ADR-020 P2-D7) ----------------------------------------------------
# The canvas draws the shop's blocks from this server render, so there is no second copy of
# their markup to drift. Signed-in preview: the owner's own records (a real product for the
# product page, a real category for a category listing), inert forms, no visitor state.

from fastapi import APIRouter, Depends, HTTPException  # noqa: E402
from pydantic import BaseModel, ConfigDict  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: E402

from app.db.base import get_db  # noqa: E402
from app.dependencies import require_perm  # noqa: E402

router = APIRouter(prefix="/site/storefront", tags=["Site storefront"])
PREVIEW_TYPES = SHOP_BLOCKS + ("shop_hero",)


class BlockPreviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    node: dict
    language: str = "ar"
    device: str = "desktop"


@router.post("/block-preview")
async def block_preview(data: BlockPreviewIn, db: AsyncSession = Depends(get_db), _=Depends(require_perm("site.design"))):
    from dataclasses import replace

    from app.framework.manifest import PAGE_LANGUAGE, page_problems
    from app.platform.site import render
    from .router import context
    node = data.node
    if node.get("type") not in PREVIEW_TYPES or data.device not in ("desktop", "tablet", "mobile"):
        raise HTTPException(422, "Unsupported block preview.")
    if not isinstance(data.language, str) or not PAGE_LANGUAGE.fullmatch(data.language):
        raise HTTPException(422, "Unsupported preview language.")
    tree = {"id": "n_prevroot", "type": "section", "settings": {}, "content": {}, "children": [
        {"id": "n_prevcols", "type": "columns", "settings": {}, "content": {}, "children": [
            {"id": "n_prevcol1", "type": "column", "settings": {}, "content": {}, "children": [node]}]}]}
    if page_problems(tree, ("en", "ar")):
        raise HTTPException(422, "Invalid block.")
    ctx = await context(db, data.language)
    shop = None
    route_kind = None
    if node["type"] in SHOP_BLOCKS:
        from app.activities.general.modules.inventory.storefront import cards as inventory_cards
        try:
            if node["type"] == "product_detail":
                keys = await inventory_cards.probe_route_items(db, ctx) if "inventory" in ctx.active_modules else []
                if keys:
                    ctx, route_kind = replace(ctx, route_item=keys[0]), "p"
            elif node["type"] == "product_listing" and _setting(node, "scope") == "route":
                keys = await inventory_cards.probe_route_categories(db, ctx) if "inventory" in ctx.active_modules else []
                if keys:
                    ctx, route_kind = replace(ctx, route_item=keys[0]), "c"
            shop = await resolve_shop(db, tree, ctx, {}, route_kind=route_kind)
        except SourceUnavailable:
            shop = None
        # Nothing to show yet (no consent, no products): the inert sample, so the owner sees the block.
        if shop is not None and not (shop.get("blocks") or {}).get(node.get("id")):
            shop = None
        elif shop is not None:
            shop["preview"] = True
    token = render._PAGE_CTX.set({"lang": data.language, "storefront": True, **(
        render._shop_page_ctx(shop, None, "", None, None, data.language, None, None, None) if shop else {})})
    try:
        html = render._render_node(node, data.language, data.device)
    finally:
        render._PAGE_CTX.reset(token)
    return {"html": html, "sample": shop is None}
