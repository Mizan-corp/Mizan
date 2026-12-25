"""The signed-in visitor's wishlist (storefront accounts, design D9).

A wishlist row is a product reference and nothing more: it never affects price,
stock or checkout. What the visitor sees is filtered through the same
consent-checked reader the cart and the public product page use, so a product
that stops being exposable on this site disappears from the list while its row
stays put, and comes back if the product is exposable again.

The caller holds the tenant binding, and every read and write here filters on that
merchant's workspace itself (row-level security is a second wall, not the only one).
"""
from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.storefront import cards as inventory_cards
from app.framework.activation import get_active_modules
from app.framework.storefront_runtime import SourceContext, SourceUnavailable

WISHLIST_LIMIT = 50


async def exposable_name(db: AsyncSession, tenant_id, product_id, lang: str = "en") -> str | None:
    """The product's name when it is exposable on this site right now, else None.

    Unavailable and unconsented look identical, exactly as they do on the public
    product route and in the cart: nothing here tells a visitor a product exists
    but is not offered."""
    ctx = SourceContext(tenant_id, lang, frozenset(await get_active_modules(db)),
                        audience="public", route_item=str(product_id))
    try:
        item = await inventory_cards.read_route_item(db, ctx, str(product_id), ("name",))
    except (SourceUnavailable, ValueError):
        return None
    if not isinstance(item, dict) or not isinstance(item.get("name"), str):
        return None
    return item["name"]


async def read_wishlist(db: AsyncSession, tenant_id, customer_id, lang: str = "en") -> list[dict]:
    """The visitor's wished products that are exposable right now, newest first."""
    rows = (await db.execute(text(
        "SELECT product_id FROM site_customer_wishlist_items"
        " WHERE tenant_id = :t AND customer_id = :c ORDER BY created_at DESC NULLS LAST, id"
    ), {"t": tenant_id, "c": customer_id})).all()
    items: list[dict] = []
    for row in rows:
        name = await exposable_name(db, tenant_id, row.product_id, lang)
        if name is None:
            continue
        items.append({"product_id": str(row.product_id), "name": name})
        if len(items) >= WISHLIST_LIMIT:
            break
    return items
