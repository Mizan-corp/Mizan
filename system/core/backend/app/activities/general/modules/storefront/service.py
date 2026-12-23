"""Tenant Storefront & Omnichannel Ordering: business logic.

Functions take the database session and plain values, do one business operation in one
transaction, and raise HTTPException with an Arabic message for the user. Routers and other
modules call these; they never reach into another module's tables.
"""
from __future__ import annotations

from fastapi import HTTPException

# The lifecycle the checkout writes and the order tracker reports. The Website tab's
# orders surface (app/platform/site/orders.py) uses these; it must not invent its own.
ORDER_STATUSES = ("pending", "confirmed", "preparing", "out_for_delivery", "completed", "cancelled")

# Said (409) when a status change would move stock but no warehouse is known for it: the
# screens answer by offering to make the shop's first warehouse or to pick one.
NEEDS_WAREHOUSE = "حدد المخزن اللي بضاعة طلبات الموقع بتطلع منه الأول"


def apply_order_status_transition(order, new_status: str) -> None:
    """Move a site-origin order along its lifecycle (the domain rule the suspended
    storefront admin router carried inline): any documented status is accepted, and
    completing a cash-on-delivery order settles its payment. The caller owns tenant
    scoping and the transaction."""
    if new_status not in ORDER_STATUSES:
        raise HTTPException(status_code=422, detail="حالة الطلب غير معروفة")
    order.status = new_status
    if new_status == "completed" and order.payment_method == "cod":
        order.payment_status = "paid"


# The statuses in which an order's goods have left stock: confirmed and every step after it.
STOCK_OUT_STATUSES = ("confirmed", "preparing", "out_for_delivery", "completed")


def order_stock_change(order, new_status: str) -> str | None:
    """What a status change does to stock: "out" when the order is taken on (from new or
    cancelled to confirmed or any later step, also when a step is skipped), "back" when an
    order whose goods left is cancelled, None otherwise (also when no line has a product
    left to move)."""
    if new_status in STOCK_OUT_STATUSES and order.status not in STOCK_OUT_STATUSES:
        if any(item.product_id is not None and item.unit_cost is None for item in order.items):
            return "out"
        return None
    if new_status == "cancelled" and order.status != "cancelled" and any(
            item.product_id is not None and item.unit_cost is not None for item in order.items):
        return "back"
    return None


async def apply_order_stock_effect(db, order, new_status: str, *, warehouse_id, user_id) -> None:
    """Stock effect of a Website tab status change (store commerce D5). Taking an order on
    (confirming it, or moving a new order straight to a later step) takes its lines out of
    stock through Inventory's one movement path, at the product's average cost, which is kept
    on the line; cancelling it from any of those steps puts each line back at the cost it left
    at, in the warehouse it left from, and clears that mark, so a re-confirm decrements afresh
    and a second cancel restores nothing. Putting a line back never makes an untracked product
    tracked: the goods return to where they were. Placement itself never touches stock, so
    anonymous visitors cannot drain it; when a line no longer covers its quantity, Inventory's
    availability check raises and the caller's transaction leaves the order where it was.
    Lines whose product was deleted (product_id NULL) move nothing either way. The caller owns
    tenant scoping, the warehouse choice for stock going out and the transaction."""
    from sqlalchemy import select

    from app.activities.general.modules.inventory.models.stock import MovementType, StockMovement
    from app.activities.general.modules.inventory.services.stock import apply_movement

    change = order_stock_change(order, new_status)
    if change == "out":
        for item in order.items:
            if item.product_id is None or item.unit_cost is not None:
                continue
            mv, _lots = await apply_movement(
                db, product_id=item.product_id, warehouse_id=warehouse_id,
                movement_type=MovementType.sale, qty=item.quantity,
                unit_price=item.unit_price, created_by=user_id,
                ref_id=order.id, ref_type="site_order",
                note=f"طلب موقع {order.order_number}",
            )
            item.unit_cost = mv.unit_cost
    elif change == "back":
        for item in order.items:
            if item.product_id is None or item.unit_cost is None:
                continue
            left_from = (await db.execute(
                select(StockMovement.warehouse_id)
                .where(StockMovement.ref_id == order.id, StockMovement.ref_type == "site_order",
                       StockMovement.product_id == item.product_id)
                .order_by(StockMovement.created_at.desc()).limit(1)
            )).scalar_one_or_none()
            if (left_from or warehouse_id) is None:
                raise HTTPException(status_code=409, detail=NEEDS_WAREHOUSE)
            await apply_movement(
                db, product_id=item.product_id, warehouse_id=left_from or warehouse_id,
                movement_type=MovementType.return_in, qty=item.quantity,
                unit_cost=item.unit_cost, unit_price=item.unit_price,
                created_by=user_id, ref_id=order.id, ref_type="site_order_cancel",
                note=f"إلغاء طلب موقع {order.order_number}", mark_tracked=False,
            )
            item.unit_cost = None
