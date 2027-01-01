"""The shop's records for the storefront blocks (ADR-020 P2-D3): the product card, the listing
with its filters and counts, the product page, rails and category tiles.

Every read goes through the same gates as the card readers in cards.py:
- the products the site shows are the catalogue selection (the one product gate);
- prices, photos, description and availability need their field-level choice;
- brand, specs, extra photos and the previous price need the v5 wording as well (a v4 row renders
  exactly as before);
- public reads need a wording that names public pages and linkage (v4 or v5).

The catalogue is bounded (200 products, provider.publication_ids), so a listing reads the whole
consented set once and filters, counts and pages it here: facet counts are counted after consent
and before paging, so a count is what the visitor can reach.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field, replace
from decimal import Decimal, InvalidOperation
from uuid import UUID

from sqlalchemy import select

from app.activities.general.modules.inventory.models.product import (
    AttributeDef,
    Brand,
    Category,
    Product,
    ProductAttribute,
    ProductImage,
    category_photo_owner,
)
from app.framework import fields as record_fields
from app.framework import rich_text
from app.framework.files import WorkspaceFile
from app.framework.hooks import workspace_activity
from app.framework.storefront_runtime import SourceUnavailable
from app.framework.storefront_values import media_value, price_value, product_name_for_language
from app.platform.settings.models import StoreSetting
from app.platform.tenancy.context import current_tenant_id

from . import cards
from .medicines import by_prescription, on_site

PER_PAGE = (12, 24)
SORTS = ("new", "price_asc", "price_desc", "name")
MAX_GALLERY = 12
_IMAGE_TYPES = ["image/png", "image/jpeg", "image/gif", "image/webp"]


@dataclass
class Consent:
    """What the owner agreed the site may show."""
    products: frozenset
    show_price: bool
    show_image: bool
    show_description: bool
    show_availability: bool
    currency: str | None
    rich: bool  # v5: brand, specs, every photo and the previous price


@dataclass
class ListingQuery:
    """The visitor's listing request (the GET form's fields), already bounded by `listing_query`."""
    q: str | None = None
    categories: list = field(default_factory=list)
    brands: list = field(default_factory=list)
    price_min: Decimal | None = None
    price_max: Decimal | None = None
    in_stock: bool = False
    sort: str = "new"
    page: int = 1
    # Brands and categories named by their readable address word (?brand=logitech), found by
    # `read_listing`; `slugs` is the word each chosen id is written with in the page's links.
    brand_keys: list = field(default_factory=list)
    category_keys: list = field(default_factory=list)
    slugs: dict = field(default_factory=dict)


def _ids(values, limit=12) -> list:
    out = []
    for v in values or []:
        try:
            u = UUID(str(v))
        except (TypeError, ValueError):
            continue
        if str(u) == str(v).lower() and u not in out:
            out.append(u)
    return out[:limit]


_NOT_WORD = re.compile(r"[^\w]+")


def facet_slug(name) -> str:
    """A brand's or category's word in a listing address: its name in lower case, words joined by
    "-" ("Logitech" → "logitech", "ماوس وكيبورد" → "ماوس-وكيبورد"). Read back by name, so nothing
    is stored; a name two records share is written with their ids instead (`_facet_slugs`)."""
    text = unicodedata.normalize("NFKC", str(name or "")).casefold()
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return _NOT_WORD.sub("-", text).strip("-_")[:64].strip("-_")


def _keys(values, limit=12) -> list:
    out = []
    for v in values or []:
        if not isinstance(v, str) or len(v) > 120:
            continue
        try:
            UUID(v)
            continue
        except ValueError:
            pass
        k = facet_slug(v)
        if k and k not in out:
            out.append(k)
    return out[:limit]


def _facet_slugs(named: dict) -> tuple[dict, dict]:
    """({id: the word its links use}, {word: ids it names}) for {id: [names, the first preferred]}.
    A word two records share names both when read but is never written: those keep their ids."""
    lookup: dict = {}
    for rid, names in named.items():
        for n in {facet_slug(x) for x in names if x}:
            if n:
                lookup.setdefault(n, []).append(rid)
    written = {}
    for rid, names in named.items():
        first = facet_slug(next((x for x in names if x), ""))
        written[str(rid)] = first if first and lookup.get(first) == [rid] else str(rid)
    return written, lookup


def _money_param(value) -> Decimal | None:
    if not isinstance(value, str) or not value.strip() or len(value) > 14:
        return None
    try:
        d = Decimal(value.strip().translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")))
    except InvalidOperation:
        return None
    return d if d.is_finite() and 0 <= d <= Decimal("9999999999") else None


def listing_query(params) -> ListingQuery:
    """The listing's query from the visitor's URL (`q`, `cat`, `brand`, `min`, `max`, `stock`, `sort`,
    `p`): anything malformed is dropped, never an error, so a shared link always opens. A brand or
    category is its readable word (?brand=logitech) or, in links shared before those, its id."""
    get = (lambda k: params.get(k)) if hasattr(params, "get") else (lambda k: None)
    many = (lambda k: params.getlist(k)) if hasattr(params, "getlist") else (lambda k: [get(k)] if get(k) else [])
    q = get("q")
    q = q.strip()[:80] if isinstance(q, str) and q.strip() else None
    sort = get("sort") if get("sort") in SORTS else "new"
    try:
        page = int(get("p") or 1)
    except (TypeError, ValueError):
        page = 1
    return ListingQuery(q=q, categories=_ids(many("cat")), brands=_ids(many("brand")),
                        price_min=_money_param(get("min")), price_max=_money_param(get("max")),
                        in_stock=get("stock") == "1", sort=sort, page=max(1, min(page, 10000)),
                        brand_keys=_keys(many("brand")), category_keys=_keys(many("cat")))


async def consent(db, context) -> Consent | None:
    """The owner's display choices, or None when the site may not show products to this audience."""
    if current_tenant_id.get() != context.tenant_id or "inventory" not in context.active_modules:
        raise SourceUnavailable("Website catalogue source unavailable.")
    raw = await db.scalar(select(StoreSetting.value).where(
        StoreSetting.tenant_id == context.tenant_id, StoreSetting.key == cards.SETTING_KEY))
    try:
        recorded = json.loads(raw).get("schema") if raw is not None else None
    except (TypeError, ValueError, AttributeError):
        raise SourceUnavailable("Invalid website card policy.") from None
    if recorded not in cards.LINKED:
        return None
    policy = cards.card_policy(raw, schema=recorded)
    catalogue = await cards._catalogue_products(db, context)
    return Consent(products=frozenset(catalogue), show_price=policy["show_price"], show_image=policy["show_image"],
                   show_description=policy["show_description"], show_availability=policy["show_availability"],
                   currency=policy["currency"], rich=recorded == cards.SCHEMA_V5)


