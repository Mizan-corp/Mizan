"""Orders: sending what is new, carrying it, asking for the bill, cancelling. Paying is in bill.py."""
import uuid
from collections.abc import Iterable, Mapping, Sequence
from decimal import Decimal
from typing import NamedTuple

from sqlalchemy import false, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models import Warehouse
from app.activities.general.modules.inventory.models.product import Product
from app.activities.general.modules.sales.services import discounts
from app.activities.restaurant.modules.restaurant import schemas
from app.activities.restaurant.modules.restaurant.models import (
    RestaurantDish, RestaurantDishOption, RestaurantHallTable, RestaurantOption, RestaurantOptionGroup, RestaurantOrder, RestaurantOrderLine,
    RestaurantOrderLineOption, RestaurantSoldOut, RestaurantStation, RestaurantStationItem, RestaurantTicket, RestaurantTicketLine,
)
from app.activities.restaurant.modules.restaurant.services import paper, shares
from app.activities.restaurant.modules.restaurant.services.branch import branch, record
from app.activities.restaurant.modules.restaurant.services.floor import FEATURE as TABLES
from app.activities.restaurant.modules.restaurant.services.floor import NO_TABLE
from app.core.exceptions import BusinessError, ConflictError, NotFoundError
from app.framework.features import must_have
from app.platform.audit.service import log as audit_log
from app.platform.auth.models.user import User
from app.platform.permissions.branches import must_change
from app.platform.settings import vat
from app.platform.tenancy import clock

NO_ORDER = "الطلب ده مش موجود."
CLOSED = "الطلب ده اتقفل. ابدأ طلب جديد."
_GRAMS = Decimal("0.001")


class NotSent(Exception):
    """Some lines can't go, so none did."""

    def __init__(self, lines: list[schemas.Unsent]):
        self.lines = lines


# ── Reading ─────────────────────────────────────────────────────────────────────────────────────

def _state(order: RestaurantOrder, lines: Sequence[RestaurantOrderLine]) -> str:
    if order.cancelled_at:
        return "cancelled"
    if order.bill_asked_at:
        return "bill"
    states = {x.state for x in lines}
    return "ready" if "ready" in states else "making" if "sent" in states else "made"


def _discount(order: RestaurantOrder, due: "Owed") -> schemas.DiscountOut | None:
    if (it := given(order)) is None:
        return None
    limit = most(order, due.before)
    return schemas.DiscountOut(kind=it.kind, value=it.value, off=due.off, by=order.discount_by, at=order.discount_at, over=it.of(due.before) > limit, most=limit)


async def _out(db: AsyncSession, orders: Sequence[RestaurantOrder]) -> list[schemas.OrderOut]:
    ids = [o.id for o in orders]
    lines: dict[uuid.UUID, list[RestaurantOrderLine]] = {}
    for x in await db.scalars(select(RestaurantOrderLine).where(RestaurantOrderLine.order_id.in_(ids)).order_by(RestaurantOrderLine.sent_at, RestaurantOrderLine.position)):
        lines.setdefault(x.order_id, []).append(x)
    options = await picked(db, [x.id for rows in lines.values() for x in rows])
    carry = {t.order_id for t, _ in await _on_paper(db, ids)}
    due = await owed(db, {o.id: lines.get(o.id, []) for o in orders}, {o.id: given(o) for o in orders})
    split = await shares.of(db, [o.id for o in orders if not o.paid_at])
    tables = dict((await db.execute(select(RestaurantHallTable.id, RestaurantHallTable.name).where(RestaurantHallTable.id.in_({o.table_id for o in orders if o.table_id})))).all())
    people = {o.waiter_id for o in orders} | {x.cancelled_by for rows in lines.values() for x in rows}
    names = dict((await db.execute(select(User.id, User.full_name).where(User.id.in_({p for p in people if p})))).all())
    return [schemas.OrderOut(
        id=o.id, kind=o.kind, table_id=o.table_id, table=tables.get(o.table_id), number=o.number, people=o.people, call_out=o.call_out, waiter=names.get(o.waiter_id),
        opened_at=o.opened_at, state=_state(o, lines.get(o.id, [])), to_carry=o.id in carry or any(x.state == "ready" for x in lines.get(o.id, [])), paid=o.paid_at is not None, handed_over=o.handed_over_at is not None,
        total=due[o.id].total, tax=due[o.id].tax, before=due[o.id].before, discount=_discount(o, due[o.id]),
        bill_old=_old(o), already_paid=split[o.id].paid if o.id in split else 0, shares=split[o.id].each if o.id in split else [],
        lines=[schemas.OrderLineOut(id=x.id, product_id=x.product_id, name=x.name, name_en=x.name_en, options=options.get(x.id, []), note=x.note, qty=x.qty, price=x.price,
                                    due=due[o.id].each.get(x.id, 0), covered=split[o.id].covered.get(x.id, 0) if o.id in split else 0, state=x.state, sent_at=x.sent_at, cancel_reason=x.cancel_reason, cancelled_by=names.get(x.cancelled_by)) for x in lines.get(o.id, [])],
    ) for o in orders]


