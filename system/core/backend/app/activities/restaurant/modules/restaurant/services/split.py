"""Splitting a table's bill. One order stays one sale with one invoice: each person but the last pays a share, which is money held for the
order (sales/services/held.py), and the last one pays what is left through `bill.pay`, whose sale uses what is held by itself.

Everything here first takes the order's lock in sales, then the order's row, so two cashiers never take the same share, and what
is left is what it says."""
import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.sales.models.held_payment import HeldUse
from app.activities.general.modules.sales.services import held
from app.activities.general.modules.sales.services import record as sales
from app.activities.restaurant.modules.restaurant import schemas
from app.activities.restaurant.modules.restaurant.models import RestaurantHallTable, RestaurantOrder, RestaurantShare, RestaurantShareLine
from app.activities.restaurant.modules.restaurant.services import bill, orders, shares
from app.activities.restaurant.modules.restaurant.services.words import title
from app.core.exceptions import ConflictError, NotFoundError
from app.platform.auth.models.user import User
from app.platform.permissions.branches import must_change
from app.platform.tenancy import clock

NO_SHARE = "الدفعة دي مش على الطلب ده."
OVER = "أصناف اتلغت بعد ما دفعوا"


async def _still_open(db: AsyncSession, user: User, order_id: uuid.UUID) -> RestaurantOrder:
    order = await orders.open_order(db, user, order_id)
    if order.paid_at:
        raise ConflictError("الطلب ده اتدفع كله. اللي يرجع دلوقتي بيرجع من فاتورته.")
    return order


async def take(db: AsyncSession, user: User, order_id: uuid.UUID, data: schemas.ShareIn) -> schemas.OrderOut:
    """One person's share, less than what is left: the last one's is the bill's (`bill.pay`)."""
    await sales.lock_record(db, bill.source(order_id))
    if (first := await db.get(RestaurantShare, data.request_id)) is not None:  # the same press again
        order = await db.get(RestaurantOrder, order_id)
        if order is None or first.order_id != order.id:
            raise ConflictError(held.OTHER_FIGURES)
        await must_change(db, user, order.branch_id, missing=orders.NO_ORDER, what="الطلب ده")
        if first.back_at:
            raise ConflictError("الدفعة دي رجعت بعد ما اتاخدت.")
        await _held(db, user, order, data, first.number)  # refuses other figures
        return await orders.one(db, order)
    order = await _still_open(db, user, order_id)
    lines, due, before = await bill.ready(db, order, data.total, data.paid)
    if data.amount >= due.total - before.paid:
        raise ConflictError("ده آخر واحد: بيدفع اللي باقي، والفاتورة بتطلع معاه.")
    on_bill = {x.id: x for x in lines}
    for x in data.lines:
        if (line := on_bill.get(x.id)) is None:
            raise ConflictError("فيه صنف من دول مش على الحساب دلوقتي. راجعه وجرّب تاني.")
        if before.covered.get(x.id, Decimal(0)) + x.qty > line.qty:
            raise ConflictError(f"«{line.name}» اتدفع قبل كده. راجع اللي فاضل وجرّب تاني.")
    used = {s.number for s in before.each}
    number = next(n for n in range(1, len(used) + 2) if n not in used)
    db.add(RestaurantShare(id=data.request_id, order_id=order.id, number=number, amount=data.amount, taken_at=clock.now(), taken_by=user.id))
    await db.flush()
    db.add_all(RestaurantShareLine(share_id=data.request_id, line_id=x.id, qty=x.qty) for x in data.lines)
    await _held(db, user, order, data, number)
    await db.commit()
    return await orders.one(db, order)


async def _held(db: AsyncSession, user: User, order: RestaurantOrder, data: schemas.ShareIn, number: int) -> None:
    table = await db.get(RestaurantHallTable, order.table_id) if order.table_id else None
    await held.take_payments(db, bill.source(order.id), [sales.Payment(p.method, p.amount, p.wallet_id, p.safe_id) for p in data.payments], user,
                             request=data.request_id, branch=order.branch_id, label=f"{title(order, table, 'ar')}، نصيب {number}")


async def undo(db: AsyncSession, user: User, order_id: uuid.UUID, share_id: uuid.UUID, data: schemas.ShareBackIn) -> schemas.OrderOut:
    """«رجّعها»: his money goes back the way he paid it, and the table owes it again."""
    await sales.lock_record(db, bill.source(order_id))
    share = await db.scalar(select(RestaurantShare).where(RestaurantShare.id == share_id, RestaurantShare.order_id == order_id))
    if share is None:
        raise NotFoundError(NO_SHARE)
    if share.back_at:  # the same press again
        order = await db.get(RestaurantOrder, order_id)
        await must_change(db, user, order.branch_id, missing=orders.NO_ORDER, what="الطلب ده")
        return await orders.one(db, order)
    order = await _still_open(db, user, order_id)
    now = (await shares.of(db, [order.id]))[order.id]
    if next(s.left for s in now.each if s.id == share.id):  # nothing, when it all went back as more than the bill
        await held.give_back(db, bill.source(order.id), None, user, data.reason, request=data.request_id, branch=order.branch_id, work_started=False,
                             payments=await shares.ways_of(db, share.id))
    share.back_at, share.back_by, share.back_reason = clock.now(), user.id, data.reason
    await orders.settle(db, order)
    await db.commit()
    return await orders.one(db, order)


async def give_over(db: AsyncSession, user: User, order_id: uuid.UUID, data: schemas.OverIn) -> schemas.OrderOut:
    """More was paid than the bill is now, since dishes were cancelled: it goes to the one the cashier picked, or, when nobody paid that
    much alone, back from the newest payment to the oldest."""
    await sales.lock_record(db, bill.source(order_id))
    if await db.scalar(select(HeldUse.id).where(HeldUse.request == data.request_id).limit(1)):  # the same press again
        order = await db.get(RestaurantOrder, order_id)
        if order is None:
            raise NotFoundError(orders.NO_ORDER)
        await must_change(db, user, order.branch_id, missing=orders.NO_ORDER, what="الطلب ده")
        return await orders.one(db, order)
    order = await _still_open(db, user, order_id)
    lines = await bill.lines_of(db, order.id)
    due = (await orders.owed(db, {order.id: lines}, {order.id: orders.given(order)}))[order.id]
    now = (await shares.of(db, [order.id]))[order.id]
    over = now.paid - due.total
    if over <= 0 or over != data.amount:
        raise bill.Changed(due, now.paid)
    can = {s.id for s in now.each if s.left >= over}
    if data.share_id is None and can:
        raise ConflictError("اختار الفرق يرجع لمين الأول.")
    if data.share_id is not None and data.share_id not in can:
        raise ConflictError(f"ما دفعش {over:,.2f}. اختار حد تاني.")
    await held.give_back(db, bill.source(order.id), over, user, OVER, request=data.request_id, branch=order.branch_id, work_started=False,
                         payments=await shares.ways_of(db, data.share_id) if data.share_id else None)
    await orders.settle(db, order)
    await db.commit()
    return await orders.one(db, order)