async def _rows(db, context, c: Consent, ids=None) -> list:
    if not c.products:
        return []
    wanted = c.products if ids is None else c.products & set(ids)
    if not wanted:
        return []
    return list((await db.execute(select(
        Product.id, Product.name, Product.name_en, Product.retail_price, Product.compare_at_price, Product.image_url,
        Product.brand_id, Product.category_id, Product.created_at, Product.stock_status, Product.allow_backorder,
        Product.description, Product.description_en, Product.warranty, Product.warranty_en,
        Product.lead_days_min, Product.lead_days_max, Product.extra, by_prescription().label("by_prescription"),
    ).where(Product.tenant_id == context.tenant_id, on_site(), Product.id.in_(wanted)))).all())


async def _availability(db, context, rows) -> dict:
    """in_stock / on_order / out_of_stock: the shop's one rule (storefront.stock.availability)."""
    from .stock import availability_for
    return await availability_for(db, context.tenant_id, rows)


async def _images(db, context, c: Consent, rows) -> dict:
    """Each product's main picture as a media value, when photos are on and the file is the
    workspace's own upload for that product."""
    if not c.show_image:
        return {}
    urls = {r.id: r.image_url for r in rows if r.image_url}
    if not urls:
        return {}
    owned = set((await db.execute(select(WorkspaceFile.owner_id, WorkspaceFile.url).where(
        WorkspaceFile.tenant_id == context.tenant_id, WorkspaceFile.kind == "product_image",
        WorkspaceFile.owner_id.in_([str(k) for k in urls]), WorkspaceFile.content_type.in_(_IMAGE_TYPES)))).all())
    out = {}
    for pid, url in urls.items():
        if (str(pid), url) in owned:
            out[pid] = url
    return out