def amount(line: RestaurantOrderLine) -> Decimal:
    return (line.qty * line.price).quantize(Decimal("0.01"))


class Owed(NamedTuple):
    total: Decimal  # what the customer pays
    tax: Decimal  # the part of it that VAT adds to the menu's prices: none when they include it
    before: Decimal  # the dishes, before the discount and that VAT
    off: Decimal
    each: dict[uuid.UUID, Decimal]  # what each line comes to in `total`, with its part of the discount and that VAT


class Discount(NamedTuple):
    kind: str
    value: Decimal

    def of(self, dishes: Decimal) -> Decimal:
        return discounts.cents(dishes * self.value / 100) if self.kind == "percent" else self.value


def given(order: RestaurantOrder) -> Discount | None:
    return Discount(order.discount_kind, order.discount_value) if order.discount_kind and order.discount_value else None


def on_paper(less: Discount | None) -> str | None:
    """A discount as an order remembers the one on its last printed bill."""
    return f"{less.kind} {discounts.cents(less.value)}" if less else None


def _old(order: RestaurantOrder) -> str | None:
    """Whether the bill they have in hand says another discount than the order's, or none where it has one now."""
    if not order.bill_printed or order.bill_discount == on_paper(given(order)):
        return None
    return "other" if order.bill_discount else "without"


def most(order: RestaurantOrder, dishes: Decimal) -> Decimal:
    """What whoever gave the discount could take off a bill of these dishes."""
    return discounts.cents(dishes * (order.discount_limit or 0) / 100)


async def owed(db: AsyncSession, bills: Mapping[uuid.UUID, Iterable[RestaurantOrderLine]], less: Mapping[uuid.UUID, Discount | None]) -> dict[uuid.UUID, Owed]:
    """What each bill comes to without its cancelled lines, with its discount, by the sum its sale is made with."""
    rules = await vat.vat_settings(db)
    wanted = {i: [x for x in lines if x.state != "cancelled"] for i, lines in bills.items()}
    codes = await vat.product_tax_codes(db, [x.product_id for lines in wanted.values() for x in lines]) if rules.registered else {}
    out = {}
    for i, lines in wanted.items():
        dishes = discounts.cents(sum((x.qty * x.price for x in lines), Decimal(0)))
        off = min(discount.of(dishes), dishes) if (discount := less.get(i)) else Decimal(0)
        taxes = vat.document_taxes([(x.qty * x.price, codes.get(x.product_id)) for x in lines], off, rules)
        out[i] = Owed(sum((t.gross for t in taxes), Decimal(0)), Decimal(0) if rules.prices_include_vat else sum((t.tax for t in taxes), Decimal(0)), dishes, off, {x.id: t.gross for x, t in zip(lines, taxes, strict=True)})
    return out


