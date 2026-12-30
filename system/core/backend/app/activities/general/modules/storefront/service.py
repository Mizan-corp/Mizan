"""Tenant Storefront & Omnichannel Ordering: business logic.

Functions take the database session and plain values, do one business operation in one
transaction, and raise HTTPException with an Arabic message for the user. Routers and other
modules call these; they never reach into another module's tables.
"""
from __future__ import annotations

import logging
import secrets
from decimal import Decimal

from fastapi import HTTPException

logger = logging.getLogger(__name__)

# The standard stage ids of a website order (platform/site/variants/standard, ERP-GAPS G3): the
# checkout writes the first. The Website tab's orders surface (app/platform/site/orders.py) moves
# orders through the workspace's stages (app/framework/stages.py); it must not invent its own.
ORDER_STATUSES = ("pending", "confirmed", "preparing", "out_for_delivery", "completed", "cancelled")

# Where the money stands, apart from the order's own status (ERP-GAPS G2): cash on delivery starts
# unpaid; a manual payment method (M2-10) starts awaiting the owner's confirmation.
PAYMENT_STATES = ("unpaid", "awaiting_payment", "paid", "refunded")

# A website order's code (E1-01): an activity sets its own with "site.order_code" in activity.json
# ("WO-{YYMM}-{seq4}"); the format rules are in app/platform/archive/numbering.py.
DEFAULT_ORDER_CODE = "ORD-{YYMM}-{seq4}"


def order_code_format(activity_id: str | None) -> str:
    """The order code format of a workspace of this activity; the default when it sets none, or one
    the numbering can't use (logged: activity.json is checked in tests, so this is a safety net)."""
    from app.framework.variants import setting
    from app.platform.archive.numbering import code_series
    from app.platform.tenancy import clock

    fmt = setting("site", "order_code", activity_id, DEFAULT_ORDER_CODE)
    try:
        code_series(fmt, clock.today())
    except (TypeError, ValueError):
        logger.error("activity %s: unusable site.order_code %r, using %s", activity_id, fmt, DEFAULT_ORDER_CODE)
        return DEFAULT_ORDER_CODE
    return fmt


async def next_order_code(db, tenant_id) -> str:
    """The bound workspace's next website order code: in sequence, in its activity's format, the
    month in the workspace's clock. In the caller's transaction, under the counter's row lock, so two
    checkouts never get the same code and a refused checkout gives its code back."""
    from sqlalchemy import select

    from app.platform.archive.numbering import next_code
    from app.platform.tenancy import clock
    from app.platform.tenancy.models import Tenant

    activity_id = await db.scalar(select(Tenant.sector).where(Tenant.id == tenant_id))
    return await next_code(db, order_code_format(activity_id), when=clock.today(),
                           table="storefront_orders", column="order_number")


def new_access_token() -> str:
    """An order's secret for its public links (ADR-021 D15): 128 random bits as 32 hex characters,
    the same shape the database's default gives rows inserted without one."""
    return secrets.token_hex(16)

# Said (409) when a status change would move stock but no warehouse is known for it: the
# screens answer by offering to make the shop's first warehouse or to pick one.
NEEDS_WAREHOUSE = "حدد المخزن اللي بضاعة طلبات الموقع بتطلع منه الأول"


def _stage(stages: list[dict] | None, status: str | None) -> dict | None:
    """A stage of the website orders' set: the workspace's (passed in), else the standard one."""
    from app.framework.stages import by_id, declared

    return by_id(stages if stages is not None else declared("website_order", None), status)


def apply_order_status_transition(order, new_status: str, stages: list[dict] | None = None) -> None:
    """Move a site-origin order to one of its stages (the caller checked the move): reaching a
    done stage settles a cash-on-delivery order's payment. The caller owns tenant scoping and
    the transaction."""
    stage = _stage(stages, new_status)
    if stage is None:
        raise HTTPException(status_code=422, detail="حالة الطلب غير معروفة")
    order.status = new_status
    if stage["kind"] == "done" and order.payment_method == "cod":
        order.payment_status = "paid"


# The kinds of stage in which an order's goods have left stock: taken on, and every stage after.
STOCK_OUT_KINDS = ("active", "waiting", "done")