async def category_photos(db, context, ids: list[str]) -> dict[str, str]:
    """The photo the shop chose for each category itself, when the file is the workspace's own upload for it."""
    rows = (await db.execute(select(Category.id, Category.image_url).where(
        Category.tenant_id == context.tenant_id, Category.id.in_([UUID(i) for i in ids]), Category.image_url.is_not(None)))).all()
    if not rows:
        return {}
    owned = set((await db.execute(select(WorkspaceFile.owner_id, WorkspaceFile.url).where(
        WorkspaceFile.tenant_id == context.tenant_id, WorkspaceFile.kind == "product_image",
        WorkspaceFile.owner_id.in_([category_photo_owner(r.id) for r in rows]),
        WorkspaceFile.content_type.in_(_IMAGE_TYPES)))).all())
    return {str(r.id): r.image_url for r in rows if (category_photo_owner(r.id), r.image_url) in owned}


def with_product_photos(own: dict[str, str], rows, images: dict) -> dict[str, str]:
    """`own`, and for a category without a photo of its own the one of its first product that has one."""
    out = dict(own)
    for r in rows:
        if r.category_id and r.id in images:
            out.setdefault(str(r.category_id), images[r.id])
    return out


async def category_pictures(db, context, ids: list[str]) -> dict[str, str]:
    """What stands for each of these categories: its own photo, or its first shown product's that has one."""
    own = await category_photos(db, context, ids)
    c = await consent(db, context) if len(own) < len(set(ids)) else None
    if c is None:
        return own
    rows = _sort([r for r in await _rows(db, context, c) if str(r.category_id) in ids], "new", c)
    return with_product_photos(own, rows, await _images(db, context, c, rows))


async def extra_photo_shown(db, context, owner: str, url: str) -> bool:
    """Whether a product's page shows this extra photo now (its gallery, in `read_detail`)."""
    from app.activities.general.modules.inventory.services.catalog import image_owner

    c = await consent(db, context)
    if c is None or not (c.rich and c.show_image):
        return False
    products = await _rows(db, context, c, _ids([owner.partition("/")[0]], 1))
    if not products:
        return False
    pid = products[0].id
    found = (await db.execute(select(ProductImage.id).where(
        ProductImage.tenant_id == context.tenant_id, ProductImage.product_id == pid, ProductImage.image_url == url))).scalars()
    return any(image_owner(pid, i) == owner for i in found)


async def _brands(db, context, c: Consent, rows) -> dict:
    if not c.rich:
        return {}
    ids = {r.brand_id for r in rows if r.brand_id}
    if not ids:
        return {}
    return {b.id: b for b in (await db.execute(select(Brand).where(Brand.tenant_id == context.tenant_id,
                                                                     Brand.id.in_(ids)))).scalars().all()}


def _brand_name(brand, language) -> str | None:
    if brand is None:
        return None
    return product_name_for_language(brand.name, brand.name_en, language)


async def _spec_lines(db, context, c: Consent, ids, language) -> dict:
    """The card's specs line: the first three «على الكارت» specs a product has, «value unit»."""
    if not c.rich or not ids:
        return {}
    rows = (await db.execute(select(ProductAttribute.product_id, ProductAttribute.value, ProductAttribute.value_en,
                                    AttributeDef.unit, AttributeDef.position, AttributeDef.created_at)
                             .join(AttributeDef, AttributeDef.id == ProductAttribute.attribute_id)
                             .where(ProductAttribute.tenant_id == context.tenant_id, AttributeDef.on_card.is_(True),
                                    ProductAttribute.product_id.in_(ids))
                             .order_by(AttributeDef.position, AttributeDef.created_at))).all()
    out: dict = {}
    for r in rows:
        parts = out.setdefault(r.product_id, [])
        if len(parts) < 3:
            value = product_name_for_language(r.value, r.value_en, language)
            parts.append(f"{value} {r.unit}".strip() if r.unit and r.unit not in value else value)
    return {pid: " · ".join(parts)[:120] for pid, parts in out.items()}