async def picked(db: AsyncSession, lines: list[uuid.UUID]) -> dict[uuid.UUID, list[schemas.Picked]]:
    """The names of each line's options, as they were when it was sent."""
    out: dict[uuid.UUID, list[schemas.Picked]] = {}
    for o in await db.scalars(select(RestaurantOrderLineOption).where(RestaurantOrderLineOption.line_id.in_(lines)).order_by(RestaurantOrderLineOption.position)):
        out.setdefault(o.line_id, []).append(schemas.Picked(name=o.name, name_en=o.name_en))
    return out


async def open_orders(db: AsyncSession, user: User, branch_id: uuid.UUID) -> schemas.OrdersOut:
    await branch(db, user, branch_id)
    rows = (await db.scalars(select(RestaurantOrder).where(RestaurantOrder.branch_id == branch_id, RestaurantOrder.closed_at.is_(None))
                             .order_by(RestaurantOrder.opened_at, RestaurantOrder.number))).all()
    return schemas.OrdersOut(now=clock.now(), orders=await _out(db, rows))


async def open_order(db: AsyncSession, user: User, order_id: uuid.UUID) -> RestaurantOrder:
    """An order that is still open, held until the change is saved: two people on one order wait for each other."""
    order = await db.scalar(select(RestaurantOrder).where(RestaurantOrder.id == order_id).with_for_update())
    if order is None:
        raise NotFoundError(NO_ORDER)
    await must_change(db, user, order.branch_id, missing=NO_ORDER, what="الطلب ده")
    if order.closed_at:
        raise ConflictError(CLOSED)
    return order


async def one(db: AsyncSession, order: RestaurantOrder) -> schemas.OrderOut:
    return (await _out(db, [order]))[0]


# ── Sending ─────────────────────────────────────────────────────────────────────────────────────

async def _place(db: AsyncSession, user: User, data: schemas.SendIn) -> RestaurantOrder | None:
    """The order the lines go on: this one, or the one its table already has. None: a new one."""
    if data.table_id:
        await must_have(db, TABLES, data.branch_id)
        # Held, so two waiters who open one table at the same moment write on one order.
        table = await record(db, user, RestaurantHallTable, data.table_id, NO_TABLE, "الترابيزة دي")
        if table.branch_id != data.branch_id:
            raise ConflictError("الترابيزة دي في فرع تاني.")
    if await db.scalar(select(RestaurantOrder.id).where(RestaurantOrder.id == data.id)):
        order = await open_order(db, user, data.id)
        if order.branch_id != data.branch_id:
            raise ConflictError("الطلب ده في فرع تاني.")
        return order
    if not data.table_id or data.apart:
        return None
    return await db.scalar(select(RestaurantOrder).where(RestaurantOrder.table_id == data.table_id, RestaurantOrder.closed_at.is_(None))
                           .order_by(RestaurantOrder.opened_at).limit(1).with_for_update())


