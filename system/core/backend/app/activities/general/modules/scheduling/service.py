"""Appointments: what a module that books people calls. It answers one question: who or what is free, when, for how long.

Every function works in the caller's transaction and commits nothing, so a module saves its own record with the booking.
Two bookings for one time are refused by the database (`scheduling_no_double_booking`), never by a check here: the one who
comes second gets `JustTaken`, and is shown the free times again.

A module with a record of its own for the same thing (the clinic's appointment, its room, a doctor's hours) may give both one
id: `save_resource`, `save_hours` and `book` make the row with the id they are given.
"""
from __future__ import annotations

import hashlib
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import and_, delete, exists, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import Range, aggregate_order_by
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.scheduling import week
from app.activities.general.modules.scheduling.models import (
    ARRIVED,
    BOOKED,
    CANCELLED,
    DONE,
    HELD,
    LIVE,
    NO_SHOW,
    REQUESTED,
    STARTED,
    SchedulingBooking,
    SchedulingBookingResource,
    SchedulingClosure,
    SchedulingHours,
    SchedulingResource,
    SchedulingService,
    SchedulingServiceResource,
)
from app.core.exceptions import BusinessError, ConflictError, NotFoundError
from app.framework.events import notify
from app.platform.tenancy import clock
from app.platform.tenancy.context import bound_tenant_id

LONGEST_LOOK = 92  # days in one question
STEPS = {
    REQUESTED: (BOOKED, ARRIVED, CANCELLED),
    BOOKED: (ARRIVED, STARTED, DONE, CANCELLED, NO_SHOW),
    ARRIVED: (STARTED, DONE, BOOKED, CANCELLED),
    STARTED: (DONE, ARRIVED),
    DONE: (STARTED,),
    CANCELLED: (BOOKED,),
    NO_SHOW: (ARRIVED, BOOKED),
}
WORDS = {REQUESTED: "مستني تأكيد", BOOKED: "محجوز", ARRIVED: "وصل", STARTED: "بدأ", DONE: "خلص", CANCELLED: "ملغي", NO_SHOW: "ماجاش"}
# PostgreSQL's codes: the rule against double booking, and the deadlock two people booking one time can end in.
TAKEN, TWICE = ("23P01", "40P01"), "23505"


class JustTaken(ConflictError):
    """The time isn't free any more. Show the free times again."""

    def __init__(self, detail: str = "المعاد ده اتحجز. اختار معاد تاني."):
        super().__init__(detail)


class Full(JustTaken):
    def __init__(self):
        super().__init__("العدد اكتمل في اليوم ده. اختار يوم تاني.")


@dataclass(frozen=True)
class FreeTime:
    resource_id: uuid.UUID
    place_id: uuid.UUID | None
    warehouse_id: uuid.UUID | None
    day: date
    start: datetime
    end: datetime
    hours_id: uuid.UUID


@dataclass(frozen=True)
class FreeTurn:
    """A stretch that works by turn, on a day. `start` is when it opens; nobody is told a time of his own."""
    hours_id: uuid.UUID
    resource_id: uuid.UUID
    warehouse_id: uuid.UUID | None
    day: date
    start: datetime
    left: int | None  # None: no limit


@dataclass(frozen=True)
class Free:
    times: list[FreeTime] = field(default_factory=list)
    turns: list[FreeTurn] = field(default_factory=list)


@dataclass(frozen=True)
class DayRow:
    booking: SchedulingBooking
    resource: str | None
    places: list[str]
    product_id: uuid.UUID | None  # the service's; its name is the product's


@dataclass(frozen=True)
class _When:
    """Where a booking goes, once it's allowed there."""
    day: date
    warehouse_id: uuid.UUID | None
    resource_id: uuid.UUID | None
    span: week.Span | None = None
    takes: tuple[uuid.UUID, ...] = ()
    hours_id: uuid.UUID | None = None
    turn: int | None = None


# ── Who can be booked, and when ───────────────────────────────────────────────

async def save_resource(db: AsyncSession, *, kind: str, name: str, resource_id: uuid.UUID | None = None, warehouse_id: uuid.UUID | None = None,
                        user_id: uuid.UUID | None = None, active: bool = True) -> SchedulingResource:
    if not (name := name.strip()):
        raise BusinessError("اكتب الاسم.")
    await _ours(db, warehouses=warehouse_id, users=user_id)
    row = await _find(db, SchedulingResource, resource_id) or SchedulingResource(id=resource_id or uuid.uuid4())
    row.kind, row.name, row.warehouse_id, row.user_id, row.active = kind, name, warehouse_id, user_id, active
    db.add(row)
    await db.flush()
    await notify("scheduling.resource_changed", db, resource=row)
    return row


