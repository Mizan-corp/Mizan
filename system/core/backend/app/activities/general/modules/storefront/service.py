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


async def apply_order_stock_effect(db, order, new_status: str, *, warehouse_id, user_id) -> None:
    """Stock effect of a Website tab status change (store commerce D5). Moving an order to
    confirmed takes its lines out of stock through Inventory's one movement path, at the
    product's average cost, which is kept on the line; cancelling a confirmed order puts
    each line back at the cost it left at and clears that mark, so a re-confirm decrements
    afresh and a second cancel restores nothing. Placement itself never touches stock, so
    anonymous visitors cannot drain it; when a line no longer covers its quantity,
    Inventory's availability check raises and the caller's transaction leaves the order
    pending. Lines whose product was deleted (product_id NULL) move nothing either way.
    The caller owns tenant scoping, the warehouse choice and the transaction."""
    from app.activities.general.modules.inventory.models.stock import MovementType
    from app.activities.general.modules.inventory.services.stock import apply_movement

    if new_status == "confirmed" and order.status != "confirmed":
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
    elif order.status == "confirmed" and new_status == "cancelled":
        for item in order.items:
            if item.product_id is None or item.unit_cost is None:
                continue
            await apply_movement(
                db, product_id=item.product_id, warehouse_id=warehouse_id,
                movement_type=MovementType.return_in, qty=item.quantity,
                unit_cost=item.unit_cost, unit_price=item.unit_price,
                created_by=user_id, ref_id=order.id, ref_type="site_order_cancel",
                note=f"إلغاء طلب موقع {order.order_number}",
            )
            item.unit_cost = None
