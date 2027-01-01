"""A product that is also sold by a smaller unit («العلبة فيها 3 شرايط», a carton of 24 pieces).

`products.unit` stays what it was: the box. `products.per_unit` says how many of `small_unit` a box holds, and with it the
product's stock is kept in the small unit, in whole numbers: balances, movements, batches, counts, transfers. A line with money
on it (an invoice's, a purchase's) keeps the quantity as it was written, and is `small` when that is in the small unit; with
no mark it is in boxes. Without `per_unit` nothing here changes a number.

A quantity becomes the stock's once, where it enters: `Units.stock`. For such a product apply_movement takes nothing else, so
a place that forgot stops there instead of moving boxes as if they were strips. A number stock itself wrote (a movement's, a
batch's, a transfer line's) is passed on as `InStock(number)`.
"""
from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BusinessError, ConflictError
from app.platform.tenancy.context import bound_tenant_id

_CENT = Decimal("0.01")
# The columns a price needs, for whoever reads its products by SQL.
PRICED = "retail_price, wholesale_price, per_unit, small_price"


class InStock(Decimal):
    """A quantity in the unit the product's stock is kept in. `units`: what it was worked out by, when it was typed; `box`: it
    is whole boxes, of so many each."""
    units: Units | None = None
    box: int | None = None

    def __new__(cls, value, units: Units | None = None, box: int | None = None):
        qty = super().__new__(cls, str(value))
        qty.units, qty.box = units, box
        return qty


@dataclass(frozen=True)
class Units:
    name: str
    unit: str
    small_unit: str | None
    per_unit: int | None
    service: bool = False

    def stock(self, qty, small: bool = False, *, nearest: bool = False) -> InStock:
        """`qty` as it was written, in the stock's unit. Part of a strip is refused, or, for goods that are gone already
        (`nearest`), made the nearest whole one."""
        qty = Decimal(str(qty))
        if not self.per_unit:
            if small:
                raise not_small(self.name)
            return InStock(qty, self)
        kept = qty if small else qty * self.per_unit
        whole = kept.to_integral_value(ROUND_HALF_UP)
        if kept != whole or not small and qty != qty.to_integral_value():
            if not nearest:
                raise BusinessError(f"«{self.name}» بيتباع بال{self.unit} أو بال{self.small_unit}، من غير كسور. عدّل الكمية.")
            return InStock(max(whole, Decimal(1)) if qty > 0 else whole, self)
        return InStock(whole, self, None if small else self.per_unit)


def not_small(name: str) -> BusinessError:
    return BusinessError(f"«{name}» مش بيتباع بوحدة أصغر. حدّث الصفحة وجرّب تاني.")


def moves(product_id, name: str, per_unit: int | None, qty) -> None:
    """Refuses to move `qty` of a product whose stock is in its small unit when nobody turned it into that, or did by a number
    that has changed since."""
    if isinstance(qty, InStock):
        if qty.units is not None and qty.units.per_unit != per_unit:
            raise ConflictError(f"«{name}» اتغيّرت وحدة بيعه دلوقتي. جرّب تاني.")
    elif per_unit:
        raise TypeError(f"{qty} of product {product_id} was never turned into the unit its stock is kept in")


async def units_of(db: AsyncSession, product_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, Units]:
    """What a box of each product holds. Should it change before the stock moves, apply_movement says to try again."""
    return {r.id: Units(r.name, r.unit, r.small_unit, r.per_unit, r.kind == "service") for r in (await db.execute(text(
        "SELECT id, name, unit, small_unit, per_unit, kind FROM products WHERE tenant_id = :t AND id = ANY(:ids)"),
        {"t": bound_tenant_id(), "ids": list(set(product_ids))})).all()}


async def in_stock(db: AsyncSession, product_id: uuid.UUID, qty, small: bool = False) -> InStock:
    """`Units.stock` for one product."""
    units = (await units_of(db, [product_id])).get(product_id)
    return units.stock(qty, small) if units else InStock(qty)


def prices(product, small: bool = False) -> tuple[Decimal, Decimal]:
    """(retail, wholesale) of a product, or of its small unit: a box's price shared out to the piastre, unless the shop typed
    the small unit's own retail price. The one place that works it out: the price check, the till and its offline copy ask here."""
    retail, wholesale = Decimal(str(product.retail_price or 0)), Decimal(str(product.wholesale_price or 0))
    if not small:
        return retail, wholesale
    if not product.per_unit:
        raise not_small(product.name)
    own = product.small_price
    share = [(p / product.per_unit).quantize(_CENT, ROUND_HALF_UP) for p in (retail, wholesale)]
    return (Decimal(str(own)) if own is not None else share[0]), share[1]