def order_stock_change(order, new_status: str, stages: list[dict] | None = None) -> str | None:
    """What a stage change does to stock: "out" when the order is taken on (from its first stage
    to any taken stage, also when a stage is skipped), "back" when an order whose goods left is
    cancelled, None otherwise (also when no line has a product left to move)."""
    new, old = _stage(stages, new_status), _stage(stages, order.status)

    def taken(st: dict | None) -> bool:
        return st is not None and st["kind"] in STOCK_OUT_KINDS

    if taken(new) and not taken(old):
        if any(item.product_id is not None and item.unit_cost is None for item in order.items):
            return "out"
        return None
    if new is not None and new["kind"] == "cancelled" and not (old and old["kind"] == "cancelled") and any(
            item.product_id is not None and item.unit_cost is not None for item in order.items):
        return "back"
    return None


async def apply_order_stock_effect(db, order, new_status: str, *, warehouse_id, user_id,
                                   stages: list[dict] | None = None) -> None:
    """Stock effect of a Website tab status change (store commerce D5). Taking an order on
    (confirming it, or moving a new order straight to a later step) takes its lines out of
    stock through Inventory's one movement path, at the product's average cost, which is kept
    on the line; cancelling it from any of those steps puts each line back at the cost it left
    at, in the warehouse it left from, and clears that mark, so a re-confirm decrements afresh
    and a second cancel restores nothing. A service moves nothing and costs nothing. Placement itself never touches stock, so
    anonymous visitors cannot drain it; when a line no longer covers its quantity, Inventory's
    availability check raises and the caller's transaction leaves the order where it was.
    Lines whose product was deleted (product_id NULL) move nothing either way. The caller owns
    tenant scoping, the warehouse choice for stock going out and the transaction."""
    from sqlalchemy import select

    from app.activities.general.modules.inventory.models.stock import MovementType, StockMovement
    from app.activities.general.modules.inventory.services.small_unit import in_stock
    from app.activities.general.modules.inventory.services.stock import apply_movement, is_service, lock_balances, lock_many, lock_values
    from app.framework.events import notify

    change = order_stock_change(order, new_status, stages)
    items = sorted(order.items, key=lambda i: str(i.product_id))  # as every sale takes them, whatever was bought first
    if change == "out":
        leaving = {i.product_id for i in items if i.product_id is not None and i.unit_cost is None}
        await lock_balances(db, warehouse_id, leaving)
        await lock_values(db, leaving)
        if _stage(stages, new_status)["kind"] == "done":
            await notify("site_order.completing", db, order=order)
        for item in items:
            if item.product_id is None or item.unit_cost is not None:
                continue
            if await is_service(db, item.product_id):
                item.unit_cost = Decimal("0")
                continue
            mv, _lots = await apply_movement(
                db, product_id=item.product_id, warehouse_id=warehouse_id,
                movement_type=MovementType.sale, qty=await in_stock(db, item.product_id, item.quantity),
                unit_price=item.unit_price, created_by=user_id,
                ref_id=order.id, ref_type="site_order",
                note=f"طلب موقع {order.order_number}",
            )
            item.unit_cost = mv.unit_cost
    elif change == "back":
        left = dict((await db.execute(
            select(StockMovement.product_id, StockMovement.warehouse_id)
            .where(StockMovement.ref_id == order.id, StockMovement.ref_type == "site_order").order_by(StockMovement.created_at))).tuples().all())
        back_to = {i.product_id: left.get(i.product_id) or warehouse_id for i in items if i.product_id is not None and i.unit_cost is not None}
        for branch in sorted({w for w in back_to.values() if w}, key=str):
            await lock_many(db, branch, [p for p, w in back_to.items() if w == branch], values=False)
        await lock_values(db, back_to)
        for item in items:
            if item.product_id is None or item.unit_cost is None:
                continue
            if await is_service(db, item.product_id):
                item.unit_cost = None
                continue
            if back_to[item.product_id] is None:
                raise HTTPException(status_code=409, detail=NEEDS_WAREHOUSE)
            await apply_movement(
                db, product_id=item.product_id, warehouse_id=back_to[item.product_id],
                movement_type=MovementType.return_in, qty=await in_stock(db, item.product_id, item.quantity),
                unit_cost=item.unit_cost, unit_price=item.unit_price,
                created_by=user_id, ref_id=order.id, ref_type="site_order_cancel",
                note=f"إلغاء طلب موقع {order.order_number}",
            )
            item.unit_cost = None