async def _priced(db: AsyncSession, branch_id: uuid.UUID, lines: list[schemas.LineIn], samples: bool) -> dict[uuid.UUID, tuple[Product, Decimal, list[RestaurantOption]]]:
    """Each line's dish, what one costs, and its options in their order. NotSent with every line that can't go."""
    wanted = {x.product_id for x in lines}
    dishes = {p.id: p for p in await db.scalars(select(Product).join(RestaurantDish, RestaurantDish.product_id == Product.id).where(Product.id.in_(wanted), Product.is_active))}
    out = set(await db.scalars(select(RestaurantSoldOut.product_id).where(RestaurantSoldOut.branch_id == branch_id, RestaurantSoldOut.product_id.in_(wanted))))
    offered: dict[uuid.UUID, list[RestaurantOptionGroup]] = {}
    for product_id, group in (await db.execute(select(RestaurantDishOption.product_id, RestaurantOptionGroup)
                                               .join(RestaurantOptionGroup, RestaurantOptionGroup.id == RestaurantDishOption.group_id)
                                               .where(RestaurantDishOption.product_id.in_(wanted)).order_by(RestaurantDishOption.position))).all():
        offered.setdefault(product_id, []).append(group)
    choices = {o.id: o for o in await db.scalars(select(RestaurantOption).where(RestaurantOption.id.in_({o for x in lines for o in x.options}), RestaurantOption.archived.is_(False)))}

    priced, wrong = {}, []
    for x in lines:
        dish, groups = dishes.get(x.product_id), offered.get(x.product_id, [])
        options = [choices[o] for o in dict.fromkeys(x.options) if o in choices]
        many = {g.id: sum(o.group_id == g.id for o in options) for g in groups}
        price = dish.retail_price + sum((o.price for o in options), Decimal(0)) if dish else None
        why = None
        if dish is None:
            why = "gone"
        elif dish.id in out:
            why = "sold_out"
        elif dish.retail_price <= 0:
            why = "no_price"
        elif len(options) < len(set(x.options)) or any(o.group_id not in many for o in options) \
                or any(many[g.id] < g.at_least or (g.at_most is not None and many[g.id] > g.at_most) for g in groups):
            why = "options"
        elif x.price is not None and x.price != price:
            why = "price"
        elif dish.is_demo and not samples:
            why = "sample"
        if why:
            wrong.append(schemas.Unsent(id=x.id, why=why, name=dish and dish.name, price=price if why == "price" else None))
        else:
            order = {g.id: i for i, g in enumerate(groups)}
            priced[x.id] = (dish, price, sorted(options, key=lambda o: (order[o.group_id], o.position)))
    if wrong:
        raise NotSent(wrong)
    return priced


async def price(db: AsyncSession, user: User, data: schemas.PriceIn) -> Owed:
    """What these lines come to, before anything is sent."""
    await branch(db, user, data.branch_id)
    priced = await _priced(db, data.branch_id, data.lines, data.samples)
    lines = [RestaurantOrderLine(product_id=priced[x.id][0].id, qty=x.qty.quantize(_GRAMS), price=priced[x.id][1], state="sent") for x in data.lines]
    less = Discount(data.discount.kind, data.discount.value) if data.discount else None
    due = (await owed(db, {data.id: lines}, {data.id: less}))[data.id]
    if less:
        await may_give(db, user, less, due.before)
    return due


async def may_give(db: AsyncSession, user: User, less: Discount, dishes: Decimal) -> Decimal:
    """His role's maximum in percent, as at the till, or the refusal."""
    if less.of(dishes) > dishes:
        raise BusinessError("الخصم أكبر من إجمالي الفاتورة")
    await discounts.check(db, [("", dishes, Decimal(0))], less.of(dishes), user)
    return await discounts.limit_of(db, user)


async def set_discount(db: AsyncSession, user: User, order: RestaurantOrder, data: schemas.DiscountIn | None) -> None:
    """Give the bill a discount, change it, or take it off: whoever does is the one who answers for it. The caller commits."""
    lines = await db.scalars(select(RestaurantOrderLine).where(RestaurantOrderLine.order_id == order.id))
    dishes = (await owed(db, {order.id: list(lines)}, {}))[order.id].before
    was = given(order)
    if data is None:
        if was is None:
            return
        if await discounts.limit_of(db, user) <= 0:
            raise BusinessError("الخصم ده محتاج مدير يغيّره.")
        order.discount_kind = order.discount_value = order.discount_limit = order.discount_by = order.discount_at = None
    else:
        less = Discount(data.kind, data.value)
        order.discount_limit = await may_give(db, user, less, dishes)
        order.discount_kind, order.discount_value = less
        order.discount_by, order.discount_at = user.full_name, clock.now()
    said = {"was": f"{was.of(dishes):.2f}" if was else None, "off": f"{given(order).of(dishes):.2f}" if data else None, "kind": data.kind if data else None,
            "value": str(data.value) if data else None, "printed": order.bill_printed}
    await audit_log(db, "restaurant_order", "discount" if data else "discount_off", user.id, user.full_name, order.id, said,
                    f"خصم {said['off']} على حساب طلب {order.number}" if data else f"شال خصم {said['was']} من حساب طلب {order.number}", branch_id=order.branch_id)


