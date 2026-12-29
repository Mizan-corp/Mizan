"""The clinic's side of the appointments engine (`general/scheduling`).

An appointment and its booking are one record in two tables, with one id. So are a room, and a stretch of a doctor's week.
The engine decides the time, the doctor, the room and the status. The clinic keeps what only a clinic knows: the patient, the
department, the fee and the complaint.

For one release the clinic's old columns of time and status are still written, only here, so going back to the release before
loses nothing. What that release writes meanwhile is new to the engine, or differs from it: `catch_up` puts it right when its day,
its doctor or its room is next looked at, and the clinic's columns win. A row it can't read (an old time in words) stays the clinic's alone, and is shown.
"""
from __future__ import annotations

import logging
import uuid
from datetime import date, datetime, time, timedelta

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.scheduling import service as S
from app.activities.healthcare.modules.clinic import scheduling as sched
from app.activities.healthcare.modules.clinic.models import ClinicAppointment, ClinicDoctorSchedule, ClinicRoom
from app.platform.tenancy.clock import TZ
from app.platform.tenancy.context import bound_tenant_id

log = logging.getLogger(__name__)
STEP = {"scheduled": S.BOOKED, "waiting": S.ARRIVED, "in_consultation": S.STARTED, "completed": S.DONE, "cancelled": S.CANCELLED, "no_show": S.NO_SHOW}
STATUS = {**{step: status for status, step in STEP.items()}, S.REQUESTED: "scheduled"}


def id_of(value) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None


def shared(row_id: str) -> bool:
    """Whether the engine can have this row: its ids are uuids, and a very old clinic row's may not be."""
    return id_of(row_id) is not None


def moment(day: str, slot: str) -> datetime | None:
    """When an appointment starts, or None for one nobody can read."""
    minutes = sched.parse_slot(slot)
    try:
        return None if minutes is None else datetime.combine(date.fromisoformat(day), time(*divmod(minutes, 60)), TZ)
    except ValueError:
        return None


# ── The old columns, written from the engine's rows ───────────────────────────

async def write_down(db: AsyncSession, appt: ClinicAppointment, booking, moved: dict | None = None) -> None:
    if moved:
        appt.rescheduled_from = f"{appt.appointment_date} {appt.time_slot}".strip()
        appt.reschedule_count = (appt.reschedule_count or 0) + 1
        who = await S.resource(db, booking.resource_id) if booking.resource_id else None
        if who and who.user_id != appt.doctor_user_id:
            appt.doctor_user_id, appt.doctor_name = who.user_id, who.name
    if moved or booking.starts_at is None or moment(appt.appointment_date or "", appt.time_slot or "") != booking.starts_at:
        local = booking.starts_at and booking.starts_at.astimezone(TZ)
        appt.appointment_date = (local.date() if local else booking.day).isoformat()
        appt.time_slot = f"{local:%H:%M}" if local else ""
    if room := next(iter(await S.places(db, booking)), None):
        appt.room_id = str(room)
    elif moved:
        appt.room_id = None
    if booking.turn:
        appt.queue_number = booking.turn
    if booking.warehouse_id:
        appt.warehouse_id = booking.warehouse_id
    appt.status = STATUS[booking.status]
    if booking.status == S.CANCELLED and (reason := booking.history[-1].get("reason")):
        appt.cancellation_reason = reason


async def booking_changed(db: AsyncSession, booking, moved: dict | None = None, **_) -> None:
    if appt := await _row(db, ClinicAppointment, booking.id):
        await write_down(db, appt, booking, moved)
        await db.flush()


async def room_changed(db: AsyncSession, resource, **_) -> None:
    if room := await _row(db, ClinicRoom, resource.id):
        room.name, room.active = resource.name, resource.active
        await db.flush()


async def hours_changed(db: AsyncSession, hours, **_) -> None:
    row = await _row(db, ClinicDoctorSchedule, hours.id)
    if row and hours.active:
        who = await S.resource(db, hours.resource_id)
        row.doctor_user_id, row.room_id = who.user_id or row.doctor_user_id, str(hours.place_id) if hours.place_id else None
        row.weekday, row.start_time, row.end_time = hours.weekday, f"{hours.starts:%H:%M}", f"{hours.ends:%H:%M}"
        row.slot_minutes = hours.slot_minutes or row.slot_minutes
    if row:
        row.active = hours.active
        await db.flush()


async def _row(db: AsyncSession, model, row_id: uuid.UUID):
    return (await db.execute(select(model).where(model.id == str(row_id)))).scalar_one_or_none()