async def person(db: AsyncSession, *, name: str, user_id: uuid.UUID | None = None) -> SchedulingResource:
    """Someone who can be booked, made the first time he is: a user of the shop, or a name when he isn't one."""
    mine = (SchedulingResource.user_id == user_id) if user_id else and_(SchedulingResource.user_id.is_(None), SchedulingResource.name == name.strip())
    find = select(SchedulingResource).where(SchedulingResource.kind == "person", mine).order_by(SchedulingResource.created_at).limit(1)
    if row := (await db.execute(find)).scalar_one_or_none():
        return row
    try:
        async with db.begin_nested():
            return await save_resource(db, kind="person", name=name, user_id=user_id)
    except DBAPIError as e:
        if _code(e) != TWICE:
            raise
        return (await db.execute(find)).scalar_one()  # two asked for him at once


async def save_service(db: AsyncSession, *, product_id: uuid.UUID, minutes: int, resource_ids: Iterable[uuid.UUID], active: bool = True) -> SchedulingService:
    """How long a service takes, and who does it: exactly these people."""
    await _ours(db, products=product_id)
    who = {(await _resource(db, r, stopped_too=True)).id for r in set(resource_ids)}
    row = (await db.execute(select(SchedulingService).where(SchedulingService.product_id == product_id))).scalar_one_or_none()
    row = row or SchedulingService(product_id=product_id)
    row.minutes, row.active = minutes, active
    db.add(row)
    await db.flush()
    await db.execute(delete(SchedulingServiceResource).where(
        SchedulingServiceResource.tenant_id == bound_tenant_id(), SchedulingServiceResource.service_id == row.id))
    db.add_all(SchedulingServiceResource(service_id=row.id, resource_id=r) for r in who)
    await db.flush()
    return row


async def save_hours(db: AsyncSession, *, resource_id: uuid.UUID, weekday: int, starts: time, ends: time, hours_id: uuid.UUID | None = None,
                     warehouse_id: uuid.UUID | None = None, place_id: uuid.UUID | None = None, by_turn: bool = False,
                     slot_minutes: int | None = None, most: int | None = None, active: bool = True) -> SchedulingHours:
    """One stretch of the week. A person, or a room, isn't in two stretches at once."""
    await _ours(db, warehouses=warehouse_id)
    ids = sorted({resource_id, place_id} - {None})
    await db.execute(select(SchedulingResource.id).where(SchedulingResource.id.in_(ids)).order_by(SchedulingResource.id).with_for_update(key_share=True))
    await _resource(db, resource_id)
    place = await _resource(db, place_id) if place_id else None
    if place and place.warehouse_id and warehouse_id and place.warehouse_id != warehouse_id:
        raise BusinessError(f"«{place.name}» في فرع تاني.")
    if active:
        others = (await db.execute(select(SchedulingHours).where(
            SchedulingHours.active, SchedulingHours.id != (hours_id or uuid.uuid4()),
            or_(SchedulingHours.resource_id.in_(ids), SchedulingHours.place_id.in_(ids))))).scalars()
        for h in others:
            if week.same_hours((weekday, starts, ends), (h.weekday, h.starts, h.ends)):
                raise ConflictError(f"المواعيد دي داخلة في مواعيد تانية، من {h.starts:%H:%M} لـ {h.ends:%H:%M}.")
    row = await _find(db, SchedulingHours, hours_id) or SchedulingHours(id=hours_id or uuid.uuid4(), given={})
    row.resource_id, row.place_id, row.warehouse_id = resource_id, place_id, warehouse_id or (place.warehouse_id if place else None)
    row.weekday, row.starts, row.ends, row.active = weekday, starts, ends, active
    row.by_turn, row.slot_minutes, row.most = by_turn, None if by_turn else slot_minutes, most if by_turn else None
    db.add(row)
    await db.flush()
    await notify("scheduling.hours_changed", db, hours=row)
    return row


async def stop_hours(db: AsyncSession, hours_id: uuid.UUID) -> None:
    """Nobody is booked in them from now on. The bookings already there stay."""
    if row := await _find(db, SchedulingHours, hours_id):
        row.active = False
        await db.flush()
        await notify("scheduling.hours_changed", db, hours=row)


