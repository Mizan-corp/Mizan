"""Appointments: what is free, one person for one time however many ask at once, turns, holds and steps."""
import asyncio
import os
import uuid
from datetime import UTC, date, datetime, time, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import text

from app.activities.general.modules.scheduling import service as S
from app.activities.general.modules.scheduling import week
from app.db.base import AsyncSessionLocal
from app.platform.tenancy import clock
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from app.platform.tenancy.models import Tenant
from tests.test_query_counts import count_queries

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

MONDAY = date(2027, 1, 4)
NINE = datetime.combine(MONDAY, time(9), clock.TZ)
KEY = "a-visitors-own-secret"


def at(hour: int, minute: int = 0, day: date = MONDAY) -> datetime:
    return datetime.combine(day, time(hour, minute), clock.TZ)


@pytest.fixture(autouse=True)
async def _clean(monkeypatch):
    from app.db.base import engine
    await engine.dispose()
    monkeypatch.setattr(clock, "now", lambda: NINE)
    yield
    await engine.dispose()
    current_tenant_id.set(None)


class Shop:
    """A workspace with two branches, and `run(fn)`: one call in a transaction of its own, as a request is."""

    async def run(self, fn, *args, **kw):
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, self.id)
            out = await fn(s, *args, **kw)
            await s.commit()
            return out

    async def sql(self, sql: str, **params):
        async with AsyncSessionLocal() as s:
            await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            result = await s.execute(text(sql), {"t": self.id, **params})
            rows = result.all() if result.returns_rows else None
            await s.commit()
            return rows

    async def person(self, name: str = "د. سارة", *, starts=time(10), ends=time(12), weekday: int = 0, kind: str = "person", hours: bool = True, **stretch):
        who = await self.run(S.save_resource, kind=kind, name=name)
        if hours:
            await self.hours(who, starts=starts, ends=ends, weekday=weekday, **stretch)
        return who

    async def hours(self, who, *, starts=time(10), ends=time(12), weekday: int = 0, **stretch):
        if not stretch.get("by_turn"):
            stretch.setdefault("slot_minutes", 30)
        return await self.run(S.save_hours, resource_id=who.id, weekday=weekday, starts=starts, ends=ends, **stretch)

    async def free(self, day: date = MONDAY, **kw) -> list[str]:
        out = await self.run(S.free_times, first=day, last=day, **kw)
        return [f"{t.start:%H:%M}" for t in out.times]

    async def turns(self, day: date = MONDAY, **kw):
        return (await self.run(S.free_times, first=day, last=day, **kw)).turns

    async def book(self, who=None, start: datetime | None = None, name: str = "منى", **kw):
        return await self.run(S.book, name=name, by=None, resource_id=who and who.id, start=start, **kw)


@pytest.fixture
async def shop():
    s = Shop()
    s.id = uuid.uuid4()
    async with AsyncSessionLocal() as db:
        db.add(Tenant(id=s.id, name="Scheduling", slug=f"sch-{s.id.hex[:8]}", status="active", active_modules=["scheduling"]))
        await db.commit()
    s.old, s.new = uuid.uuid4(), uuid.uuid4()
    for b, name in ((s.old, "الدقي"), (s.new, "المعادي")):
        await s.sql("INSERT INTO warehouses (id, tenant_id, code, name, warehouse_type, is_active) VALUES (:i, :t, :c, :n, 'showroom', true)",
                    i=b, c=b.hex[:8], n=name)
    return s


async def refused(call, kind=HTTPException) -> str:
    with pytest.raises(kind) as e:
        await call
    return e.value.detail


# ── What is free ──────────────────────────────────────────────────────────────

