"""Migration 20261229_02: the clinic's rooms, hours and appointments get their rows in `scheduling`, with the same ids, and
scheduling is turned on wherever the clinic is.

It writes with plain SQL and its own copy of how old times were read, so it does the same whatever the code becomes. Nothing in
the clinic's tables changes. A row whose id isn't a uuid, or whose time or date nobody can read, stays the clinic's alone and is
counted in the log. Two appointments that were at one time both keep it: the later one is marked as put on top of the other.
"""
import logging
import re
import uuid
from collections import defaultdict
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

log = logging.getLogger(__name__)
CAIRO = ZoneInfo("Africa/Cairo")
UUID = "'^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$'"
STEP = {"scheduled": "booked", "waiting": "arrived", "in_consultation": "started", "completed": "done", "cancelled": "cancelled", "no_show": "no_show"}
LIVE = ("booked", "arrived", "started")
_SLOT = re.compile(r"^\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.|ص|م|صباحا|صباحًا|مساء|مساءً)?\s*$", re.IGNORECASE)
_PM = ("pm", "p.m.", "م", "مساء", "مساءً")


def _minutes(value: str | None) -> int | None:
    m = _SLOT.match(value or "")
    if not m:
        return None
    hour, minute, mer = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower()
    if mer:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if mer in _PM else 0)
    return hour * 60 + minute if hour < 24 and minute < 60 else None


async def run(db: AsyncSession) -> None:
    await db.execute(text("SET LOCAL lock_timeout = '3s'"))
    await db.execute(text("""
        UPDATE tenants SET active_modules = active_modules || '["scheduling"]'::jsonb
         WHERE (active_modules @> '["clinic"]' OR active_modules @> '["healthcare_clinic"]') AND NOT active_modules @> '["scheduling"]'"""))
    await db.execute(text(f"""
        INSERT INTO scheduling_resources (id, tenant_id, kind, name, active, created_at)
        SELECT id::uuid, tenant_id, 'room', name, active, created_at FROM clinic_rooms WHERE id ~ {UUID}
        ON CONFLICT (id) DO NOTHING"""))
    # A doctor is one person in the shop: the user, or a name from before appointments named one.
    await db.execute(text("""
        INSERT INTO scheduling_resources (tenant_id, kind, name, user_id)
        SELECT DISTINCT d.tenant_id, 'person', left(coalesce(nullif(trim(u.full_name), ''), u.username), 160), u.id
          FROM (SELECT tenant_id, doctor_user_id FROM clinic_doctor_schedules
                UNION SELECT tenant_id, doctor_user_id FROM clinic_appointments WHERE doctor_user_id IS NOT NULL) d
          JOIN users u ON u.id = d.doctor_user_id AND u.tenant_id = d.tenant_id
        ON CONFLICT (tenant_id, user_id) WHERE user_id IS NOT NULL DO NOTHING"""))
    await db.execute(text("""
        INSERT INTO scheduling_resources (tenant_id, kind, name)
        SELECT DISTINCT a.tenant_id, 'person', trim(a.doctor_name) FROM clinic_appointments a
         WHERE a.doctor_user_id IS NULL AND trim(a.doctor_name) <> '' AND NOT EXISTS (
               SELECT 1 FROM scheduling_resources r WHERE r.tenant_id = a.tenant_id AND r.kind = 'person' AND r.user_id IS NULL
                                                      AND r.name = trim(a.doctor_name))"""))
    await db.execute(text(f"""
        INSERT INTO scheduling_hours (id, tenant_id, resource_id, place_id, weekday, starts, ends, slot_minutes, active, created_at)
        SELECT s.id::uuid, s.tenant_id, r.id, p.id, s.weekday, s.start_time::time, s.end_time::time, s.slot_minutes, s.active, s.created_at
          FROM clinic_doctor_schedules s
          JOIN scheduling_resources r ON r.tenant_id = s.tenant_id AND r.user_id = s.doctor_user_id
          LEFT JOIN scheduling_resources p ON p.tenant_id = s.tenant_id AND p.id::text = lower(s.room_id)
         WHERE s.id ~ {UUID} AND s.start_time ~ '^([01][0-9]|2[0-3]):[0-5][0-9]$' AND s.end_time ~ '^([01][0-9]|2[0-3]):[0-5][0-9]$'
           AND s.weekday BETWEEN 0 AND 6 AND s.slot_minutes BETWEEN 1 AND 1440
        ON CONFLICT (id) DO NOTHING"""))
    await _appointments(db)
    left = (await db.execute(text("""
        SELECT (SELECT count(*) FROM clinic_rooms c WHERE NOT EXISTS (SELECT 1 FROM scheduling_resources r WHERE r.id::text = lower(c.id))),
               (SELECT count(*) FROM clinic_doctor_schedules c WHERE NOT EXISTS (SELECT 1 FROM scheduling_hours h WHERE h.id::text = lower(c.id))),
               (SELECT count(*) FROM clinic_appointments c WHERE NOT EXISTS (SELECT 1 FROM scheduling_bookings b WHERE b.id::text = lower(c.id)))"""))).one()
    if any(left):
        log.warning("Clinic rows that couldn't be read stay in the clinic's tables only: %s rooms, %s hours, %s appointments", *left)


