"""The item a service of the shop is sold as. The service is the record («الخدمات», helpdesk's) and its item, a product of
kind service, follows it: the till, an invoice and a repair know one thing by one name and one price.

- A service saved with a price makes its item. One priced after a look, free, in another currency or stopped has none on
  sale: an item it had is stopped, and comes back with its price.
- What follows the service (`FOLLOWS`) changes there only. The rest of the product (category, VAT, barcode) is the shop's.
- A product of kind service that may be the same thing written twice is never joined by itself: the item waits until a
  person says so or says they are two (helpdesk asks, on «الخدمات»).
"""
from __future__ import annotations

import uuid
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models.product import Product
from app.activities.general.modules.inventory.schemas.product import PRICE_MAX, ProductCreate
from app.activities.general.modules.inventory.services import stock
from app.platform.audit.service import changed
from app.platform.audit.service import log as audit_log
from app.platform.imports.values import normalize_header
from app.platform.tenancy.context import bound_tenant_id

FOLLOWS = ("name", "name_en", "retail_price", "kind", "is_active")
CHANGES_THERE = "«{name}» خدمة، واسمها وسعرها وإيقافها من صفحة «الخدمات»."
TOO_MUCH = "السعر ده أكبر من اللي ينفع تتباع بيه الخدمة. راجع الرقم."
NOT_THAT_ONE = "الصنف اللي اخترته اتغيّر. حدّث الصفحة واختار تاني."


def refuse_changed(p: Product, sent: dict) -> None:
    """Somebody changing on the product what its service says. The same values sent along with the rest are no change."""
    if p.offering_id is not None and any(k in sent and sent[k] != getattr(p, k) for k in FOLLOWS):
        raise HTTPException(409, CHANGES_THERE.format(name=p.name))


def _words(name: str | None) -> frozenset[str]:
    return frozenset(w[2:] if w.startswith("ال") and len(w) > 4 else w for w in normalize_header(name).split())


def alike(one: tuple[str | None, str | None], other: tuple[str | None, str | None]) -> bool:
    """Whether two names (Arabic, English) may be one service: every word of the shorter is in the longer."""
    return any(a and b and (a <= b or b <= a) for x in one for y in other for a, b in [(_words(x), _words(y))])


async def _unfollowing(db: AsyncSession) -> list[Product]:
    return list((await db.execute(select(Product).where(
        Product.tenant_id == bound_tenant_id(), Product.kind == stock.SERVICE, Product.is_active, Product.offering_id.is_(None))
        .order_by(Product.name, Product.id))).scalars())


async def items_of(db: AsyncSession, *, services: list[tuple[uuid.UUID, str, str | None]]) -> dict[uuid.UUID, dict]:
    """For each service (id, name, English name): whether it has its item, and if not the products that may be it already."""
    have = set((await db.execute(select(Product.offering_id).where(
        Product.tenant_id == bound_tenant_id(), Product.offering_id.in_([s for s, *_ in services])))).scalars())
    loose = await _unfollowing(db) if len(have) < len(services) else []
    return {sid: {"has": sid in have, "alike": [] if sid in have else [
        {"id": p.id, "name": p.name, "name_en": p.name_en, "price": p.retail_price} for p in loose if alike((name, name_en), (p.name, p.name_en))]}
        for sid, name, name_en in services}


async def on_service_saved(db: AsyncSession, *, offering_id: uuid.UUID, name: str, name_en: str | None, price: Decimal | None,
                           price_from: bool, user, answered: bool = False, same_as: uuid.UUID | None = None) -> None:
    """`price` None: it isn't on sale. `answered`: a person said which product is this service (`same_as`), or that none is."""
    from app.activities.general.modules.inventory.services import products

    if price is not None and price > PRICE_MAX:
        raise HTTPException(422, TOO_MUCH)
    tid = bound_tenant_id()
    item = await db.scalar(select(Product).where(Product.tenant_id == tid, Product.offering_id == offering_id).with_for_update())
    if item is None:
        if price is None:
            return
        if same_as is not None:
            item = await db.scalar(select(Product).where(
                Product.tenant_id == tid, Product.id == same_as, Product.kind == stock.SERVICE, Product.is_active,
                Product.offering_id.is_(None)).with_for_update())
            if item is None:
                raise HTTPException(409, NOT_THAT_ONE)
            item.offering_id = offering_id
        elif not answered and any(alike((name, name_en), (p.name, p.name_en)) for p in await _unfollowing(db)):
            return
        else:
            item = await products.add_product(db, ProductCreate(name=name, name_en=name_en or None, unit="خدمة", kind=stock.SERVICE, retail_price=price),
                                     user, by_itself=True)
            item.offering_id, item.price_from = offering_id, price_from
            await db.flush()
            return
    now = {"name": name, "name_en": name_en or None, "is_active": price is not None}
    if price is not None:
        now["retail_price"], item.price_from = price, price_from
        if item.barcode and not item.is_active:
            await products.ensure_barcode_free(db, item.barcode, item.id)
    changes, named = changed({k: getattr(item, k) for k in now}, now), item.name
    for key, value in now.items():
        setattr(item, key, value)
    await db.flush()
    if changes:
        await audit_log(db, "product", "update", user.id, user.full_name, item.id, {"product": named, **changes}, "تعديل المنتج (من صفحة الخدمات)")
        from app.platform.community.events import publish

        await publish(db, "product.updated", {"id": str(item.id), "code": item.code, "name": item.name,
                                              "retail_price": str(item.retail_price), "is_active": item.is_active})