async def test_free_times_are_the_hours_less_what_is_booked_past_or_off(shop, monkeypatch):
    who = await shop.person()
    assert await shop.free() == ["10:00", "10:30", "11:00", "11:30"]
    assert await shop.free(MONDAY + timedelta(days=1)) == []
    await shop.book(who, at(10, 30))
    assert await shop.free() == ["10:00", "11:00", "11:30"]
    assert await shop.free(minutes=60) == ["11:00"]  # an hour doesn't fit in the half that is left at ten
    await shop.run(S.close, starts_at=at(11, 30), ends_at=at(15), by=None, resource_id=who.id)
    assert await shop.free() == ["10:00", "11:00"]
    monkeypatch.setattr(clock, "now", lambda: at(10, 5))
    assert await shop.free() == ["11:00"]


async def test_a_service_is_offered_only_with_those_who_do_it(shop):
    sara, omar = await shop.person(), await shop.person("د. عمر")
    product = uuid.uuid4()
    await shop.sql("INSERT INTO products (id, tenant_id, name, kind, unit, retail_price, wholesale_price, cost_price, is_active) "
                   "VALUES (:i, :t, 'تنضيف', 'service', 'خدمة', 300, 300, 0, true)", i=product)
    service = await shop.run(S.save_service, product_id=product, minutes=60, resource_ids=[sara.id])
    free = await shop.run(S.free_times, first=MONDAY, last=MONDAY, service_id=service.id)
    assert {t.resource_id for t in free.times} == {sara.id}
    assert [f"{t.start:%H:%M}" for t in free.times] == ["10:00", "10:30", "11:00"]
    booked = await shop.book(sara, at(10), service_id=service.id)
    assert booked.ends_at - booked.starts_at == timedelta(hours=1)
    again = await shop.run(S.save_service, product_id=product, minutes=45, resource_ids=[omar.id])
    assert again.id == service.id
    free = await shop.run(S.free_times, first=MONDAY, last=MONDAY, service_id=service.id)
    assert {t.resource_id for t in free.times} == {omar.id}


async def test_an_evening_that_passes_midnight_is_one_day(shop):
    who = await shop.person(starts=time(23), ends=time(1))
    assert await shop.free() == ["23:00", "23:30", "00:00", "00:30"]
    late = await shop.book(who, at(0, 30, MONDAY + timedelta(days=1)))
    assert late.day == MONDAY
    assert [r.booking.id for r in await shop.run(S.day, MONDAY)] == [late.id]
    assert await refused(shop.book(who, at(0, 45, MONDAY + timedelta(days=1)))) == "المعاد ده بره مواعيد العمل."


def test_hours_on_the_nights_the_clocks_change():
    # Egypt goes back an hour at midnight after the last Thursday of October.
    start, end = week.on_day(time(22), time(2), date(2026, 10, 29))
    assert end - start == timedelta(hours=5)
    assert week.on_day(time(10), time(12), date(2026, 10, 30)) == (datetime(2026, 10, 30, 8, tzinfo=UTC), datetime(2026, 10, 30, 10, tzinfo=UTC))


async def test_one_question_costs_the_same_for_one_doctor_and_for_forty(shop):
    async def cost() -> int:
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, shop.id)
            with count_queries() as seen:
                await S.free_times(s, first=MONDAY, last=MONDAY + timedelta(days=30))
            return len(seen)

    await shop.person()
    one = await cost()
    for n in range(40):
        await shop.person(f"د. {n}")
    assert await cost() == one


async def test_the_day_is_one_query_with_names_and_rooms(shop):
    room = await shop.run(S.save_resource, kind="room", name="عيادة ١", warehouse_id=shop.old)
    who = await shop.person(warehouse_id=shop.old, place_id=room.id)
    await shop.book(who, at(11), "هدى")
    await shop.book(None, None, "كريم", status=S.ARRIVED, warehouse_id=shop.new)
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, shop.id)
        with count_queries() as seen:
            rows = await S.day(s, MONDAY)
    assert len(seen) == 1
    assert [(r.booking.name, r.resource, r.places) for r in rows] == [("هدى", "د. سارة", ["عيادة ١"]), ("كريم", None, [])]
    assert [r.booking.name for r in await shop.run(S.day, MONDAY, warehouse_ids=[shop.old])] == ["هدى"]