async def _appointments(db: AsyncSession) -> None:
    rows = (await db.execute(text(f"""
        SELECT a.id::uuid AS id, a.tenant_id, a.warehouse_id, a.patient_name, p.phone, a.appointment_date, a.time_slot, a.status,
               a.created_at, r.id AS who, k.id AS room, CASE t.sector WHEN 'dental' THEN 30 ELSE 15 END AS usual
          FROM clinic_appointments a
          JOIN tenants t ON t.id = a.tenant_id
          LEFT JOIN clinic_patients p ON p.id = a.patient_id
          LEFT JOIN scheduling_resources r ON r.tenant_id = a.tenant_id AND r.kind = 'person' AND
               (r.user_id = a.doctor_user_id OR (a.doctor_user_id IS NULL AND r.user_id IS NULL AND r.name = trim(a.doctor_name)))
          LEFT JOIN scheduling_resources k ON k.tenant_id = a.tenant_id AND k.kind = 'room' AND k.id::text = lower(a.room_id)
         WHERE a.id ~ {UUID} AND trim(a.patient_name) <> '' AND NOT EXISTS (SELECT 1 FROM scheduling_bookings b WHERE b.id::text = lower(a.id))
         ORDER BY a.created_at, a.id"""))).all()
    hours = defaultdict(list)
    for h in (await db.execute(text("SELECT resource_id, weekday, starts, ends, slot_minutes FROM scheduling_hours WHERE active AND NOT by_turn"))).all():
        hours[h.resource_id, h.weekday].append(h)
    taken: dict[uuid.UUID, list] = defaultdict(list)
    for t in (await db.execute(text("SELECT resource_id, lower(during) AS s, upper(during) AS e FROM scheduling_booking_resources WHERE takes_time"))).all():
        taken[t.resource_id].append((t.s, t.e))
    for a in rows:
        minutes, step = _minutes(a.time_slot), STEP.get(a.status)
        try:
            day = date.fromisoformat(a.appointment_date)
        except ValueError:
            day = None
        if minutes is None or step is None or day is None:
            continue
        at = time(*divmod(minutes, 60))
        length = next((h.slot_minutes for h in hours[a.who, day.weekday()] if h.starts <= at < h.ends and h.slot_minutes), a.usual)
        start = datetime.combine(day, at, CAIRO)
        end = datetime.fromtimestamp(start.timestamp() + length * 60, CAIRO)
        who = {i for i in (a.who, a.room) if i}
        over = any(s < end and start < e for i in who for s, e in taken[i])
        takes = step in LIVE and not over
        await db.execute(text("""
            INSERT INTO scheduling_bookings (id, tenant_id, status, name, phone, warehouse_id, resource_id, day, starts_at, ends_at, squeezed, history, created_at)
            VALUES (:id, :t, :status, :name, :phone, :wh, :who, :day, :s, :e, :over, CAST(:history AS jsonb), :made) ON CONFLICT (id) DO NOTHING"""),
            {"id": a.id, "t": a.tenant_id, "status": step, "name": a.patient_name, "phone": a.phone, "wh": a.warehouse_id, "who": a.who, "day": day,
             "s": start, "e": end, "over": step in LIVE and over, "made": a.created_at, "history": "[]"})
        for i in who:
            await db.execute(text("""
                INSERT INTO scheduling_booking_resources (booking_id, resource_id, tenant_id, during, takes_time)
                VALUES (:b, :r, :t, tstzrange(:s, :e), :takes) ON CONFLICT DO NOTHING"""),
                {"b": a.id, "r": i, "t": a.tenant_id, "s": start, "e": end, "takes": takes})
            if takes:
                taken[i].append((start, end))
