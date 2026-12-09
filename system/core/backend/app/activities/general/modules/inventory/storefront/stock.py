"""Stock rules the public shop shares with the POS.

The visitor cart used to accept any quantity and the checkout created the order
regardless: a shop could sell a product it never had and the stock movement
would push the balance negative without a word. The rule here is the one a
merchant expects: refuse a quantity above what is on hand, unless that product
is explicitly allowed to backorder.

`Product.stock_status` keeps its existing meaning: anything other than
"tracked" is not stock-counted and is always sellable. The backorder flag lives
in the product's `extra` JSON under `allow_backorder`, so no schema change is
needed and the products API already reads and writes that object.
"""
from sqlalchemy import case, func, select

from app.activities.general.modules.inventory.models.product import Product
from app.activities.general.modules.inventory.models.stock import IN_TYPES, StockMovement

BACKORDER_KEY = "allow_backorder"


def allows_backorder(extra) -> bool:
    """True when this product may be sold past zero on purpose."""
    if not isinstance(extra, dict):
        return False
    return extra.get(BACKORDER_KEY) is True


def exceeds_available(available, requested: int, extra) -> bool:
    """True when a line of `requested` units cannot be served from `available`.

    `available` is None for a product that is not stock-counted, which can never
    be exceeded. A product with the backorder flag set can always be exceeded.
    """
    if available is None or allows_backorder(extra):
        return False
    return requested > max(int(available), 0)


async def stock_state(db, tenant_id, product_id):
    """(available, extra) for one product.

    `available` is None when the product is not tracked (always sellable),
    otherwise the movement balance the POS itself sells against.
    """
    row = (await db.execute(select(Product.stock_status, Product.extra).where(
        Product.tenant_id == tenant_id, Product.id == product_id))).first()
    if row is None:
        return 0, {}
    tracked, extra = row[0], row[1] if isinstance(row[1], dict) else {}
    if tracked != "tracked":
        return None, extra
    balance = await db.scalar(select(func.coalesce(func.sum(case(
        (StockMovement.movement_type.in_(IN_TYPES), StockMovement.qty),
        else_=-StockMovement.qty)), 0)).where(
        StockMovement.tenant_id == tenant_id,
        StockMovement.product_id == product_id))
    return int(balance or 0), extra