async def give(db: AsyncSession, user: User, order_id: uuid.UUID, data: schemas.DiscountIn | None) -> schemas.OrderOut:
    order = await open_order(db, user, order_id)
    if order.paid_at:
        raise ConflictError("الطلب ده اتدفع. الخصم بعد الدفع بيبقى مرتجع من فاتورته.")
    await set_discount(db, user, order, data)
    await db.commit()
    return await one(db, order)


async def _makers(db: AsyncSession, branch_id: uuid.UUID, dishes: Iterable[Product]) -> dict[uuid.UUID, RestaurantStation]:
    """Who makes each dish in the branch: its own station, else its section's, else the main one."""
    stations = {s.id: s for s in await db.scalars(select(RestaurantStation).where(RestaurantStation.branch_id == branch_id, RestaurantStation.archived.is_(False))
                                               .with_for_update(read=True))}  # none is taken away before its tickets are written
    main = next((s for s in stations.values() if s.main), None)
    if main is None or main.how is None:
        raise ConflictError("قول الأول الطلبات توصل المطبخ إزاي، من «أماكن التجهيز».")
    items = (await db.scalars(select(RestaurantStationItem).where(RestaurantStationItem.branch_id == branch_id))).all()
    dish_at = {i.product_id: i.station_id for i in items if i.product_id}
    section_at = {i.category_id: i.station_id for i in items if i.category_id}
    return {d.id: stations.get(dish_at.get(d.id) or section_at.get(d.category_id), main) for d in dishes}


async def _number(db: AsyncSession, branch_id: uuid.UUID, day) -> int:
    # Held without stopping sales, which only point at the branch.
    await db.execute(select(Warehouse.id).where(Warehouse.id == branch_id).with_for_update(key_share=True))
    return (await db.scalar(select(func.max(RestaurantOrder.number)).where(RestaurantOrder.branch_id == branch_id, RestaurantOrder.day == day)) or 0) + 1


async def send(db: AsyncSession, user: User, data: schemas.SendIn) -> schemas.OrderOut:
    order = await write(db, user, data)
    await db.commit()
    return await one(db, order)


async def write(db: AsyncSession, user: User, data: schemas.SendIn) -> RestaurantOrder:
    """What is new goes on the order, and each station is told what it has to make, all of it or none. The caller commits."""
    await branch(db, user, data.branch_id)
    # The same order sent twice at once: the second waits, then finds the first's lines.
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"restaurant_order:{data.id}"})
    known = {x.id: x.order_id for x in await db.scalars(select(RestaurantOrderLine).where(RestaurantOrderLine.id.in_([x.id for x in data.lines])))}
    new = list({x.id: x for x in data.lines if x.id not in known}.values())
    if not new:  # the same press again, after an answer that never came
        order = await db.get(RestaurantOrder, next(iter(known.values())))
        await must_change(db, user, order.branch_id, missing=NO_ORDER, what="الطلب ده")
        return order
    order = await _place(db, user, data)
    if order is not None and order.paid_at:
        raise ConflictError("الطلب ده اتدفع. ابدأ طلب جديد للي زاد.")
    priced = await _priced(db, data.branch_id, new, data.samples)
    makers = await _makers(db, data.branch_id, {d.id: d for d, *_ in priced.values()}.values())
    moment, added = clock.now(), order is not None
    if order is None:
        day = clock.today()
        order = RestaurantOrder(id=data.id, branch_id=data.branch_id, kind="table" if data.table_id else "takeaway", table_id=data.table_id, day=day,
                                number=await _number(db, data.branch_id, day), waiter_id=user.id, opened_at=moment, call_out=None if data.table_id else data.call_out or None)
        db.add(order)
    order.people = data.people or order.people
    order.bill_asked_at = None  # they want more
    await db.flush()
    tickets: dict[uuid.UUID, tuple[RestaurantStation, RestaurantTicket, list[paper.Dish]]] = {}
    rows: list[RestaurantTicketLine] = []
    for place, x in enumerate(new):
        dish, price, options = priced[x.id]
        station = makers[dish.id]
        made = station.how == "none"  # whoever took the order makes it: nobody to tell, nothing to wait for
        line = RestaurantOrderLine(id=x.id, order_id=order.id, product_id=dish.id, name=dish.name, name_en=dish.name_en, qty=x.qty.quantize(_GRAMS), price=price, note=x.note or None,
                                   state="handed" if made else "sent", sent_at=moment, sent_by=user.id, position=place)
        db.add(line)
        await db.flush()
        db.add_all(RestaurantOrderLineOption(line_id=x.id, option_id=o.id, name=o.name, name_en=o.name_en, price=o.price, position=i) for i, o in enumerate(options))
        if not made:
            if station.id not in tickets:
                tickets[station.id] = (station, RestaurantTicket(id=uuid.uuid4(), order_id=order.id, station_id=station.id, added=added, sent_at=moment), [])
                db.add(tickets[station.id][1])
            _, ticket, dishes = tickets[station.id]
            dishes.append((line, options))
            rows.append(RestaurantTicketLine(ticket_id=ticket.id, line_id=x.id))
    await db.flush()
    db.add_all(rows)
    for station, ticket, dishes in tickets.values():
        await paper.sent(db, user, order, station, ticket, dishes)
    await settle(db, order)
    return order


