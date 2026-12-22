"""Stock rules the public shop shares with the POS.

The visitor cart used to accept any quantity and the checkout created the order
regardless: a shop could sell a product it never had and the stock movement
would push the balance negative without a word. The rule here is the one a
merchant expects: refuse a quantity above what is on hand, unless that product
is explicitly allowed to backorder.

`Product.stock_status` keeps its existing meaning: anything other than
"tracked" is not stock-counted and is always sellable. The backorder flag is
the product's own `allow_backorder` column, next to `stock_status`: it is a
property of the product that every shop has, so it cannot depend on which
activity variant a workspace runs (an `extra` key only exists where a variant
or the workspace declares that field).
"""
from sqlalchemy import case, func, select

from app.activities.general.modules.inventory.models.product import Product
from app.activities.general.modules.inventory.models.stock import IN_TYPES, StockMovement


def allows_backorder(flag) -> bool:
    """True when this product may be sold past zero on purpose."""
    return flag is True


def exceeds_available(available, requested: int, allow_backorder=False) -> bool:
    """True when a line of `requested` units cannot be served from `available`.

    `available` is None for a product that is not stock-counted, which can never
    be exceeded. A product with the backorder flag set can always be exceeded.
    """
    if available is None or allows_backorder(allow_backorder):
        return False
    return requested > max(int(available), 0)


async def stock_state(db, tenant_id, product_id):
    """(available, allow_backorder) for one product.

    `available` is None when the product is not tracked (always sellable),
    otherwise the movement balance the POS itself sells against.
    """
    row = (await db.execute(select(Product.stock_status, Product.allow_backorder).where(
        Product.tenant_id == tenant_id, Product.id == product_id))).first()
    if row is None:
        return 0, False
    tracked, backorder = row[0], row[1] is True
    if tracked != "tracked":
        return None, backorder
    balance = await db.scalar(select(func.coalesce(func.sum(case(
        (StockMovement.movement_type.in_(IN_TYPES), StockMovement.qty),
        else_=-StockMovement.qty)), 0)).where(
        StockMovement.tenant_id == tenant_id,
        StockMovement.product_id == product_id))
    return int(balance or 0), backorder
