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
import uuid

from sqlalchemy import and_, select

from app.activities.general.modules.inventory.models.product import Product
from app.activities.general.modules.inventory.models.stock_balance import StockBalance
from app.activities.general.modules.inventory.models.warehouse_product_status import WarehouseProductStatus


IN_STOCK, ON_ORDER, OUT_OF_STOCK = "in_stock", "on_order", "out_of_stock"


def availability(available, allow_backorder=False) -> str:
    """The one availability rule of the public shop: the label a card and a product page print,
    the schema.org availability, whether an add button shows, and (through `exceeds_available`)
    what the cart and the checkout accept.

    - Stock counted and above zero: in stock («متوفر», InStock).
    - Not counted (`available` is None: the owner never recorded stock for it), or counted at
      zero or below on a product allowed to backorder: available to order («متاح بالطلب»,
      BackOrder). The shop takes the order and confirms it; it never claims the goods are there.
    - Otherwise: out of stock («غير متوفر حاليًا», OutOfStock), no add button.
    """
    if available is not None and available > 0:
        return IN_STOCK
    if available is None or allows_backorder(allow_backorder):
        return ON_ORDER
    return OUT_OF_STOCK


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
    otherwise what the till itself can sell of it, in all the branches that counted it.
    """
    row = (await db.execute(select(Product.stock_status, Product.allow_backorder).where(
        Product.tenant_id == tenant_id, Product.id == product_id))).first()
    if row is None:
        return 0, False
    tracked, backorder = row[0], row[1] is True
    if tracked != "tracked":
        return None, backorder
    return int((await _balances(db, tenant_id, [product_id])).get(product_id) or 0), backorder


async def _balances(db, tenant_id, product_ids, *, for_sale=True) -> dict:
    """What the branches that counted a product hold of it together (services/stock.py), less what they can't sell of
    it, a pharmacy's expired packs: the till's own number. `for_sale=False`: all they hold."""
    from app.activities.general.modules.inventory.services.stock import not_for_sale

    if not product_ids:
        return {}
    held = (await db.execute(
        select(StockBalance.product_id, StockBalance.warehouse_id, StockBalance.qty)
        .join(WarehouseProductStatus, and_(WarehouseProductStatus.product_id == StockBalance.product_id,
                                           WarehouseProductStatus.warehouse_id == StockBalance.warehouse_id))
        .where(StockBalance.tenant_id == tenant_id, StockBalance.product_id.in_(product_ids),
               WarehouseProductStatus.status == "tracked"))).all()
    cut = await not_for_sale(db, product_ids) or {} if for_sale else {}
    out: dict = {}
    for product, branch, qty in held:
        out[product] = out.get(product, 0) + qty - sum(cut.get((product, branch), {}).values())
    return out


async def availability_for(db, tenant_id, rows) -> dict:
    """`availability` for many products at once: rows with `id`, `stock_status` and
    `allow_backorder`, as the catalogue reads them."""
    tracked = [r.id for r in rows if r.stock_status == "tracked"]
    balances = await _balances(db, tenant_id, tracked)
    return {r.id: availability(int(balances.get(r.id) or 0) if r.stock_status == "tracked" else None,
                               r.allow_backorder) for r in rows}


async def below_zero(db, tenant_id, product_ids) -> list[dict]:
    """The products among `product_ids` whose stock balance is now below zero, with their
    balance: what the owner is told after taking an order on (the ERP's negative-stock policy
    decides whether that may happen; this only says that it did)."""
    ids = list(dict.fromkeys(product_ids))
    if not ids:
        return []
    balances = await _balances(db, tenant_id, ids, for_sale=False)
    neg = [pid for pid in ids if (balances.get(pid) or 0) < 0]
    if not neg:
        return []
    names = dict((await db.execute(select(Product.id, Product.name).where(
        Product.tenant_id == tenant_id, Product.id.in_(neg)))).all())
    return [{"product_id": str(pid), "name": names.get(pid) or "", "qty": int(balances[pid])} for pid in neg]


def lead_of(available, qty: int, days_min, days_max) -> dict | None:
    """How long one line takes to get ready before it can leave the shop: None when `qty` is
    served from stock; the product's preparation time ({"days_min", "days_max"}) when it is sold
    without stock (not counted, or counted below `qty`); {"unknown": True} when that time was
    never set, so no day is promised for it (sf3 trial: «متاح بالطلب» items promised the
    in-stock 1–2 days while the shop needs 2–4 or 2–5 for them)."""
    if available is not None and available >= qty:
        return None
    if days_min is None and days_max is None:
        return {"unknown": True}
    lo = days_min if days_min is not None else days_max
    hi = days_max if days_max is not None else days_min
    return {"days_min": int(lo), "days_max": int(hi)}


def longest(leads) -> dict | None:
    """The lead of an order: its slowest line, or unknown when any line's time is unknown."""
    leads = [x for x in leads if x]
    if not leads:
        return None
    if any(x.get("unknown") for x in leads):
        return {"unknown": True}
    return {"days_min": max(x["days_min"] for x in leads), "days_max": max(x["days_max"] for x in leads)}


async def order_lead(db, tenant_id, lines) -> dict | None:
    """`lead_of` for an order: `lines` are (product id, quantity)."""
    wanted: dict = {}
    for pid, qty in lines:
        try:
            key = uuid.UUID(pid) if isinstance(pid, str) else pid
        except ValueError:
            continue
        wanted[key] = wanted.get(key, 0) + max(int(qty or 0), 0)
    if not wanted:
        return None
    rows = (await db.execute(select(Product.id, Product.stock_status, Product.lead_days_min,
                                    Product.lead_days_max).where(
        Product.tenant_id == tenant_id, Product.id.in_(list(wanted))))).all()
    tracked = [r.id for r in rows if r.stock_status == "tracked"]
    balances = await _balances(db, tenant_id, tracked)
    return longest(lead_of(int(balances.get(r.id) or 0) if r.stock_status == "tracked" else None,
                           wanted[r.id], r.lead_days_min, r.lead_days_max) for r in rows)