# ── One time, one booking ─────────────────────────────────────────────────────

async def test_many_who_ask_for_one_time_at_once_get_one_booking(shop):
    room = await shop.run(S.save_resource, kind="room", name="عيادة ١")
    who = await shop.person(starts=time(0), ends=time(0), place_id=room.id)
    for n in range(12):
        start = at(10) + timedelta(minutes=30 * n)
        out = await asyncio.gather(*(shop.book(who, start, f"مريض {i}") for i in range(4)), return_exceptions=True)
        assert sum(isinstance(o, S.JustTaken) for o in out) == 3, out
    kept, = await shop.sql("SELECT count(*) FROM scheduling_bookings WHERE tenant_id = :t")
    assert kept[0] == 12


async def test_the_database_itself_refuses_two_at_one_time(shop):
    who = await shop.person()
    await shop.book(who, at(10))
    other = await shop.book(who, at(11))
    with pytest.raises(Exception, match="scheduling_no_double_booking"):
        await shop.sql("UPDATE scheduling_booking_resources SET during = tstzrange(:a, :b) WHERE tenant_id = :t AND booking_id = :i",
                       a=at(10, 15), b=at(10, 45), i=other.id)


async def test_a_doctor_is_never_in_two_branches_at_once(shop):
    who = await shop.person(warehouse_id=shop.old)
    assert "10:00 لـ 12:00" in await refused(shop.hours(who, starts=time(11), ends=time(13), warehouse_id=shop.new))
    await shop.hours(who, starts=time(12), ends=time(14), warehouse_id=shop.new)
    assert await shop.free(warehouse_id=shop.new) == ["12:00", "12:30", "13:00", "13:30"]
    here = await shop.book(who, at(10))
    assert here.warehouse_id == shop.old
    assert await refused(shop.book(who, at(10), minutes=30, warehouse_id=shop.new, outside_hours=True), S.JustTaken)


async def test_a_room_two_doctors_share_is_taken_by_one(shop):
    room = await shop.run(S.save_resource, kind="room", name="عيادة ١")
    sara, omar = await shop.person(place_id=room.id), await shop.person("د. عمر", hours=False)
    await shop.book(sara, at(10))
    assert await refused(shop.book(omar, at(10), minutes=30, place_id=room.id), S.JustTaken)
    assert (await shop.book(omar, at(10, 30), minutes=30, place_id=room.id)).starts_at == at(10, 30)  # back to back
    assert await shop.free(resource_id=sara.id) == ["11:00", "11:30"]


async def test_someone_inside_can_squeeze_a_person_in(shop):
    who = await shop.person()
    first = await shop.book(who, at(10))
    second = await shop.book(who, at(10), "هدى", squeeze=True)
    assert second.squeezed and first.id != second.id
    assert await shop.free() == ["10:30", "11:00", "11:30"]


async def test_the_same_request_twice_is_one_booking(shop):
    who = await shop.person()
    both = await asyncio.gather(*(shop.book(who, at(10), key="tap-1") for _ in range(2)))
    assert both[0].id == both[1].id == (await shop.book(who, at(10), key="tap-1")).id


async def test_a_booking_stays_inside_the_hours_unless_someone_chose_otherwise(shop):
    who, free_hand = await shop.person(), await shop.person("د. ليلى", hours=False)
    assert await refused(shop.book(who, at(14), minutes=30)) == "المعاد ده بره مواعيد العمل."
    assert (await shop.book(who, at(14), minutes=30, outside_hours=True)).day == MONDAY
    assert (await shop.book(free_hand, at(14), minutes=30)).starts_at == at(14)  # nobody wrote her hours
    await shop.run(S.close, starts_at=at(0), ends_at=at(23), by=None, warehouse_id=None)
    assert await refused(shop.book(free_hand, at(15), minutes=30)) == "المعاد ده في وقت إجازة."
    assert await refused(shop.book(who, at(10), "  ")) == "اكتب الاسم."