async def close(db: AsyncSession, *, starts_at: datetime, ends_at: datetime, by: uuid.UUID | None, resource_id: uuid.UUID | None = None,
                warehouse_id: uuid.UUID | None = None, reason: str | None = None) -> tuple[SchedulingClosure, list[SchedulingBooking]]:
    """Time off, and the bookings already in it. They stay as they are: whoever asked decides about each."""
    if ends_at <= starts_at:
        raise BusinessError("نهاية الإجازة لازم تكون بعد بدايتها.")
    await _ours(db, warehouses=warehouse_id)
    if resource_id:
        await _resource(db, resource_id, stopped_too=True)
    row = SchedulingClosure(starts_at=starts_at, ends_at=ends_at, resource_id=resource_id, warehouse_id=warehouse_id, reason=reason, created_by=by)
    db.add(row)
    await db.flush()
    span = (starts_at, ends_at)
    q = (select(SchedulingBooking, SchedulingHours).outerjoin(SchedulingHours, SchedulingHours.id == SchedulingBooking.hours_id)
         .where(SchedulingBooking.status.in_((REQUESTED, BOOKED)),
                SchedulingBooking.day.between(clock.local_date(starts_at) - timedelta(days=1), clock.local_date(ends_at)))
         .order_by(SchedulingBooking.day, SchedulingBooking.starts_at, SchedulingBooking.turn))
    if resource_id:
        q = q.where(or_(SchedulingBooking.resource_id == resource_id, SchedulingBooking.id.in_(
            select(SchedulingBookingResource.booking_id).where(SchedulingBookingResource.resource_id == resource_id))))
    if warehouse_id:
        q = q.where(SchedulingBooking.warehouse_id == warehouse_id)
    inside = []
    for b, h in (await db.execute(q)).all():
        its = (b.starts_at, b.ends_at) if b.starts_at else week.on_day(h.starts, h.ends, b.day) if h else None
        if its and week.overlap(its, span):
            inside.append(b)
    return row, inside


async def reopen(db: AsyncSession, closure_id: uuid.UUID) -> None:
    await db.execute(delete(SchedulingClosure).where(SchedulingClosure.tenant_id == bound_tenant_id(), SchedulingClosure.id == closure_id))


# ── What is free ──────────────────────────────────────────────────────────────

async def free_times(db: AsyncSession, *, first: date, last: date, service_id: uuid.UUID | None = None, resource_id: uuid.UUID | None = None,
                     warehouse_id: uuid.UUID | None = None, minutes: int | None = None, moving: uuid.UUID | None = None,
                     past_too: bool = False) -> Free:
    """What can be booked from one day to another: the times, and the stretches that work by turn. `moving` is a booking
    being moved, whose own time counts as free. `past_too` is for someone inside who writes down who came at ten."""
    if (last - first).days > LONGEST_LOOK:
        raise BusinessError("اختار مدة أقصر من 3 شهور.")
    who = select(SchedulingResource.id).where(SchedulingResource.active)
    if service_id:
        service = await _service(db, service_id)
        minutes = minutes or service.minutes
        who = who.where(SchedulingResource.id.in_(
            select(SchedulingServiceResource.resource_id).where(SchedulingServiceResource.service_id == service.id)))
    if resource_id:
        who = who.where(SchedulingResource.id == resource_id)
    now = clock.now()
    stretches = [s for s in await _stretches(db, (await db.execute(who)).scalars().all(), first, last)
                 if warehouse_id in (None, s.warehouse_id) or s.warehouse_id is None]
    if not stretches:
        return Free()
    everyone = {i for s in stretches for i in (s.hours.resource_id, s.hours.place_id) if i}
    whole = (min(s.span[0] for s in stretches), max(s.span[1] for s in stretches))
    busy: dict[uuid.UUID, list[week.Span]] = {}
    taken = (select(SchedulingBookingResource.resource_id, SchedulingBookingResource.during)
             .join(SchedulingBooking, SchedulingBooking.id == SchedulingBookingResource.booking_id)
             .where(SchedulingBookingResource.resource_id.in_(everyone), SchedulingBookingResource.takes_time,
                    SchedulingBookingResource.during.overlaps(Range(*whole)),
                    or_(SchedulingBooking.status != HELD, SchedulingBooking.hold_until > now),
                    SchedulingBooking.id != (moving or uuid.uuid4())))
    for rid, during in (await db.execute(taken)).all():
        busy.setdefault(rid, []).append((during.lower, during.upper))
    used = await _used_turns(db, [s.hours.id for s in stretches if s.hours.by_turn], first, last, moving)

    free = Free()
    for s in stretches:
        h = s.hours
        if h.by_turn:
            left = None if h.most is None else max(h.most - used.get((h.id, s.day), 0), 0)
            if left != 0 and s.open and s.open[-1][1] > now:
                free.turns.append(FreeTurn(h.id, h.resource_id, s.warehouse_id, s.day, s.open[0][0].astimezone(clock.TZ), left))
            continue
        length = minutes or h.slot_minutes
        if not length:
            raise BusinessError("اختار الخدمة أو مدة المعاد.")
        blocked = s.closed + busy.get(h.resource_id, []) + (busy.get(h.place_id, []) if h.place_id else [])
        for at in week.starts_in(s.span, length, h.slot_minutes or length, blocked, s.span[0] if past_too else now):
            free.times.append(FreeTime(h.resource_id, h.place_id, s.warehouse_id, s.day, at.astimezone(clock.TZ),
                                       (at + timedelta(minutes=length)).astimezone(clock.TZ), h.id))
    free.times.sort(key=lambda t: (t.start, str(t.resource_id)))
    free.turns.sort(key=lambda t: (t.start, str(t.resource_id)))
    return free