async def _told_fields(db, c: Consent) -> list[dict]:
    """The product's choices the site tells a visitor (a field with "on_card" in its variant): whether it is new, used or
    refurbished. They come under the same consent as the specs."""
    if not c.rich:
        return []
    return [f for f in await record_fields.fields_for(db, "product", await workspace_activity(db))
            if f.get("on_card") and f["public"] and f["type"] == "choice"]


def _told(field: dict, extra, language) -> dict | None:
    """{"name", "value", "on_card"} of one such choice, in the page's language, when the shop filled it."""
    said = (extra or {}).get(field["key"])
    option = next((o for o in field.get("options") or [] if (o.get("value") if isinstance(o, dict) else o) == said), None)
    if said is None or option is None:
        return None
    if not isinstance(option, dict):
        option = {"label": str(option)}
    return {"name": product_name_for_language(field.get("label") or field["key"], field.get("label_en"), language),
            "value": product_name_for_language(option.get("label") or str(said), option.get("label_en"), language),
            "on_card": said in field["on_card"]}


def _money(c: Consent, amount):
    if not c.show_price or amount is None:
        return None
    return price_value(Decimal(str(amount)).quantize(Decimal("0.01")), c.currency)


async def _cards(db, context, c: Consent, rows) -> list[dict]:
    """The card fields for `rows`, in their order."""
    if not rows:
        return []
    ids = [r.id for r in rows]
    availability = await _availability(db, context, rows) if c.show_availability else {}
    images = await _images(db, context, c, rows)
    brands = await _brands(db, context, c, rows)
    specs = await _spec_lines(db, context, c, ids, context.language)
    told = await _told_fields(db, c)
    slugs = await cards._public_slugs(db, context, [str(i) for i in ids])
    out = []
    for r in rows:
        name = product_name_for_language(r.name, r.name_en, context.language)
        price = _money(c, r.retail_price)
        compare = None
        if c.rich and price is not None and r.compare_at_price is not None and Decimal(str(r.compare_at_price)) > Decimal(str(r.retail_price)):
            compare = _money(c, r.compare_at_price)
        said = [x for x in (_told(f, r.extra, context.language) for f in told) if x]
        out.append({"id": str(r.id), "slug": slugs.get(str(r.id)), "name": name,
                    "tag": next((x["value"] for x in said if x["on_card"]), None),
                    "brand": _brand_name(brands.get(r.brand_id), context.language),
                    "brand_id": str(r.brand_id) if r.brand_id and r.brand_id in brands else None,
                    "brand_slug": facet_slug(brands[r.brand_id].name_en or brands[r.brand_id].name)
                    if r.brand_id and r.brand_id in brands else None,
                    "specs": specs.get(r.id), "price": price, "compare_at": compare,
                    "ask_price": not r.retail_price or r.retail_price <= 0, "by_prescription": r.by_prescription,
                    "image": media_value(images[r.id], name, context.tenant_id) if r.id in images else None,
                    "availability": availability.get(r.id)})
    return out


def _sort(rows, sort, c: Consent):
    if sort == "name":
        return sorted(rows, key=lambda r: (r.name or "").casefold())
    if sort in ("price_asc", "price_desc") and c.show_price:
        priced = sorted((r for r in rows if r.retail_price), key=lambda r: (Decimal(str(r.retail_price)), str(r.id)),
                        reverse=sort == "price_desc")
        return priced + [r for r in rows if not r.retail_price]  # no price is not the cheapest
    return sorted(rows, key=lambda r: (r.created_at, str(r.id)), reverse=True)


def _matches(r, q: str) -> bool:
    needle = q.casefold()
    return needle in (r.name or "").casefold() or needle in (r.name_en or "").casefold()


async def shown_products(db, context) -> list:
    """Every product a visitor can reach, in the shop's order: what its page lists before any filter."""
    c = await consent(db, context)
    return _sort(await _rows(db, context, c), "new", c) if c else []


