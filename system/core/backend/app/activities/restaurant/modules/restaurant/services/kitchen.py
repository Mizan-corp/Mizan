"""The kitchen: what is still to be made, saying it's ready, and calling the last one back."""
import uuid
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.restaurant.modules.restaurant import schemas
from app.activities.restaurant.modules.restaurant.models import RestaurantHallTable, RestaurantOrder, RestaurantOrderLine, RestaurantStation, RestaurantTicket, RestaurantTicketLine
from app.activities.restaurant.modules.restaurant.services.branch import branch
from app.activities.restaurant.modules.restaurant.services.orders import _settle, picked
from app.core.exceptions import ConflictError, NotFoundError
from app.platform.auth.models.user import User
from app.platform.permissions.branches import must_change
from app.platform.tenancy import clock

NO_TICKET = "الطلب ده مش موجود."


async def _out(db: AsyncSession, tickets: Sequence[RestaurantTicket]) -> list[schemas.TicketOut]:
    ids = [t.id for t in tickets]
    orders = {o.id: (o, table, waiter) for o, table, waiter in (await db.execute(
        select(RestaurantOrder, RestaurantHallTable.name, User.full_name).outerjoin(RestaurantHallTable, RestaurantHallTable.id == RestaurantOrder.table_id)
        .outerjoin(User, User.id == RestaurantOrder.waiter_id).where(RestaurantOrder.id.in_({t.order_id for t in tickets})))).all()}
    lines: dict[uuid.UUID, list[RestaurantOrderLine]] = {}
    for ticket, line in (await db.execute(select(RestaurantTicketLine.ticket_id, RestaurantOrderLine).join(RestaurantOrderLine, RestaurantOrderLine.id == RestaurantTicketLine.line_id)
                                          .where(RestaurantTicketLine.ticket_id.in_(ids)).order_by(RestaurantOrderLine.position, RestaurantOrderLine.cancelled_at.nulls_first()))).all():
        lines.setdefault(ticket, []).append(line)
    options = await picked(db, [x.id for rows in lines.values() for x in rows])
    out = []
    for t in tickets:
        order, table, waiter = orders[t.order_id]
        out.append(schemas.TicketOut(id=t.id, station_id=t.station_id, kind=order.kind, table=table, number=order.number, call_out=order.call_out, waiter=waiter, added=t.added, sent_at=t.sent_at, lines=[
            schemas.TicketLineOut(id=x.id, name=x.name, name_en=x.name_en, options=options.get(x.id, []), note=x.note, qty=x.qty, cancelled=x.state == "cancelled") for x in lines.get(t.id, [])]))
    return out


async def kitchen(db: AsyncSession, user: User, branch_id: uuid.UUID, station_id: uuid.UUID | None) -> schemas.KitchenOut:
    await branch(db, user, branch_id)
    here = select(RestaurantTicket).join(RestaurantOrder, RestaurantOrder.id == RestaurantTicket.order_id) \
        .join(RestaurantStation, RestaurantStation.id == RestaurantTicket.station_id) \
        .where(RestaurantOrder.branch_id == branch_id, RestaurantStation.how != "paper")
    if station_id:
        here = here.where(RestaurantTicket.station_id == station_id)
    waiting = (await db.scalars(here.where(RestaurantTicket.done_at.is_(None)).order_by(RestaurantTicket.sent_at, RestaurantTicket.id))).all()
    last = await db.scalar(here.where(RestaurantTicket.done_at.is_not(None), RestaurantOrder.closed_at.is_(None)).order_by(RestaurantTicket.done_at.desc()).limit(1))
    out = await _out(db, [*waiting, *([last] if last else [])])
    return schemas.KitchenOut(now=clock.now(), tickets=out[:len(waiting)], last=out[-1] if last else None)


async def set_done(db: AsyncSession, user: User, ticket_id: uuid.UUID, done: bool) -> None:
    """«جاهز», or calling it back. What already reached them stays with them."""
    order_id = await db.scalar(select(RestaurantTicket.order_id).where(RestaurantTicket.id == ticket_id))
    order = order_id and await db.scalar(select(RestaurantOrder).where(RestaurantOrder.id == order_id).with_for_update())
    if not order:
        raise NotFoundError(NO_TICKET)
    await must_change(db, user, order.branch_id, missing=NO_TICKET, what="الطلب ده")
    ticket = await db.get(RestaurantTicket, ticket_id, with_for_update=True)
    if (ticket.done_at is not None) == done:  # the same press again
        return
    if order.closed_at and not done:
        raise ConflictError("الطلب ده اتقفل، فمينفعش يرجع.")
    ticket.done_at, ticket.done_by = (clock.now(), user.id) if done else (None, None)
    was, now = ("sent", "ready") if done else ("ready", "sent")
    for x in await db.scalars(select(RestaurantOrderLine).join(RestaurantTicketLine, RestaurantTicketLine.line_id == RestaurantOrderLine.id)
                              .where(RestaurantTicketLine.ticket_id == ticket.id, RestaurantOrderLine.state == was)):
        x.state = now
    if not order.closed_at:
        await _settle(db, order)
    await db.commit()
