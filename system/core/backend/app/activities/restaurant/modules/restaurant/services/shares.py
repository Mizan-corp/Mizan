"""What the people at a table have paid of its bill so far, before the last of them (services/split.py takes it)."""
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.sales.models.held_payment import HeldPayment
from app.activities.general.modules.sales.services import held
from app.activities.restaurant.modules.restaurant import schemas
from app.activities.restaurant.modules.restaurant.models import RestaurantShare, RestaurantShareLine


@dataclass
class Shares:
    paid: Decimal = Decimal(0)  # and still held: what was given back isn't in it
    each: list[schemas.ShareOut] = field(default_factory=list)
    covered: dict[uuid.UUID, Decimal] = field(default_factory=dict)  # how much of each line somebody paid for


async def of(db: AsyncSession, orders: Sequence[uuid.UUID]) -> dict[uuid.UUID, Shares]:
    """Each order's, those given back left out. Once it has its invoice nothing is held, and `paid` is 0."""
    out = {o: Shares() for o in orders}
    rows = (await db.scalars(select(RestaurantShare).where(RestaurantShare.order_id.in_(orders), RestaurantShare.back_at.is_(None))
                             .order_by(RestaurantShare.number))).all()
    if not rows:
        return out
    ids = [s.id for s in rows]
    share_of = dict((await db.execute(select(HeldPayment.id, HeldPayment.request).where(HeldPayment.request.in_(ids)))).all())
    dishes: dict[uuid.UUID, list[RestaurantShareLine]] = {}
    for x in await db.scalars(select(RestaurantShareLine).where(RestaurantShareLine.share_id.in_(ids))):
        dishes.setdefault(x.share_id, []).append(x)
    ways: dict[uuid.UUID, list[held.Payment]] = {}
    for money in (await held.held_for(db, "restaurant", {s.order_id for s in rows})).values():
        for p in money.payments:
            ways.setdefault(share_of.get(p.id), []).append(p)
    for s in rows:
        paid, mine = ways.get(s.id, []), out[s.order_id]
        left = sum((p.left for p in paid), Decimal(0))
        mine.paid += left
        mine.each.append(schemas.ShareOut(
            id=s.id, number=s.number, amount=s.amount, left=left, taken_at=s.taken_at, taken_by=s.taken_by, taken_by_name=next((p.taken_by_name for p in paid), None),
            payments=[schemas.SharePaymentOut(method=p.method, amount=p.amount, left=p.left, wallet=p.wallet_name) for p in paid],
            lines=[schemas.ShareLine(id=x.line_id, qty=x.qty) for x in dishes.get(s.id, [])]))
        for x in dishes.get(s.id, []):
            mine.covered[x.line_id] = mine.covered.get(x.line_id, Decimal(0)) + x.qty
    return out


async def ways_of(db: AsyncSession, share_id: uuid.UUID) -> list[uuid.UUID]:
    """The held payments of one press."""
    return list(await db.scalars(select(HeldPayment.id).where(HeldPayment.request == share_id)))