async def read_listing(db, context, query: ListingQuery, per_page: int = 12, scope_category: str | None = None) -> dict:
    """One page of the catalogue for the listing block, with its facets:
    {items, total, page, pages, facets: {brands, categories, price, out_of_stock}, applied}. `scope_category`: the
    category the page's address names (/category/c/<id>), refused unless it is published. `in_scope`: how many
    products there are before the visitor searches or filters."""
    if per_page not in PER_PAGE:
        raise SourceUnavailable("Unsupported listing page size.")
    c = await consent(db, context)
    empty = {"items": [], "total": 0, "page": 1, "pages": 1, "per_page": per_page,
             "facets": {"brands": [], "categories": [], "price": None, "out_of_stock": False}, "query": query, "scope": None, "in_scope": 0}
    if c is None:
        return empty
    rows = await _rows(db, context, c)
    scope = scope_photo = None
    if scope_category is not None:
        if not await cards.route_category_available(db, context, scope_category):
            return empty
        scope = UUID(scope_category)
        rows = [r for r in rows if r.category_id == scope]
        if rows:
            scope_photo = (await category_photos(db, context, [str(scope)])).get(str(scope))
    published = {x for x in await _published_categories(db, context)}
    # Every brand and published category the shop shows, for the words its links use (sf2 trial:
    # "?brand=4f0c…" read as noise; "?brand=logitech" reads as what it is).
    all_brands = await _brands(db, context, c, rows)
    cat_ids = {r.category_id for r in rows if r.category_id in published}
    all_cats = {x.id: x for x in (await db.execute(select(Category).where(
        Category.tenant_id == context.tenant_id, Category.id.in_(list(cat_ids))))).scalars().all()} if cat_ids else {}
    brand_words, brand_lookup = _facet_slugs({b.id: [b.name_en, b.name] for b in all_brands.values()})
    cat_words, cat_lookup = _facet_slugs({k.id: [k.name] for k in all_cats.values()})

    def chosen(ids, keys, lookup):
        out = list(ids)
        for k in keys:
            out += [x for x in lookup.get(k, []) if x not in out]
        return out

    query = replace(query, brands=chosen(query.brands, query.brand_keys, brand_lookup),
                    categories=chosen(query.categories, query.category_keys, cat_lookup),
                    slugs={**{("brand", k): v for k, v in brand_words.items()},
                           **{("cat", k): v for k, v in cat_words.items()}})
    in_scope = len(rows)
    if query.q:
        rows = [r for r in rows if _matches(r, query.q)]
    availability = await _availability(db, context, rows) if c.show_availability else {}
    price = (lambda r: Decimal(str(r.retail_price or 0)))

    def keep(r, *, skip: str | None = None) -> bool:
        if skip != "cat" and query.categories and r.category_id not in query.categories:
            return False
        if skip != "brand" and query.brands and c.rich and r.brand_id not in query.brands:
            return False
        if c.show_price and query.price_min is not None and price(r) < query.price_min:
            return False
        if c.show_price and query.price_max is not None and not 0 < price(r) <= query.price_max:
            return False
        if query.in_stock and c.show_availability and availability.get(r.id) == "out_of_stock":
            return False
        return True

    # Facets: each counted with every other filter applied, so a count is what choosing it gives.
    brand_counts: dict = {}
    if c.rich:
        for r in rows:
            if r.brand_id and keep(r, skip="brand"):
                brand_counts[r.brand_id] = brand_counts.get(r.brand_id, 0) + 1
    cat_counts: dict = {}
    if scope is None:
        for r in rows:
            if r.category_id and keep(r, skip="cat"):
                cat_counts[r.category_id] = cat_counts.get(r.category_id, 0) + 1
    cat_counts = {k: v for k, v in cat_counts.items() if k in published}
    brands = {b: all_brands[b] for b in brand_counts if b in all_brands}
    cats = {k: all_cats[k] for k in cat_counts if k in all_cats}
    prices = [price(r) for r in rows if price(r) > 0] if c.show_price else []
    kept = _sort([r for r in rows if keep(r)], query.sort, c)
    total = len(kept)
    pages = max(1, -(-total // per_page))
    number = min(query.page, pages)
    page_rows = kept[(number - 1) * per_page: number * per_page]
    return {
        "items": await _cards(db, context, c, page_rows), "total": total, "page": number, "pages": pages,
        "per_page": per_page, "query": query, "scope": str(scope) if scope else None, "in_scope": in_scope,
        "scope_name": await _category_name(db, context, scope) if scope else None,
        "scope_image": media_value(scope_photo, "", context.tenant_id) if scope_photo else None,
        "show_price": c.show_price, "show_availability": c.show_availability,
        "facets": {
            "brands": sorted(({"id": str(b), "slug": brand_words.get(str(b), str(b)),
                               "name": _brand_name(brands.get(b), context.language) or "", "count": n}
                              for b, n in brand_counts.items() if b in brands), key=lambda x: (-x["count"], x["name"])),
            "categories": sorted(({"id": str(k), "slug": cat_words.get(str(k), str(k)),
                                   "name": product_name_for_language(cats[k].name, cats[k].name_en, context.language), "count": n}
                                  for k, n in cat_counts.items() if k in cats),
                                 key=lambda x: (-x["count"], x["name"])),
            "price": {"min": str(min(prices)), "max": str(max(prices)), "currency": c.currency} if prices else None,
            "out_of_stock": any(availability.get(r.id) == "out_of_stock" for r in rows),
        },
    }


async def _published_categories(db, context) -> list:
    from app.activities.general.modules.inventory.storefront import provider
    raw = await db.scalar(select(StoreSetting.value).where(
        StoreSetting.tenant_id == context.tenant_id, StoreSetting.key == provider.SETTING_KEY))
    return list(provider.publication_ids(raw)["categories"])


async def read_detail(db, context, product_id: str, related: int = 4) -> dict | None:
    """The product page's record: the card fields, every photo, the specs, the description, its
    category (when published) and a few related products. None when the site may not show it."""
    c = await consent(db, context)
    try:
        pid = UUID(str(product_id))
    except (TypeError, ValueError):
        return None
    if c is None or pid not in c.products:
        return None
    rows = await _rows(db, context, c, [pid])
    if not rows:
        return None
    row = rows[0]
    card = (await _cards(db, context, c, rows))[0]
    gallery = [card["image"]] if card["image"] else []
    if c.rich and c.show_image:
        extras = (await db.execute(select(ProductImage.id, ProductImage.image_url).where(
            ProductImage.tenant_id == context.tenant_id, ProductImage.product_id == pid)
            .order_by(ProductImage.position, ProductImage.created_at).limit(MAX_GALLERY))).all()
        if extras:
            from app.activities.general.modules.inventory.services.catalog import image_owner
            owned = set((await db.execute(select(WorkspaceFile.owner_id, WorkspaceFile.url).where(
                WorkspaceFile.tenant_id == context.tenant_id, WorkspaceFile.kind == "product_image",
                WorkspaceFile.owner_id.in_([image_owner(pid, e.id) for e in extras]),
                WorkspaceFile.content_type.in_(_IMAGE_TYPES)))).all())
            for e in extras:
                if (image_owner(pid, e.id), e.image_url) in owned and len(gallery) < MAX_GALLERY:
                    gallery.append(media_value(e.image_url, card["name"], context.tenant_id))
    specs = [{"name": x["name"], "value": x["value"]}
             for x in (_told(f, row.extra, context.language) for f in await _told_fields(db, c)) if x]
    if c.rich:
        for r in (await db.execute(select(AttributeDef.name, AttributeDef.name_en, AttributeDef.unit,
                                          ProductAttribute.value, ProductAttribute.value_en)
                                   .join(ProductAttribute, ProductAttribute.attribute_id == AttributeDef.id)
                                   .where(ProductAttribute.tenant_id == context.tenant_id, ProductAttribute.product_id == pid)
                                   .order_by(AttributeDef.position, AttributeDef.created_at))).all():
            value = product_name_for_language(r.value, r.value_en, context.language)
            specs.append({"name": product_name_for_language(r.name, r.name_en, context.language),
                          "value": f"{value} {r.unit}".strip() if r.unit and r.unit not in value else value})
    category = None
    if row.category_id and row.category_id in set(await _published_categories(db, context)):
        name = await db.scalar(select(Category.name).where(Category.id == row.category_id))
        # The address word stays the Arabic name's, so links shared before keep working.
        category = {"id": str(row.category_id), "slug": facet_slug(name),
                    "name": await _category_name(db, context, row.category_id)}
    description, description_lang = _description(row, context.language) if c.show_description else (None, None)
    rel = []
    if related:
        pool = [r for r in await _rows(db, context, c) if r.id != pid]
        same = [r for r in pool if row.category_id and r.category_id == row.category_id]
        base = Decimal(str(row.retail_price or 0))
        same.sort(key=lambda r: (abs(Decimal(str(r.retail_price or 0)) - base), str(r.id)))
        rel = await _cards(db, context, c, same[:related])
    # The product's own warranty line (v152), over the shop's on its page; v5 consent like the specs.
    warranty = (product_name_for_language(row.warranty or row.warranty_en, row.warranty_en, context.language)
                if c.rich and (row.warranty or row.warranty_en) else None)
    # How long it takes to get ready when it is sold without stock (v160): the delivery box adds it
    # to each zone's days, or promises no day when it was never set. Read whether or not the shop
    # shows availability: the days are printed either way.
    from .stock import ON_ORDER, availability_for, lead_of
    lead = (lead_of(None, 1, row.lead_days_min, row.lead_days_max)
            if (await availability_for(db, context.tenant_id, [row]))[row.id] == ON_ORDER else None)
    return {**card, "gallery": gallery, "specs": specs, "description": description,
            "description_lang": description_lang, "category": category,
            "related": rel, "currency": c.currency, "warranty": warranty, "lead": lead}


async def _category_name(db, context, category_id) -> str | None:
    """A category's name in the page's language (E1-06): no English name shows the Arabic."""
    row = (await db.execute(select(Category.name, Category.name_en).where(
        Category.tenant_id == context.tenant_id, Category.id == category_id))).first()
    return product_name_for_language(row.name, row.name_en, context.language) if row else None


def _description(row, language: str) -> tuple[str | None, str | None]:
    """The description for a page and the language it is written in (E1-06, ADR-021 D11): the
    page's own, else the Arabic on an English page; an Arabic page never shows English-only text.
    Plain text or sanitized HTML (app/framework/rich_text.py)."""
    def has(value):
        return isinstance(value, str) and bool(rich_text.to_text(value))
    if language == "en" and has(row.description_en):
        return row.description_en, "en"
    if has(row.description):
        return row.description, "ar"
    return None, None


async def read_rail(db, context, source: str = "new", category: str | None = None, limit: int = 8) -> list[dict]:
    """A row of cards: the newest products, or a category's."""
    c = await consent(db, context)
    if c is None:
        return []
    rows = await _rows(db, context, c)
    if source == "category":
        cid = _ids([category], 1)
        if not cid or cid[0] not in set(await _published_categories(db, context)):
            return []
        rows = [r for r in rows if r.category_id == cid[0]]
    rows = sorted(rows, key=lambda r: (r.created_at, str(r.id)), reverse=True)[:max(1, min(limit, 12))]
    return await _cards(db, context, c, rows)


async def read_tiles(db, context, limit: int = 8) -> list[dict]:
    """The shop's published categories with how many products a visitor can reach in each."""
    c = await consent(db, context)
    if c is None:
        return []
    published = set(await _published_categories(db, context))
    counts: dict = {}
    rows = _sort(await _rows(db, context, c), "new", c)
    for r in rows:
        if r.category_id in published:
            counts[r.category_id] = counts.get(r.category_id, 0) + 1
    if not counts:
        return []
    cats = (await db.execute(select(Category.id, Category.name, Category.name_en).where(
        Category.tenant_id == context.tenant_id, Category.id.in_(list(counts)))
        .order_by(Category.code.nulls_last(), Category.created_at, Category.name))).all()
    cats = cats[:max(1, min(limit, 12))]
    photos = with_product_photos(await category_photos(db, context, [str(x.id) for x in cats]), rows, await _images(db, context, c, rows))
    return [{"id": str(x.id), "slug": facet_slug(x.name),
             "name": product_name_for_language(x.name, x.name_en, context.language), "count": counts[x.id],
             "image": media_value(photos[str(x.id)], "", context.tenant_id) if str(x.id) in photos else None}
            for x in cats]