async def save_hours(db: AsyncSession, doctor: str, v: dict, hours_id: uuid.UUID | None = None):
    """A stretch of a doctor's week, as the form gave it."""
    await catch_up(db, doctor_id=v["doctor_user_id"], room_id=v["room_id"])
    who = await S.person(db, name=doctor, user_id=v["doctor_user_id"])
    starts, ends = (time.fromisoformat(v[k]) for k in ("start_time", "end_time"))
    return await S.save_hours(db, hours_id=hours_id, resource_id=who.id, place_id=id_of(v["room_id"]) if v["room_id"] else None, weekday=v["weekday"],
                              starts=starts, ends=ends, slot_minutes=v["slot_minutes"], active=v["active"])


# ── What the release before wrote alone ───────────────────────────────────────

async def catch_up(db: AsyncSession, *, doctor_id: uuid.UUID | None = None, day: str | None = None, room_id: str | None = None,
                   appt: ClinicAppointment | None = None) -> bool:
    """Make the engine's rows that are missing, or differ, for a doctor's hours, a day and a room. True when there were any."""
    tid = bound_tenant_id()
    hours = list((await db.execute(select(ClinicDoctorSchedule).where(
        ClinicDoctorSchedule.tenant_id == tid, ClinicDoctorSchedule.doctor_user_id == doctor_id))).scalars()) if doctor_id else []
    appts = [appt] if appt else list((await db.execute(select(ClinicAppointment).where(
        ClinicAppointment.tenant_id == tid, ClinicAppointment.appointment_date == day).order_by(ClinicAppointment.created_at))).scalars()) if day else []
    room_ids = {r for r in (room_id, *(h.room_id for h in hours), *(a.room_id for a in appts)) if r}
    rooms = list((await db.execute(select(ClinicRoom).where(ClinicRoom.tenant_id == tid, ClinicRoom.id.in_(room_ids)))).scalars()) if room_ids else []
    here = await S.find(db, [i for r in (*rooms, *hours, *appts) if (i := id_of(r.id))])
    new = False
    for rows, same, make in ((rooms, _same_room, _room), (hours, _same_hours, _hours), (appts, _same_booking, _booking)):
        for row in rows:
            if (rid := id_of(row.id)) and not (rid in here and same(here[rid], row)):
                try:
                    async with db.begin_nested():
                        new = await make(db, rid, row) or new
                except IntegrityError:  # someone else looked at the same day at the same moment
                    new = True
    return new


def _same_room(room, row: ClinicRoom) -> bool:
    return (room.name, room.active) == (row.name, row.active)


def _same_hours(h, row: ClinicDoctorSchedule) -> bool:
    return (h.weekday, f"{h.starts:%H:%M}", f"{h.ends:%H:%M}", h.slot_minutes, h.place_id, h.active) == (
        row.weekday, row.start_time, row.end_time, row.slot_minutes, id_of(row.room_id) if row.room_id else None, row.active)


def _same_booking(b, row: ClinicAppointment) -> bool:
    start = moment(row.appointment_date, row.time_slot)
    return start is None or row.status not in STEP or (b.starts_at, STATUS.get(b.status)) == (start, row.status)


async def _room(db: AsyncSession, rid: uuid.UUID, row: ClinicRoom) -> bool:
    await S.save_resource(db, resource_id=rid, kind="room", name=row.name, active=row.active)
    return True


async def _hours(db: AsyncSession, rid: uuid.UUID, row: ClinicDoctorSchedule) -> bool:
    starts, ends = sched.parse_slot(row.start_time), sched.parse_slot(row.end_time)
    who = await S.person(db, name=await _name(db, row.doctor_user_id), user_id=row.doctor_user_id)
    try:
        await S.save_hours(db, hours_id=rid, resource_id=who.id, place_id=id_of(row.room_id) if row.room_id else None, weekday=row.weekday,
                           starts=time(*divmod(starts, 60)), ends=time(*divmod(ends, 60)), slot_minutes=row.slot_minutes, active=row.active)
    except HTTPException as e:  # over other hours, or in a room that stopped
        log.warning("Clinic hours %s stay out of scheduling: %s", rid, e.detail)
        return False
    return True


async def _booking(db: AsyncSession, rid: uuid.UUID, row: ClinicAppointment) -> bool:
    start = moment(row.appointment_date, row.time_slot)
    step, reason = STEP.get(row.status), row.cancellation_reason
    if start is None or step is None or not row.patient_name.strip():
        return False
    await S.forget(db, [rid])  # one that differs is made again; who changed it and when is in the audit log
    who = await S.person(db, name=row.doctor_name or "—", user_id=row.doctor_user_id)
    at = await S.hours_at(db, who.id, start)
    room = await S.resource(db, id_of(row.room_id)) if row.room_id else None
    # Two at one time were possible once, and both happened: the second is kept, on top of the first.
    for squeeze in (False, True):
        try:
            await S.book(db, booking_id=rid, name=row.patient_name, by=None, resource_id=who.id, place_id=room.id if room and room.active else None,
                         warehouse_id=row.warehouse_id, start=start, minutes=(at and at[0].slot_minutes) or await sched.default_slot_minutes(db, row.tenant_id),
                         outside_hours=True, squeeze=squeeze)
            break
        except S.JustTaken:
            if squeeze:
                raise
    if step != S.BOOKED:
        await S.set_status(db, rid, step, by=None, reason=reason if step == S.CANCELLED else None)
    return True