# ── After it is sent ────────────────────────────────────────────────────────────────────────────

async def settle(db: AsyncSession, order: RestaurantOrder) -> None:
    """The order's own facts, from its lines: handed over, cancelled, closed."""
    await db.flush()
    states = set(await db.scalars(select(RestaurantOrderLine.state).where(RestaurantOrderLine.order_id == order.id))) - {"cancelled"}
    moment = clock.now()
    order.handed_over_at = (order.handed_over_at or moment) if states == {"handed"} else None
    held = states or (await shares.of(db, [order.id]))[order.id].paid  # a table that paid and then had everything cancelled waits for its money
    order.cancelled_at = None if held else moment
    order.closed_at = moment if order.cancelled_at or (order.paid_at and order.handed_over_at) else None


async def _on_paper(db: AsyncSession, orders: list[uuid.UUID]) -> list[tuple[RestaurantTicket, uuid.UUID]]:
    """The lines being made where orders arrive on paper, with their ticket. Nobody presses «جاهز» there, so carrying them is
    what finishes them."""
    rows = await db.execute(select(RestaurantTicket, RestaurantOrderLine.id).join(RestaurantStation, RestaurantStation.id == RestaurantTicket.station_id)
                            .join(RestaurantTicketLine, RestaurantTicketLine.ticket_id == RestaurantTicket.id)
                            .join(RestaurantOrderLine, RestaurantOrderLine.id == RestaurantTicketLine.line_id)
                            .where(RestaurantTicket.order_id.in_(orders), RestaurantStation.how == "paper", RestaurantOrderLine.state == "sent"))
    return [(t, line) for t, line in rows.all()]


async def carried(db: AsyncSession, user: User, order: RestaurantOrder, ready: bool = True) -> None:
    """What is on paper reached them and, with `ready`, what the kitchen finished."""
    printed = await _on_paper(db, [order.id])
    for x in await db.scalars(select(RestaurantOrderLine).where(RestaurantOrderLine.order_id == order.id, or_(
            RestaurantOrderLine.id.in_([line for _, line in printed]), RestaurantOrderLine.state == "ready" if ready else false()))):
        x.state = "handed"
    for ticket, _ in printed:
        ticket.done_at, ticket.done_by = clock.now(), user.id