@dataclass(frozen=True)
class _Stretch:
    hours: SchedulingHours
    warehouse_id: uuid.UUID | None
    day: date
    span: week.Span
    closed: list[week.Span]

    @property
    def open(self) -> list[week.Span]:
        return week.without(self.span, self.closed)


async def _stretches(db: AsyncSession, resource_ids: Sequence[uuid.UUID], first: date, last: date) -> list[_Stretch]:
    """Every stretch of these people that begins on one of these days, with the time off that falls in it."""
    if not resource_ids or last < first:
        return []
    hours = (await db.execute(select(SchedulingHours, SchedulingResource.warehouse_id)
                              .join(SchedulingResource, SchedulingResource.id == SchedulingHours.resource_id)
                              .where(SchedulingHours.active, SchedulingHours.resource_id.in_(resource_ids)))).all()
    closures = await _closures(db, week.on_day(time(0), time(0), first)[0], week.on_day(time(0), time(0), last + timedelta(days=1))[1])
    out = []
    for n in range((last - first).days + 1):
        d = first + timedelta(days=n)
        for h, home in hours:
            if h.weekday != d.weekday():
                continue
            span, branch = week.on_day(h.starts, h.ends, d), h.warehouse_id or home
            out.append(_Stretch(h, branch, d, span, _off(closures, (h.resource_id, h.place_id), branch, span)))
    return out


async def _closures(db: AsyncSession, start: datetime, end: datetime) -> Sequence[SchedulingClosure]:
    return (await db.execute(select(SchedulingClosure).where(SchedulingClosure.ends_at > start, SchedulingClosure.starts_at < end))).scalars().all()


def _off(closures: Iterable[SchedulingClosure], who: tuple, branch: uuid.UUID | None, span: week.Span) -> list[week.Span]:
    """The time off in a span: the person's, the room's, the branch's or everyone's."""
    return [(c.starts_at, c.ends_at) for c in closures if week.overlap((c.starts_at, c.ends_at), span) and (
        c.resource_id in who if c.resource_id else c.warehouse_id in (None, branch))]


async def _used_turns(db: AsyncSession, hours_ids: list[uuid.UUID], first: date, last: date, but: uuid.UUID | None = None) -> dict:
    if not hours_ids:
        return {}
    rows = await db.execute(select(SchedulingBooking.hours_id, SchedulingBooking.day, func.count()).where(
        SchedulingBooking.hours_id.in_(hours_ids), SchedulingBooking.day.between(first, last), SchedulingBooking.turn.is_not(None),
        SchedulingBooking.status.not_in((CANCELLED, NO_SHOW)), SchedulingBooking.id != (but or uuid.uuid4()),
    ).group_by(SchedulingBooking.hours_id, SchedulingBooking.day))
    return {(h, d): n for h, d, n in rows.all()}


# ── Booking ───────────────────────────────────────────────────────────────────

async def hold(db: AsyncSession, *, key: str, resource_id: uuid.UUID, start: datetime, lasts: timedelta, service_id: uuid.UUID | None = None,
               minutes: int | None = None, warehouse_id: uuid.UUID | None = None) -> SchedulingBooking:
    """Keep a free time for a visitor while he writes his name. `key` is his own secret, 16 characters or more: he has one
    hold at a time, so choosing another time lets the first one go. It ends by itself after `lasts`."""
    if len(key) < 16:
        raise BusinessError("المعاد ماتحجزش. افتح الصفحة تاني وجرّب.")
    mine = (await db.execute(select(SchedulingBooking).where(SchedulingBooking.hold_key == _hash(key)).with_for_update())).scalar_one_or_none()
    if mine and mine.status != HELD:
        raise JustTaken
    day = clock.local_date(start)
    free = await free_times(db, first=day - timedelta(days=1), last=day, service_id=service_id, resource_id=resource_id,
                            warehouse_id=warehouse_id, minutes=minutes, moving=mine.id if mine else None)
    slot = next((t for t in free.times if t.start == start), None)
    if slot is None:
        raise JustTaken
    until = clock.now() + lasts
    if mine:
        if mine.starts_at == slot.start and mine.ends_at == slot.end and mine.resource_id == resource_id:
            mine.hold_until = until
            await db.flush()
            return mine
        await db.delete(mine)
        await db.flush()
    when = _When(slot.day, slot.warehouse_id, resource_id, (slot.start, slot.end), _takes(resource_id, slot.place_id))
    row = SchedulingBooking(status=HELD, hold_key=_hash(key), hold_until=until, service_id=service_id, source="site", history=[])
    return await _write(db, row, when, twice=SchedulingBooking.hold_key == _hash(key))


