"""A site order's names in a page's or a screen's language (E1-06): its lines' products and its zone.

The order keeps both names as they were when it was placed: product_name/product_name_en on each
line, zone_name/zone_name_en on the order. An order placed before the line kept its English (or
when the product or zone had none yet) has no English to show; an English page or screen then takes
the product's or the zone's English name as it is today, and else the name the order kept.
A page picks between the two with storefront_values.product_name_for_language; the ERP's screens
get both and pick by their own language.
"""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


async def english_today(db: AsyncSession, orders) -> tuple[dict, dict]:
    """The current English names ({product_id: name_en}, {zone_id: name_en}) of the products and
    zones these orders kept no English for. Two reads at most, none when nothing is missing."""
    from app.activities.general.modules.inventory.models.product import Product
    from app.platform.site.models import SiteDeliveryZone
    products: set[uuid.UUID] = set()
    zones: set[uuid.UUID] = set()
    for o in orders:
        if getattr(o, "zone_id", None) and not _has(getattr(o, "zone_name_en", None)):
            zones.add(o.zone_id)
        for item in getattr(o, "items", None) or []:
            if item.product_id and not _has(getattr(item, "product_name_en", None)):
                products.add(item.product_id)
    product_names = dict((await db.execute(select(Product.id, Product.name_en).where(
        Product.id.in_(products), Product.name_en.is_not(None)))).all()) if products else {}
    zone_names = dict((await db.execute(select(SiteDeliveryZone.id, SiteDeliveryZone.name_en).where(
        SiteDeliveryZone.id.in_(zones), SiteDeliveryZone.name_en.is_not(None)))).all()) if zones else {}
    return ({k: v for k, v in product_names.items() if _has(v)}, {k: v for k, v in zone_names.items() if _has(v)})


def line_english(item, today: dict) -> str | None:
    """The line's English name: the one the order kept, else the product's today, else none."""
    own = getattr(item, "product_name_en", None)
    return own if _has(own) else today.get(getattr(item, "product_id", None))


def zone_english(order, today: dict) -> str | None:
    """The order's zone's English name: the one the order kept, else the zone's today, else none."""
    own = getattr(order, "zone_name_en", None)
    return own if _has(own) else today.get(getattr(order, "zone_id", None))


def _has(value) -> bool:
    return isinstance(value, str) and bool(value.strip())