# ── By turn ───────────────────────────────────────────────────────────────────

async def test_a_number_is_given_once_even_after_it_is_cancelled_or_moved(shop):
    who = await shop.person(hours=False)
    h = await shop.hours(who, starts=time(18), ends=time(22), by_turn=True)
    other = await shop.hours(who, starts=time(18), ends=time(22), weekday=1, by_turn=True)
    assert await shop.free() == []
    turn = {"hours_id": h.id, "day": MONDAY}
    many = await asyncio.gather(*(shop.book(name=f"مريض {i}", **turn) for i in range(6)))
    assert sorted(b.turn for b in many) == [1, 2, 3, 4, 5, 6]
    last = max(many, key=lambda b: b.turn)
    moved = await shop.run(S.move, last.id, by=None, hours_id=other.id, day=MONDAY + timedelta(days=1))
    assert (moved.id, moved.turn, moved.history[-1]["moved"]["turn"]) == (last.id, 1, 6)
    seventh = await shop.book(**turn)
    assert seventh.turn == 7
    await shop.run(S.set_status, seventh.id, S.CANCELLED, by=None)
    assert (await shop.book(**turn)).turn == 8


async def test_a_full_day_by_turn_says_so(shop):
    who = await shop.person(hours=False)
    h = await shop.hours(who, starts=time(18), ends=time(22), by_turn=True, most=2)
    turn = {"hours_id": h.id, "day": MONDAY}
    first = await shop.book(**turn)
    assert [t.left for t in await shop.turns()] == [1]
    await shop.book(**turn)
    assert await shop.turns() == []
    assert "العدد اكتمل" in await refused(shop.book(**turn), S.Full)
    assert (await shop.book(**turn, squeeze=True)).turn == 3
    await shop.run(S.set_status, first.id, S.CANCELLED, by=None)
    assert await refused(shop.book(hours_id=h.id, day=MONDAY + timedelta(days=1))) == "مفيش شغل في اليوم ده."


# ── A visitor's hold ──────────────────────────────────────────────────────────

async def test_a_hold_keeps_the_time_and_ends_by_itself(shop, monkeypatch):
    who, five = await shop.person(), timedelta(minutes=5)
    await shop.run(S.hold, key=KEY, resource_id=who.id, start=at(10), lasts=five)
    assert await shop.free() == ["10:30", "11:00", "11:30"]
    assert await refused(shop.run(S.hold, key=KEY + "-2", resource_id=who.id, start=at(10), lasts=five), S.JustTaken)
    assert await shop.run(S.day, MONDAY) == []
    await shop.run(S.hold, key=KEY, resource_id=who.id, start=at(11), lasts=five)  # he chose another time: the first is free
    assert await shop.free() == ["10:00", "10:30", "11:30"]

    monkeypatch.setattr(clock, "now", lambda: NINE + timedelta(minutes=6))
    assert "11:00" in await shop.free()
    await shop.book(who, at(11), "هدى")
    assert "مابقاش محجوز لك" in await refused(shop.book(name="منى", hold=KEY), S.JustTaken)


async def test_a_slow_visitor_still_gets_a_time_nobody_took(shop, monkeypatch):
    who = await shop.person()
    held = await shop.run(S.hold, key=KEY, resource_id=who.id, start=at(10), lasts=timedelta(minutes=5))
    monkeypatch.setattr(clock, "now", lambda: NINE + timedelta(minutes=20))
    booked = await shop.book(name="منى", phone="01000000000", hold=KEY, status=S.REQUESTED, source="site")
    assert (booked.id, booked.status, booked.starts_at, booked.hold_until) == (held.id, S.REQUESTED, at(10), None)
    assert (await shop.book(name="منى", hold=KEY)).id == held.id  # sent twice
    assert await refused(shop.run(S.hold, key=KEY, resource_id=who.id, start=at(9, 30), lasts=timedelta(minutes=5)), S.JustTaken)