async def book(db: AsyncSession, *, name: str, by: uuid.UUID | None, status: str = BOOKED, phone: str | None = None, customer_id: uuid.UUID | None = None,
               service_id: uuid.UUID | None = None, resource_id: uuid.UUID | None = None, place_id: uuid.UUID | None = None,
               warehouse_id: uuid.UUID | None = None, start: datetime | None = None, minutes: int | None = None,
               hours_id: uuid.UUID | None = None, day: date | None = None, source: str | None = None, note: str | None = None,
               outside_hours: bool = False, squeeze: bool = False, key: str | None = None, hold: str | None = None,
               booking_id: uuid.UUID | None = None) -> SchedulingBooking:
    """Book a time (`start`), a turn (`hours_id` and `day`), or a day alone: a walk-in, or a day asked for on the site.

    `by` is who books, None for a visitor. `hold` is the key of his hold, and `key` the request's own id: either one sent
    twice is one booking. `outside_hours` and `squeeze` are for someone inside who chose to: `squeeze` puts this booking on
    top of another, or past the most a stretch takes by turn."""
    if not (name := name.strip()):
        raise BusinessError("اكتب الاسم.")
    if status not in (REQUESTED, BOOKED, ARRIVED):
        raise ValueError(status)
    if key and (done := (await db.execute(select(SchedulingBooking).where(SchedulingBooking.request_key == key))).scalar_one_or_none()):
        return done
    await _ours(db, customers=customer_id, warehouses=warehouse_id)
    booked_for = {"name": name, "phone": phone, "customer_id": customer_id, "note": note, "source": source, "created_by": by, "request_key": key}
    if hold:
        row = (await db.execute(select(SchedulingBooking).where(SchedulingBooking.hold_key == _hash(hold)).with_for_update())).scalar_one_or_none()
        if row is None:
            raise JustTaken("المعاد ده مابقاش محجوز لك. اختار معاد تاني.")
        if row.status != HELD:
            return row
        for column, value in booked_for.items():
            setattr(row, column, value)
        _step(row, status, by)
        row.hold_until = None
        await db.flush()
        await notify("scheduling.booking_changed", db, booking=row, before=None)
        return row
    when = await _when(db, resource_id=resource_id, place_id=place_id, warehouse_id=warehouse_id, service_id=service_id, start=start, minutes=minutes,
                       hours_id=hours_id, day=day, outside_hours=outside_hours, squeeze=squeeze)
    row = SchedulingBooking(id=booking_id or uuid.uuid4(), **booked_for, service_id=service_id, history=[])
    _step(row, status, by)
    row = await _write(db, row, when, squeeze=squeeze, twice=SchedulingBooking.request_key == key if key else None)
    await notify("scheduling.booking_changed", db, booking=row, before=None)
    return row


