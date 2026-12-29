"""The shop's rows on a page built from sections (ADR-021 D19): its newest products, its products by category and its
categories with a photo. Read under the same consent as the shop page (`catalog.py`), so what the owner keeps off the
site, or hides on a card, isn't here either."""
from uuid import UUID

from sqlalchemy import select

from app.activities.general.modules.inventory.models.product import Category, category_photo_owner
from app.framework.files import WorkspaceFile
from app.framework.storefront_collections import CollectionProvider

from . import cards, catalog
from .stock import OUT_OF_STOCK

# allwirya.live's home: the first three categories with at least three products to buy, five of each.
CATEGORIES, PER_CATEGORY, FEWEST = 3, 5, 3


def _no_price(r) -> bool:
    return not r.retail_price or r.retail_price <= 0


async def _drawn(db, context, c, rows, category=None) -> list[dict]:
    """`rows` as cards. `offer`: what a visitor can do with one: put it in the cart, ask for the price nobody set
    (a product without one is never sold), or nothing while it is out of stock."""
    out = []
    for r, card in zip(rows, await catalog._cards(db, context, c, rows), strict=True):
        name, path = (category or {}).get(r.category_id, (None, None))
        offer = "none" if card["availability"] == OUT_OF_STOCK else "ask" if _no_price(r) else "add"
        out.append({"item_key": card["id"], "name": card["name"][:200], "price": None if _no_price(r) else card["price"],
                    "compare_at": card["compare_at"], "image": card["image"], "stock": card["availability"],
                    "offer": offer, "category": name, "category_path": path})
    return out


async def _newest_first(db, context, c) -> list:
    rows = await catalog._rows(db, context, c)
    return sorted(rows, key=lambda r: (r.created_at, str(r.id)), reverse=True)


async def _on_offer(db, context, c) -> list:
    """What the site shows and the shop has, or can order, the newest first."""
    rows = await _newest_first(db, context, c)
    states = await catalog._availability(db, context, rows)
    return [r for r in rows if states.get(r.id) != OUT_OF_STOCK]


def _by_category(rows) -> dict[str, list]:
    out = {}
    for r in rows:
        out.setdefault(str(r.category_id), []).append(r)
    return out


async def read_products(db, context, limit: int, only=None) -> list[dict]:
    """The newest products the shop has, or the chosen ones whatever their stock."""
    c = await catalog.consent(db, context)
    if c is None:
        return []
    if only is not None:
        return await _drawn(db, context, c, await catalog._rows(db, context, c, catalog._ids(sorted(only), 24)))
    return await _drawn(db, context, c, (await _on_offer(db, context, c))[:limit])


async def read_category_rows(db, context, limit: int) -> list[dict]:
    """The products of the first categories that have a few to show, each from its lowest price. A shop without such a
    category gets its newest products as one row."""
    c = await catalog.consent(db, context)
    if c is None:
        return []
    rows = await _on_offer(db, context, c)
    of = _by_category(sorted(rows, key=lambda r: (_no_price(r), r.retail_price or 0)) if c.show_price else rows)
    chosen = [x for x in await cards.site_categories(db, context, 24) if len(of.get(x["id"], ())) >= FEWEST][:CATEGORIES]
    if not chosen:
        return await _drawn(db, context, c, rows[:PER_CATEGORY])
    addresses = await cards.category_addresses(db, context)
    category = {of[x["id"]][0].category_id: (_name(x, context), addresses.path(x["id"])) for x in chosen}
    return await _drawn(db, context, c, [r for x in chosen for r in of[x["id"]][:PER_CATEGORY]][:limit], category)


async def read_category_photos(db, context, limit: int, only=None) -> list[dict]:
    """The categories a visitor can browse, each with how many products it holds and its own photo, or the photo of its
    newest product that has one."""
    c = await catalog.consent(db, context)
    if c is None:
        return []
    categories = [x for x in await cards.site_categories(db, context, 24) if only is None or x["id"] in only][:limit]
    rows = await _newest_first(db, context, c)
    of = _by_category(rows)
    images = await catalog._images(db, context, c, rows)
    own = await _own_photos(db, context, [x["id"] for x in categories])
    out = []
    for x in categories:
        found, name = of.get(x["id"], []), _name(x, context)
        photo = own.get(x["id"]) or next((images[r.id] for r in found if r.id in images), None)
        out.append({"item_key": x["id"], "name": name, "count": str(len(found)),
                    "image": catalog.media_value(photo, name, context.tenant_id) if photo else None})
    return out


async def _own_photos(db, context, ids: list[str]) -> dict[str, str]:
    """The photo the shop chose for each category itself, when the file is the workspace's own upload for it."""
    rows = (await db.execute(select(Category.id, Category.image_url).where(
        Category.tenant_id == context.tenant_id, Category.id.in_([UUID(i) for i in ids]), Category.image_url.is_not(None)))).all()
    if not rows:
        return {}
    owned = set((await db.execute(select(WorkspaceFile.owner_id, WorkspaceFile.url).where(
        WorkspaceFile.tenant_id == context.tenant_id, WorkspaceFile.kind == "product_image",
        WorkspaceFile.owner_id.in_([category_photo_owner(r.id) for r in rows]),
        WorkspaceFile.content_type.in_(catalog._IMAGE_TYPES)))).all())
    return {str(r.id): r.image_url for r in rows if (category_photo_owner(r.id), r.image_url) in owned}


async def category_photo_shown(db, context, owner: str, url: str) -> bool:
    """Whether the site shows this photo now: it is the category's own, and a visitor can browse the category."""
    for x in await cards.site_categories(db, context, None):
        if category_photo_owner(x["id"]) == owner:
            return (await _own_photos(db, context, [x["id"]])).get(x["id"]) == url
    return False


def _name(category: dict, context) -> str:
    return catalog.product_name_for_language(category["name"], category["name_en"], context.language)


def _text(most: int, nullable: bool = False) -> dict:
    return {"type": "text", "semantic": "plain_text", "nullable": nullable, "max_length": most}


_MONEY = {"type": "money", "semantic": "display_money", "nullable": True}
_IMAGE = {"type": "media", "semantic": "display_media", "nullable": True}
_CARD = {"name": _text(200), "price": _MONEY, "compare_at": _MONEY, "image": _IMAGE, "stock": _text(16, True),
         "offer": _text(8), "category": _text(80, True), "category_path": _text(200, True)}


def _contract(source: str, fields: dict) -> dict:
    return {"schema": "mizan.collection.experimental.v0", "module": "inventory", "source": source, "key": "item_key",
            "fields": fields, "max_items": 24}


def row_providers(db) -> tuple[CollectionProvider, ...]:
    async def products(context, limit):
        return await read_products(db, context, limit)

    async def chosen(context, keys):
        return await read_products(db, context, len(keys), frozenset(keys))

    async def by_category(context, limit):
        return await read_category_rows(db, context, limit)

    async def photos(context, limit):
        return await read_category_photos(db, context, limit)

    async def chosen_photos(context, keys):
        return await read_category_photos(db, context, len(keys), frozenset(keys))

    return (CollectionProvider(_contract("shop_products", _CARD), products, pick=chosen),
            CollectionProvider(_contract("category_rows", _CARD), by_category),
            CollectionProvider(_contract("category_photos", {"name": _text(200), "count": _text(8), "image": _IMAGE}),
                               photos, pick=chosen_photos))