async def hand_over(db: AsyncSession, user: User, order_id: uuid.UUID) -> schemas.OrderOut:
    """«الأكل وصلهم»: what is ready reached them."""
    order = await open_order(db, user, order_id)
    await carried(db, user, order)
    await settle(db, order)
    await db.commit()
    return await one(db, order)


async def set_call_out(db: AsyncSession, user: User, order_id: uuid.UUID, call_out: str | None) -> schemas.OrderOut:
    """Putting right the name or the phone of an order that is taken away."""
    order = await open_order(db, user, order_id)
    if order.table_id:
        raise ConflictError("الطلب ده على ترابيزة.")
    order.call_out = call_out or None
    await db.commit()
    return await one(db, order)


async def ask_bill(db: AsyncSession, user: User, order_id: uuid.UUID, asked: bool) -> schemas.OrderOut:
    order = await open_order(db, user, order_id)
    order.bill_asked_at = (order.bill_asked_at or clock.now()) if asked else None
    await db.commit()
    return await one(db, order)


async def cancel(db: AsyncSession, user: User, order_id: uuid.UUID, line_id: uuid.UUID, data: schemas.CancelIn) -> schemas.OrderOut:
    """Something the kitchen has, with a reason and a name. Part of a line is split off as a line of its own, on the same ticket."""
    done = await db.scalar(select(RestaurantOrder).join(RestaurantOrderLine, RestaurantOrderLine.order_id == RestaurantOrder.id).where(
        RestaurantOrder.id == order_id, RestaurantOrderLine.id.in_({data.id, line_id}), RestaurantOrderLine.state == "cancelled"))
    if done is not None:  # the same press again
        await must_change(db, user, done.branch_id, missing=NO_ORDER, what="الطلب ده")
        return await one(db, done)
    order = await open_order(db, user, order_id)
    if order.paid_at:
        raise ConflictError("الطلب ده اتدفع. رجّع الصنف من الفاتورة.")
    line = await db.scalar(select(RestaurantOrderLine).where(RestaurantOrderLine.id == line_id, RestaurantOrderLine.order_id == order.id).with_for_update())
    if line is None:
        raise NotFoundError("الصنف ده مش على الطلب.")
    many = (data.qty or line.qty).quantize(_GRAMS)
    if many > line.qty:
        raise ConflictError(f"على الطلب {line.qty.normalize():f} بس من «{line.name}».")
    if many < line.qty:
        part = RestaurantOrderLine(id=data.id, order_id=order.id, product_id=line.product_id, name=line.name, name_en=line.name_en, qty=many, price=line.price, note=line.note,
                                   state=line.state, sent_at=line.sent_at, sent_by=line.sent_by, position=line.position)
        line.qty -= many
        db.add(part)
        await db.flush()
        for o in (await db.scalars(select(RestaurantOrderLineOption).where(RestaurantOrderLineOption.line_id == line.id))).all():
            db.add(RestaurantOrderLineOption(line_id=part.id, option_id=o.option_id, name=o.name, name_en=o.name_en, price=o.price, position=o.position))
        for ticket in (await db.scalars(select(RestaurantTicketLine.ticket_id).where(RestaurantTicketLine.line_id == line.id))).all():
            db.add(RestaurantTicketLine(ticket_id=ticket, line_id=part.id))
        line = part
    making = line.state == "sent"
    line.state, line.cancelled_at, line.cancelled_by, line.cancel_reason = "cancelled", clock.now(), user.id, data.reason
    if making:
        await paper.cancelled(db, user, order, line, (await picked(db, [line.id])).get(line.id, []))
    await audit_log(db, "restaurant_order", "cancel_line", user.id, user.full_name, order.id,
                    {"line": str(line.id), "name": line.name, "qty": str(many), "amount": str(amount(line)), "reason": data.reason, "bill_printed": order.bill_printed},
                    f"إلغاء {many.normalize():f} {line.name} من طلب {order.number}{' بعد ما الحساب اتطبع' if order.bill_printed else ''}: {data.reason}", branch_id=order.branch_id)
    await settle(db, order)
    await db.commit()
    return await one(db, order)