async def _name(db: AsyncSession, user_id) -> str:
    from app.activities.healthcare.modules.clinic import service as access
    return next((c["full_name"] for c in await access.clinicians(db, bound_tenant_id()) if c["id"] == str(user_id)), "—")


async def has_booking(db: AsyncSession, appt: ClinicAppointment) -> bool:
    """Whether the engine has this appointment, made now if the release before wrote it. Without one, only its own row changes."""
    await catch_up(db, appt=appt)
    rid = id_of(appt.id)
    return bool(rid and await S.find(db, [rid]))


async def move(db: AsyncSession, appt: ClinicAppointment, known: bool, who: uuid.UUID, to: dict, by: uuid.UUID) -> None:
    """An appointment at another time (`to`, from `where`). One whose old time nobody could read gets its booking now."""
    at = {"by": by, "start": to["start"], "minutes": to["minutes"], "resource_id": who, "place_id": place(to)}
    if known:
        await S.move(db, uuid.UUID(appt.id), **at)
        return
    if not shared(appt.id):
        raise HTTPException(status_code=400, detail="الموعد ده قديم ومينفعش يتنقل. احجز له موعد جديد.")
    was = {"appointment_date": appt.appointment_date, "time_slot": appt.time_slot}
    booking = await S.book(db, booking_id=uuid.UUID(appt.id), name=appt.patient_name, warehouse_id=appt.warehouse_id, **at)
    appt.appointment_date, appt.time_slot = was.values()
    await write_down(db, appt, booking, was)


def place(to: dict) -> uuid.UUID | None:
    return id_of(to["room_id"]) if to["room_id"] else None


# ── Where and how long ────────────────────────────────────────────────────────

async def where(db: AsyncSession, tenant_id, *, who: uuid.UUID, doctor_id, day: str, slot: str, department_id: str | None, room_id: str | None) -> dict:
    """{"start", "minutes", "department_id", "room_id"}. A doctor with hours is booked only at the start of one of their
    times, in the department and the room they are in then; one without is booked at any time."""
    start = moment(day, slot)
    if not await S.has_hours(db, who):
        return {"start": start, "minutes": await sched.default_slot_minutes(db, tenant_id), "department_id": department_id, "room_id": room_id}
    at = await S.hours_at(db, who, start)
    rows = [r for r in (await sched.schedules_for(db, tenant_id, [doctor_id], start.weekday()) if doctor_id else [])
            if not department_id or r.department_id == department_id]
    row = next((r for r in rows if at and r.id == str(at[0].id)), None)
    if row is None:
        hours = "، ".join(f"من {r.start_time} إلى {r.end_time}" for r in rows) or "لا يعمل في هذا اليوم"
        raise HTTPException(status_code=400, detail=f"الوقت خارج جدول الطبيب يوم {sched.WEEKDAYS_AR[start.weekday()]} ({hours})")
    if (start - at[1]) % timedelta(minutes=row.slot_minutes):
        raise HTTPException(status_code=400, detail=f"اختر بداية فترة من جدول الطبيب (كل {row.slot_minutes} دقيقة من {row.start_time})")
    return {"start": start, "minutes": row.slot_minutes, "department_id": row.department_id, "room_id": row.room_id or room_id}


async def slots(db: AsyncSession, tenant_id, doctor_id: uuid.UUID, day: str, department_id: str | None = None) -> list[dict]:
    """The times of a doctor's day, each with whether it is still free."""
    d = sched.parse_date(day)
    rows = [r for r in await sched.schedules_for(db, tenant_id, [doctor_id], d.weekday()) if not department_id or r.department_id == department_id]
    if not rows:
        return []
    who = await S.person(db, name=await _name(db, doctor_id), user_id=doctor_id)
    free = {(str(t.hours_id), t.start) for t in (await S.free_times(db, first=d, last=d, resource_id=who.id, past_too=True)).times}
    rooms = {r.id: r.name for r in (await db.execute(select(ClinicRoom).where(
        ClinicRoom.tenant_id == tenant_id, or_(*(ClinicRoom.id == r.room_id for r in rows))))).scalars()}
    out = []
    for r in rows:
        first, end = sched.parse_slot(r.start_time), sched.parse_slot(r.end_time)
        for t in range(first, end - r.slot_minutes + 1, r.slot_minutes):
            out.append({"time": sched.fmt(t), "minutes": r.slot_minutes, "available": (r.id, moment(day, sched.fmt(t))) in free,
                        "department_id": r.department_id, "room_id": r.room_id, "room_name": rooms.get(r.room_id)})
    return out