async def move(db: AsyncSession, booking_id: uuid.UUID, *, by: uuid.UUID | None, start: datetime | None = None, minutes: int | None = None,
               hours_id: uuid.UUID | None = None, day: date | None = None, resource_id: uuid.UUID | None = None, place_id: uuid.UUID | None = None,
               warehouse_id: uuid.UUID | None = None, reason: str | None = None, outside_hours: bool = False, squeeze: bool = False) -> SchedulingBooking:
    """The same booking at another time, turn or day, with the same person unless another is named. One that was cancelled,
    or whose person didn't come, is booked again by it."""
    row = await get(db, booking_id, lock=True)
    before = row.status
    if before not in (REQUESTED, BOOKED, ARRIVED, CANCELLED, NO_SHOW):
        raise BusinessError(f"الحجز {WORDS.get(row.status, '')}، ومينفعش يتنقل.")
    resource_id = resource_id or row.resource_id
    if before in LIVE and hours_id and (hours_id, day) == (row.hours_id, row.day):
        return row
    if start and row.starts_at and not minutes:
        minutes = int((row.ends_at - row.starts_at).total_seconds() // 60)
    await _ours(db, warehouses=warehouse_id)
    when = await _when(db, resource_id=resource_id, place_id=place_id, warehouse_id=warehouse_id, service_id=row.service_id, start=start, minutes=minutes,
                       hours_id=hours_id, day=day, outside_hours=outside_hours, squeeze=squeeze, moving=row.id)
    was = {"day": row.day.isoformat(), "starts_at": row.starts_at and row.starts_at.isoformat(), "turn": row.turn,
           "hours_id": row.hours_id and str(row.hours_id), "resource_id": row.resource_id and str(row.resource_id)}
    row = await _write(db, row, when, squeeze=squeeze, history=[*row.history, _entry(by, moved=was, reason=reason)])
    if before not in (REQUESTED, BOOKED):
        _step(row, BOOKED, by)
        await db.flush()
    await notify("scheduling.booking_changed", db, booking=row, before=before, moved=was)
    return row


async def set_status(db: AsyncSession, booking_id: uuid.UUID, status: str, *, by: uuid.UUID | None, reason: str | None = None,
                     squeeze: bool = False) -> SchedulingBooking:
    """The next step, or one step back when it was pressed by mistake. A booking that was over takes its time again: if
    someone has it now that is `JustTaken`, except for a person who is already here."""
    row = await get(db, booking_id, lock=True)
    before = row.status
    if status == before:
        return row
    if status not in STEPS.get(before, ()):
        raise BusinessError(f"الحجز {WORDS.get(before, 'لسه بيتكتب')}، ومينفعش يبقى {WORDS.get(status, status)}.")
    if before in LIVE and status not in LIVE:
        await _take_time(db, row, False)
    elif before not in LIVE and row.starts_at and not row.squeezed:
        try:
            async with db.begin_nested():
                await _end_old_holds(db, row.id, (row.starts_at, row.ends_at))
                await _take_time(db, row, not squeeze)
        except DBAPIError as e:
            if _code(e) not in TAKEN:
                raise
            if status == BOOKED:
                raise JustTaken from e
            squeeze = True
        await db.refresh(row)
        row.squeezed = squeeze
    _step(row, status, by, reason)
    await db.flush()
    await notify("scheduling.booking_changed", db, booking=row, before=before)
    return row


async def get(db: AsyncSession, booking_id: uuid.UUID, *, lock: bool = False) -> SchedulingBooking:
    q = select(SchedulingBooking).where(SchedulingBooking.id == booking_id)
    row = (await db.execute(q.with_for_update().execution_options(populate_existing=True) if lock else q)).scalar_one_or_none()
    if row is None:
        raise NotFoundError("الحجز مش موجود.")
    return row


async def forget(db: AsyncSession, booking_ids: Iterable[uuid.UUID], *, who_too: bool = False) -> None:
    """Delete bookings, because whoever they were for is deleted: a booking holds a name and a phone. Never to cancel one.
    `who_too` is for sample data: who they were with goes as well, when he is only a name and nothing else is his."""
    tid = bound_tenant_id()
    mine = and_(SchedulingBooking.tenant_id == tid, SchedulingBooking.id.in_(list(booking_ids)))
    who = list((await db.execute(select(SchedulingBooking.resource_id).where(mine).distinct())).scalars()) if who_too else []
    await db.execute(delete(SchedulingBooking).where(mine))
    if who:
        R = SchedulingResource
        used = (SchedulingBookingResource, SchedulingHours, SchedulingClosure, SchedulingServiceResource)
        await db.execute(delete(R).where(R.tenant_id == tid, R.id.in_(who), R.kind == "person", R.user_id.is_(None),
                                         *(~exists().where(m.resource_id == R.id) for m in used)))


async def find(db: AsyncSession, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, SchedulingResource | SchedulingHours | SchedulingBooking]:
    """The person, room, hours or booking with each of these ids, of those that are here."""
    ids, found = list(ids), {}
    if ids:
        for m in (SchedulingResource, SchedulingHours, SchedulingBooking):
            found.update({r.id: r for r in (await db.execute(select(m).where(m.id.in_(ids)))).scalars()})
    return found


async def resource(db: AsyncSession, resource_id: uuid.UUID) -> SchedulingResource:
    """A person or a room, also one that is stopped."""
    return await _resource(db, resource_id, stopped_too=True)


def since(booking: SchedulingBooking) -> datetime | None:
    """When a booking came to the status it has. None for one that was copied here with its status."""
    return next((datetime.fromisoformat(h["at"]) for h in reversed(booking.history) if h.get("status") == booking.status), None)


async def places(db: AsyncSession, booking: SchedulingBooking) -> list[uuid.UUID]:
    """The rooms or chairs a booking is in."""
    return list((await db.execute(select(SchedulingBookingResource.resource_id).where(
        SchedulingBookingResource.booking_id == booking.id, SchedulingBookingResource.resource_id.is_distinct_from(booking.resource_id)))).scalars())


async def hours_at(db: AsyncSession, resource_id: uuid.UUID, start: datetime) -> tuple[SchedulingHours, datetime] | None:
    """The stretch by time that someone works in then, and when it began."""
    local = clock.local_date(start)
    s = next((s for s in await _stretches(db, [resource_id], local - timedelta(days=1), local) if not s.hours.by_turn and s.span[0] <= start < s.span[1]), None)
    return (s.hours, s.span[0]) if s else None


async def has_hours(db: AsyncSession, resource_id: uuid.UUID) -> bool:
    """Whether anyone wrote his hours. If not, he can be booked at any time."""
    return bool(await db.scalar(select(SchedulingHours.id).where(SchedulingHours.resource_id == resource_id, SchedulingHours.active).limit(1)))


async def day(db: AsyncSession, on: date, *, warehouse_ids: Sequence[uuid.UUID] | None = None, unnamed: bool = False,
              resource_id: uuid.UUID | None = None) -> list[DayRow]:
    """A day's bookings, in one query: those with a time, then by turn, then the walk-ins as they came. `warehouse_ids`
    None is every branch, and `unnamed` adds the bookings that name none."""
    place = (select(func.array_agg(aggregate_order_by(SchedulingResource.name, SchedulingResource.name)))
             .join(SchedulingBookingResource, SchedulingBookingResource.resource_id == SchedulingResource.id)
             .where(SchedulingBookingResource.booking_id == SchedulingBooking.id,
                    SchedulingBookingResource.resource_id.is_distinct_from(SchedulingBooking.resource_id))
             .correlate(SchedulingBooking).scalar_subquery())
    who = select(SchedulingResource.name).where(SchedulingResource.id == SchedulingBooking.resource_id).correlate(SchedulingBooking).scalar_subquery()
    q = (select(SchedulingBooking, who, place, SchedulingService.product_id)
         .outerjoin(SchedulingService, SchedulingService.id == SchedulingBooking.service_id)
         .where(SchedulingBooking.day == on, SchedulingBooking.status != HELD)
         .order_by(SchedulingBooking.starts_at.nulls_last(), SchedulingBooking.turn.nulls_last(), SchedulingBooking.arrived_at, SchedulingBooking.created_at))
    if warehouse_ids is not None:
        named = SchedulingBooking.warehouse_id.in_(warehouse_ids)
        q = q.where(or_(named, SchedulingBooking.warehouse_id.is_(None)) if unnamed else named)
    if resource_id:
        q = q.where(SchedulingBooking.resource_id == resource_id)
    return [DayRow(b, name, places or [], product) for b, name, places, product in (await db.execute(q)).all()]


# ── The parts ─────────────────────────────────────────────────────────────────

async def _when(db: AsyncSession, *, resource_id, place_id, warehouse_id, service_id, start: datetime | None, minutes: int | None,
                hours_id, day: date | None, outside_hours: bool, squeeze: bool, moving: uuid.UUID | None = None) -> _When:
    """Whether it can go there: the hours, the time off, and the most by turn. Not whether the time is free."""
    if hours_id:
        return await _turn(db, hours_id, day or clock.today(), resource_id, squeeze, moving)
    for r in (resource_id, place_id):
        if r:
            await _resource(db, r)
    service = await _service(db, service_id) if service_id else None
    if start is None:
        return _When(day or clock.today(), warehouse_id, resource_id)
    if start.tzinfo is None:
        raise ValueError("a time without its zone")
    local = clock.local_date(start)
    stretches = await _stretches(db, [resource_id] if resource_id else [], local - timedelta(days=1), local)
    here = next((s for s in stretches if not s.hours.by_turn and s.span[0] <= start < s.span[1]
                 and (not warehouse_id or s.warehouse_id in (None, warehouse_id))), None)
    minutes = minutes or (service.minutes if service else None) or (here.hours.slot_minutes if here else None)
    if not minutes:
        raise BusinessError("اختار الخدمة أو مدة المعاد.")
    span = (start.astimezone(UTC), start.astimezone(UTC) + timedelta(minutes=minutes))
    if not outside_hours:
        # Nobody wrote his hours: there is nothing to be outside of.
        if (here is None or span[1] > here.span[1]) and resource_id and await has_hours(db, resource_id):
            raise BusinessError("المعاد ده بره مواعيد العمل.")
        branch = warehouse_id or (here.warehouse_id if here else None)
        if _off(await _closures(db, *span), (resource_id, place_id or (here.hours.place_id if here else None)), branch, span):
            raise BusinessError("المعاد ده في وقت إجازة.")
    return _When(here.day if here else local, warehouse_id or (here.warehouse_id if here else None), resource_id, span,
                 _takes(resource_id, place_id or (here.hours.place_id if here else None)))


async def _turn(db: AsyncSession, hours_id: uuid.UUID, day: date, resource_id, squeeze: bool, moving: uuid.UUID | None) -> _When:
    """The next number of a stretch on a day. The stretch's row is locked, so two people never get one number."""
    h = (await db.execute(select(SchedulingHours).where(SchedulingHours.id == hours_id, SchedulingHours.active, SchedulingHours.by_turn)
                          .with_for_update(key_share=True).execution_options(populate_existing=True))).scalar_one_or_none()
    if h is None or (resource_id and resource_id != h.resource_id):
        raise NotFoundError("المواعيد دي مش موجودة.")
    s = next((s for s in await _stretches(db, [h.resource_id], day, day) if s.hours.id == h.id), None)
    if s is None:
        raise BusinessError("مفيش شغل في اليوم ده.")
    if not s.open:
        raise BusinessError("المعاد ده في وقت إجازة.")
    if h.most is not None and not squeeze and (await _used_turns(db, [h.id], day, day, moving)).get((h.id, day), 0) >= h.most:
        raise Full
    last = await db.scalar(select(func.max(SchedulingBooking.turn)).where(SchedulingBooking.hours_id == h.id, SchedulingBooking.day == day))
    turn = max(last or 0, h.given.get(day.isoformat(), 0)) + 1
    yesterday = (clock.today() - timedelta(days=1)).isoformat()
    h.given = {**{d: n for d, n in h.given.items() if d >= yesterday}, day.isoformat(): turn}
    return _When(day, s.warehouse_id, h.resource_id, hours_id=h.id, turn=turn)


async def _write(db: AsyncSession, row: SchedulingBooking, when: _When, *, squeeze: bool = False, twice=None, history: list | None = None) -> SchedulingBooking:
    """Save the booking and the time it takes, all or nothing. `twice` finds the one the same request already made."""
    try:
        async with db.begin_nested():
            row.day, row.resource_id, row.warehouse_id, row.hours_id, row.turn = when.day, when.resource_id, when.warehouse_id, when.hours_id, when.turn
            row.starts_at, row.ends_at = when.span or (None, None)
            row.squeezed = bool(squeeze and when.span)
            row.history = row.history if history is None else history
            db.add(row)
            await db.flush()
            await db.execute(delete(SchedulingBookingResource).where(
                SchedulingBookingResource.tenant_id == bound_tenant_id(), SchedulingBookingResource.booking_id == row.id))
            db.add_all(SchedulingBookingResource(booking_id=row.id, resource_id=r, during=Range(*when.span), takes_time=False) for r in when.takes)
            await db.flush()
            if when.takes and not squeeze:
                await _end_old_holds(db, row.id, when.span)
                await _take_time(db, row, True)
    except DBAPIError as e:
        if _code(e) in TAKEN:
            raise JustTaken from e
        if _code(e) == TWICE and twice is not None:
            if same := (await db.execute(select(SchedulingBooking).where(twice))).scalar_one_or_none():
                return same
        raise
    return row


async def _take_time(db: AsyncSession, row: SchedulingBooking, on: bool) -> None:
    await db.execute(update(SchedulingBookingResource).where(
        SchedulingBookingResource.tenant_id == bound_tenant_id(), SchedulingBookingResource.booking_id == row.id).values(takes_time=on))


async def _end_old_holds(db: AsyncSession, booking_id: uuid.UUID, span: week.Span) -> None:
    """Holds whose time is up, in the way of this booking. They hold nobody's name, so they are deleted."""
    mine = select(SchedulingBookingResource.resource_id).where(SchedulingBookingResource.booking_id == booking_id)
    in_the_way = select(SchedulingBookingResource.booking_id).where(
        SchedulingBookingResource.resource_id.in_(mine), SchedulingBookingResource.takes_time, SchedulingBookingResource.during.overlaps(Range(*span)))
    await db.execute(delete(SchedulingBooking).where(
        SchedulingBooking.tenant_id == bound_tenant_id(), SchedulingBooking.status == HELD, SchedulingBooking.hold_until <= clock.now(),
        SchedulingBooking.id.in_(in_the_way)).execution_options(synchronize_session=False))


def _step(row: SchedulingBooking, status: str, by: uuid.UUID | None, reason: str | None = None) -> None:
    row.status = status
    if status in (REQUESTED, BOOKED):
        row.arrived_at = None
    elif status in (ARRIVED, STARTED) and row.arrived_at is None:
        row.arrived_at = clock.now()
    row.history = [*row.history, _entry(by, status=status, reason=reason)]


def _entry(by: uuid.UUID | None, **what) -> dict:
    return {"at": clock.now().isoformat(), "by": str(by) if by else None, **{k: v for k, v in what.items() if v is not None}}


def _takes(resource_id: uuid.UUID | None, place_id: uuid.UUID | None) -> tuple[uuid.UUID, ...]:
    return tuple(sorted({resource_id, place_id} - {None}))


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def _code(e: DBAPIError) -> str:
    return str(getattr(e.orig, "sqlstate", None) or getattr(e.orig, "pgcode", None) or "")


async def _find(db: AsyncSession, model, row_id: uuid.UUID | None):
    return (await db.execute(select(model).where(model.id == row_id))).scalar_one_or_none() if row_id else None


async def _resource(db: AsyncSession, resource_id: uuid.UUID, *, stopped_too: bool = False) -> SchedulingResource:
    row = (await db.execute(select(SchedulingResource).where(SchedulingResource.id == resource_id))).scalar_one_or_none()
    if row is None or not (row.active or stopped_too):
        raise NotFoundError("مش موجود أو موقوف. اختار تاني.")
    return row


async def _service(db: AsyncSession, service_id: uuid.UUID) -> SchedulingService:
    row = (await db.execute(select(SchedulingService).where(SchedulingService.id == service_id, SchedulingService.active))).scalar_one_or_none()
    if row is None:
        raise NotFoundError("الخدمة دي مش موجودة أو موقوفة.")
    return row


async def _ours(db: AsyncSession, **ids: uuid.UUID | None) -> None:
    """Each id is a row of this workspace: a foreign key alone would accept another's."""
    for table, row_id in ids.items():
        if row_id and not await db.scalar(text(f"SELECT 1 FROM {table} WHERE id = :id AND tenant_id = :t"), {"id": row_id, "t": bound_tenant_id()}):
            raise NotFoundError("الاختيار ده مش موجود. حدّث الصفحة وجرّب تاني.")
