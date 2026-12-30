"""Healthcare & Clinic/Hospital ERP: departments, rooms, doctors' rosters and booking rules (#36).

- Times are "HH:MM" (24h). Appointments booked before #36 hold free text such as "11:30 AM";
  `parse_slot` reads both, `normalize_slot` refuses what it can't read for new bookings.
- An appointment lasts its doctor's slot on that weekday, else the clinic's default slot
  (`default_slot_minutes`: the activity's `clinic.slot_minutes`, else DEFAULT_SLOT_MINUTES).
- A clinic with no departments starts with DEFAULT_DEPARTMENTS, or those of them its activity names
  (`clinic.default_departments`; a dental clinic: «الأسنان» only).
- Who is free, and one person for one time: `general/scheduling`, through bookings.py.
"""
from __future__ import annotations

import re
import uuid
from datetime import date

from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.healthcare.modules.clinic.models import (
    ClinicDepartment,
    ClinicDoctorSchedule,
    ClinicRoom,
)
from app.framework import variants

DEFAULT_SLOT_MINUTES = 15
WEEKDAYS_AR = ("الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد")
DEFAULT_DEPARTMENTS = (
    ("IM", "الباطنة العامة", "internal_medicine"),
    ("PED", "طب الأطفال", "pediatrics"),
    ("OBG", "النساء والتوليد", "obstetrics_gynecology"),
    ("ORTH", "العظام", "orthopedics"),
    ("DERM", "الجلدية", "dermatology"),
    ("ENT", "الأنف والأذن والحنجرة", "otolaryngology"),
    ("DENT", "الأسنان", "dentistry"),
)

_SLOT = re.compile(r"^\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.|ص|م|صباحا|صباحًا|مساء|مساءً)?\s*$", re.IGNORECASE)
_PM = ("pm", "p.m.", "م", "مساء", "مساءً")


def parse_slot(value: str | None) -> int | None:
    """Minutes after midnight for "14:30", "2:30 PM", "02:30 م"; None when unreadable."""
    m = _SLOT.match(value or "")
    if not m:
        return None
    hour, minute, mer = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower()
    if minute > 59:
        return None
    if mer:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if mer in _PM else 0)
    elif hour > 23:
        return None
    return hour * 60 + minute


def fmt(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def normalize_slot(value: str) -> str:
    minutes = parse_slot(value)
    if minutes is None:
        raise HTTPException(status_code=400, detail=f"وقت الموعد غير صالح: «{value}». اكتبه بصيغة 24 ساعة مثل 14:30")
    return fmt(minutes)


def parse_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="تاريخ الموعد غير صالح (YYYY-MM-DD)")


# ── The activity's defaults ───────────────────────────────────────────────────────────────────

async def _activity(db: AsyncSession, tenant_id) -> str | None:
    return await db.scalar(text("SELECT sector FROM tenants WHERE id = CAST(:t AS uuid)"), {"t": str(tenant_id)})


async def default_slot_minutes(db: AsyncSession, tenant_id) -> int:
    """How long an appointment lasts without a roster, and a new roster's slot."""
    value = variants.setting("clinic", "slot_minutes", await _activity(db, tenant_id), DEFAULT_SLOT_MINUTES)
    return value if isinstance(value, int) and 5 <= value <= 240 else DEFAULT_SLOT_MINUTES


async def default_departments(db: AsyncSession, tenant_id) -> list[tuple[str, str, str]]:
    """The departments a new clinic starts with: the activity's choice of DEFAULT_DEPARTMENTS' codes."""
    codes = variants.setting("clinic", "default_departments", await _activity(db, tenant_id))
    chosen = [d for d in DEFAULT_DEPARTMENTS if isinstance(codes, list) and d[0] in codes]
    return chosen or list(DEFAULT_DEPARTMENTS)


# ── Department master ─────────────────────────────────────────────────────────────────────────

async def ensure_default_departments(db: AsyncSession, tenant_id) -> None:
    """A clinic with no departments gets the usual ones, or its activity's (idempotent; the unique
    code index keeps two first visits at once from doubling them)."""
    if await db.scalar(select(func.count(ClinicDepartment.id)).where(ClinicDepartment.tenant_id == tenant_id)):
        return
    await db.execute(insert(ClinicDepartment).values([
        {"id": str(uuid.uuid4()), "tenant_id": tenant_id, "code": code, "name": name, "specialty_code": spec, "active": True}
        for code, name, spec in await default_departments(db, tenant_id)
    ]).on_conflict_do_nothing(index_elements=["tenant_id", "code"]))
    await db.commit()


async def department(db: AsyncSession, tenant_id, department_id: str, *, active_only: bool = True) -> ClinicDepartment:
    dep = (await db.execute(select(ClinicDepartment).where(
        ClinicDepartment.id == department_id, ClinicDepartment.tenant_id == tenant_id))).scalar_one_or_none()
    if not dep or (active_only and not dep.active):
        raise HTTPException(status_code=400, detail="القسم المختار غير موجود أو موقوف")
    return dep


async def room(db: AsyncSession, tenant_id, room_id: str) -> ClinicRoom:
    r = (await db.execute(select(ClinicRoom).where(ClinicRoom.id == room_id, ClinicRoom.tenant_id == tenant_id))).scalar_one_or_none()
    if not r or not r.active:
        raise HTTPException(status_code=400, detail="غرفة الكشف المختارة غير موجودة أو موقوفة")
    return r


async def department_by_name(db: AsyncSession, tenant_id, name: str) -> ClinicDepartment | None:
    return (await db.execute(select(ClinicDepartment).where(
        ClinicDepartment.tenant_id == tenant_id, ClinicDepartment.name == name.strip()).limit(1))).scalar_one_or_none()


# ── Rosters ───────────────────────────────────────────────────────────────────────────────────

async def schedules_for(db: AsyncSession, tenant_id, doctor_ids: list, weekday: int | None = None) -> list[ClinicDoctorSchedule]:
    if not doctor_ids:
        return []
    q = select(ClinicDoctorSchedule).where(
        ClinicDoctorSchedule.tenant_id == tenant_id, ClinicDoctorSchedule.active.is_(True),
        ClinicDoctorSchedule.doctor_user_id.in_(doctor_ids))
    if weekday is not None:
        q = q.where(ClinicDoctorSchedule.weekday == weekday)
    return list((await db.execute(q.order_by(ClinicDoctorSchedule.start_time))).scalars())
