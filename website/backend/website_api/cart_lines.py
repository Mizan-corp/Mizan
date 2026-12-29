"""A visitor cart's lines as the shop can sell them now, read by the cart page and the checkout alike,
so what the page says of a line is what the checkout decides on it.

A line the shop can't sell is never dropped in silence: it stays in the cart with its `problem`, the
cart lists it as not available, and the checkout asks before it orders the rest.
"""
import uuid
from decimal import Decimal, InvalidOperation

from app.framework.storefront_runtime import SourceContext

MAX_ITEMS, MAX_QTY = 50, 999

# Hidden from the site or deleted; its price removed; none left; more asked for than there is; sold in the pharmacy, by prescription.
GONE, NO_PRICE, SOLD_OUT, TOO_MANY, PRESCRIPTION = "gone", "price", "sold_out", "too_many", "prescription"


def stored(items) -> list[tuple[str, int]]:
    """(product id, quantity) of the cart's stored lines: what its number counts on every page."""
    return [(i["p"], min(i["q"], MAX_QTY)) for i in (items if isinstance(items, list) else [])[:MAX_ITEMS]
            if isinstance(i, dict) and isinstance(i.get("p"), str) and isinstance(i.get("q"), int) and i["q"] > 0]


async def read(db, tenant_id, language: str, active_modules, items, *, image: bool = False) -> list[dict]:
    """The stored `items` as lines, each through the consent-checked route reader: `id`, `qty`, `name`
    (None when the product is gone altogether), `names`, `unit` and `currency` when it has a price,
    `image`, `problem` (None: it can be ordered as it is), and `left`, how many there are when more is asked for."""
    from app.activities.general.modules.inventory.storefront import cards, stock

    lines, currency = [], None
    for key, qty in stored(items):
        ctx = SourceContext(tenant_id, language, active_modules, audience="public", route_item=key)
        item = None
        # A photo that can't be shown never costs the line.
        for fields in ([("name", "names", "price", "prescription", "image")] if image else []) + [("name", "names", "price", "prescription")]:
            try:
                item = await cards.read_route_item(db, ctx, key, fields)
                break
            except ValueError:  # SourceUnavailable and ProjectionInvalid among them
                continue
        line = {"id": key, "qty": qty, "name": None, "names": {}, "unit": None, "currency": None, "image": None,
                "problem": GONE, "left": None}
        lines.append(line)
        if item is None or not isinstance(item.get("name"), str):
            continue
        picture = item.get("image")
        line.update(name=item["name"], names=item["names"] if isinstance(item.get("names"), dict) else {},
                    image=picture.get("src") if isinstance(picture, dict) else None)
        if item.get("prescription"):
            line["problem"] = PRESCRIPTION
            continue
        price = item.get("price") if isinstance(item.get("price"), dict) else {}
        try:
            unit = Decimal(str(price.get("amount")))
        except (InvalidOperation, TypeError):
            unit = None
        cur = price.get("currency")
        # Lines of two currencies never merge into one total: the first one's is the cart's.
        if unit is None or unit <= 0 or not isinstance(cur, str) or cur != (currency or cur):
            line["problem"] = NO_PRICE
            continue
        currency = cur
        line.update(unit=unit, currency=cur, problem=None)
        available, backorder = await stock.stock_state(db, tenant_id, uuid.UUID(key))
        if stock.exceeds_available(available, qty, backorder):
            line.update({"problem": TOO_MANY, "left": available} if available > 0 else {"problem": SOLD_OUT})
    nameless = [line["id"] for line in lines if line["name"] is None]
    if nameless:
        # The visitor put it in the cart while the shop showed it: its name says which one it was.
        names = await cards.names_for_cart(db, tenant_id, language, nameless)
        for line in lines:
            line["name"] = line["name"] or names.get(line["id"])
    return lines