async def test_only_an_offered_time_can_be_held(shop):
    who = await shop.person()
    for start in (at(10, 7), at(8), at(12)):
        assert await refused(shop.run(S.hold, key=KEY, resource_id=who.id, start=start, lasts=timedelta(minutes=5)), S.JustTaken)


# ── Steps and moves ───────────────────────────────────────────────────────────

async def test_steps_go_forward_and_a_mistake_is_undone(shop):
    b = await shop.book(await shop.person(), at(10))
    async def to(status, **kw):
        return await shop.run(S.set_status, b.id, status, by=None, **kw)

    assert (await to(S.ARRIVED)).arrived_at == NINE
    assert (await to(S.BOOKED)).arrived_at is None
    for status in (S.ARRIVED, S.STARTED, S.DONE):
        assert (await to(status)).status == status
    assert "ومينفعش يبقى محجوز" in await refused(to(S.BOOKED))
    assert "10:00" in await shop.free()  # it's over: the time is free again
    done = await to(S.DONE)
    assert [e["status"] for e in done.history] == [S.BOOKED, S.ARRIVED, S.BOOKED, S.ARRIVED, S.STARTED, S.DONE]
    assert S.since(done) == datetime.fromisoformat(done.history[-1]["at"])


async def test_a_late_patient_is_let_in_though_his_time_was_given_away(shop):
    who = await shop.person()
    late, gone = await shop.book(who, at(10)), await shop.book(who, at(11))
    await shop.run(S.set_status, late.id, S.NO_SHOW, by=None)
    await shop.run(S.set_status, gone.id, S.CANCELLED, by=None, reason="سافر")
    await shop.book(who, at(10), "هدى")
    await shop.book(who, at(11), "كريم")
    here = await shop.run(S.set_status, late.id, S.ARRIVED, by=None)
    assert (here.status, here.squeezed) == (S.ARRIVED, True)
    assert await refused(shop.run(S.set_status, gone.id, S.BOOKED, by=None), S.JustTaken)
    assert (await shop.run(S.set_status, gone.id, S.BOOKED, by=None, squeeze=True)).squeezed


async def test_moving_keeps_the_booking_and_says_where_it_was(shop):
    who = await shop.person()
    a, b = await shop.book(who, at(10)), await shop.book(who, at(11))
    assert await refused(shop.run(S.move, a.id, by=None, start=at(11)), S.JustTaken)
    same = await shop.run(S.get, a.id)
    assert (same.starts_at, len(same.history)) == (at(10), 1)
    assert "10:15" not in await shop.free()
    moved = await shop.run(S.move, a.id, by=None, start=at(10, 15), reason="هيتأخر")  # over its own old time
    assert (moved.id, moved.starts_at, moved.ends_at) == (a.id, at(10, 15), at(10, 45))
    assert moved.history[-1]["reason"] == "هيتأخر" and moved.history[-1]["moved"]["starts_at"].startswith("2027-01-04T08:00")
    await shop.run(S.set_status, b.id, S.NO_SHOW, by=None)
    again = await shop.run(S.move, b.id, by=None, start=at(11, 30))  # he didn't come, and is given another time
    assert (again.id, again.status, again.starts_at) == (b.id, S.BOOKED, at(11, 30))
    assert await shop.free() == ["11:00"]
    await shop.run(S.set_status, b.id, S.STARTED, by=None)
    assert "مينفعش يتنقل" in await refused(shop.run(S.move, b.id, by=None, start=at(11)))


async def test_time_off_says_who_is_already_booked_in_it(shop):
    who = await shop.person(warehouse_id=shop.old)
    evening = await shop.hours(who, starts=time(18), ends=time(22), by_turn=True, warehouse_id=shop.old)
    timed, early = await shop.book(who, at(11)), await shop.book(who, at(10))
    turn = await shop.book(hours_id=evening.id, day=MONDAY)
    closure, inside = await shop.run(S.close, starts_at=at(11), ends_at=at(23), by=None, warehouse_id=shop.old)
    assert {b.id for b in inside} == {timed.id, turn.id} and early.id not in {b.id for b in inside}
    assert await shop.turns() == []
    assert (await shop.run(S.get, timed.id)).status == S.BOOKED
    _, elsewhere = await shop.run(S.close, starts_at=at(11), ends_at=at(23), by=None, warehouse_id=shop.new)
    assert elsewhere == []
    await shop.run(S.reopen, closure.id)
    assert len(await shop.turns()) == 1


async def test_a_module_gives_its_own_record_and_the_booking_one_id(shop):
    mine, who = uuid.uuid4(), await shop.person()
    room = await shop.run(S.save_resource, resource_id=uuid.uuid4(), kind="room", name="عيادة ١")
    booked = await shop.book(who, at(10), booking_id=mine, place_id=room.id)
    assert booked.id == mine and await shop.run(S.places, booked) == [room.id]
    stranger = uuid.uuid4()
    assert set(await shop.run(S.find, [mine, room.id, who.id, stranger])) == {mine, room.id, who.id}
    await shop.run(S.forget, [mine])
    assert await shop.run(S.find, [mine]) == {} and "10:00" in await shop.free()


async def test_someone_who_is_booked_by_name_is_one_person(shop):
    first = await shop.run(S.person, name="د. هشام")
    assert (await shop.run(S.person, name=" د. هشام ")).id == first.id
    assert (await shop.run(S.person, name="د. عمر")).id != first.id


async def test_forgetting_sample_bookings_takes_only_the_names_nothing_is_left_of(shop):
    invented, busy = await shop.run(S.person, name="د. هشام"), await shop.run(S.person, name="د. عمر")
    gone = [(await shop.book(p, at(10), minutes=20)).id for p in (invented, busy)]
    await shop.book(busy, at(12), minutes=20)
    await shop.run(S.forget, gone, who_too=True)
    assert set(await shop.run(S.find, [invented.id, busy.id, *gone])) == {busy.id}


async def test_hours_that_stop_keep_their_bookings(shop):
    who = await shop.person(hours=False)
    h = await shop.hours(who)
    kept = await shop.book(who, at(10))
    assert (await shop.run(S.hours_at, who.id, at(11, 45)))[0].id == h.id
    await shop.run(S.stop_hours, h.id)
    assert await shop.free() == [] and await shop.run(S.hours_at, who.id, at(11)) is None
    assert (await shop.run(S.get, kept.id)).status == S.BOOKED


# ── On its own ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("has", [["repairs"], ["repairs", "scheduling"]])
async def test_the_shapes_page_never_shows_it_on_or_off(has):
    from tests.test_work_shape import _shop
    page = await (await _shop(*has)).call("GET", "/shape")
    shown = {s["name"] for one in page["lines"] for s in (one, *one["inside"])}
    assert "repairs" in shown and "scheduling" not in shown and not page["changes"]


# ── Another shop ──────────────────────────────────────────────────────────────

async def test_another_shops_rows_are_out_of_reach(shop):
    who = await shop.person()
    mine = await shop.book(who, at(10))
    other = Shop()
    other.id = uuid.uuid4()
    async with AsyncSessionLocal() as db:
        db.add(Tenant(id=other.id, name="Other", slug=f"sch-{other.id.hex[:8]}", status="active", active_modules=["scheduling"]))
        await db.commit()
    assert await other.free() == []
    assert await refused(other.book(who, at(11)))
    assert await refused(other.run(S.set_status, mine.id, S.CANCELLED, by=None)) == "الحجز مش موجود."
    assert await refused(other.book(None, None, warehouse_id=shop.old))
    assert await refused(other.run(S.save_hours, resource_id=who.id, weekday=0, starts=time(1), ends=time(2)))
