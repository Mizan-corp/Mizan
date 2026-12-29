"""Reception's day: today's people of one branch, what each waits for and what each still owes; someone who walked in; and the
payment with the next appointment, in one step."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models.warehouse import Warehouse
from app.activities.general.modules.scheduling import service as scheduling
from app.activities.healthcare.modules.clinic import billing, bookings, branches, visits
from app.activities.healthcare.modules.clinic import scheduling as sched
from app.activities.healthcare.modules.clinic import service as access
from app.activities.healthcare.modules.clinic.guards import (
    _has_clinic_perm,
    require_clinic_billing,
    require_clinic_manage,
    require_clinic_view,
)
from app.activities.healthcare.modules.clinic.models import ClinicAppointment, ClinicInvoice, ClinicPatient
from app.db.base import get_db
from app.framework import features
from app.platform.auth.models.user import User
from app.platform.tenancy import clock

router = APIRouter()


class Line(BaseModel):
    what: str
    amount: Decimal


class DayRow(BaseModel):
    id: str
    warehouse_id: uuid.UUID | None = Field(description="The visit's branch. None: from before branches were kept")
    patient_id: str
    name: str
    phone: str
    doctor_user_id: uuid.UUID | None
    doctor_name: str
    department: str
    status: str
    waits: bool = Field(description="The branch keeps a waiting list. Without one, a booking goes straight in to the doctor")
    at: str = Field(description="HH:MM, or empty for someone who came without an appointment")
    since: datetime | None = Field(description="When this status began, in the clinic's time, if the engine knows")
    fee: Decimal | None = Field(description="The price agreed for the visit. None: nobody said it yet, or the user doesn't take money")
    lines: list[Line] = []
    insurer: Decimal | None = Field(None, description="What the insurer pays of the lines")
    insured: Decimal | None = Field(None, description="The insurer's percentage, for a finished visit whose price nobody said yet")
    total: Decimal | None = Field(None, description="The patient's part")
    paid: Decimal | None = None
    left: Decimal | None = Field(None, description="What the patient still owes for a finished visit")


class DayDoctor(BaseModel):
    user_id: uuid.UUID | None
    name: str


class Day(BaseModel):
    date: date
    now: datetime
    waits: bool = Field(description="Someone who walks in now goes to a waiting list")
    doctors: list[DayDoctor]
    rows: list[DayRow]


@router.get("/day", response_model=Day)
async def clinic_day(on: str | None = Query(None, alias="date"), warehouse_id: uuid.UUID | None = None, db: AsyncSession = Depends(get_db),
                     user: User = Depends(require_clinic_view)):
    """The people of a day in the branches the user reads, or the one named. Money only for whoever takes it."""
    day = sched.parse_date(on) if on else clock.today()
    if await bookings.catch_up(db, day=day.isoformat()):
        await db.commit()
    A, tid = ClinicAppointment, user.tenant_id
    found = (await db.execute(select(A, ClinicPatient.phone, ClinicPatient.copay_percent).join(ClinicPatient, ClinicPatient.id == A.patient_id).where(
        A.tenant_id == tid, A.appointment_date == day.isoformat(), A.status.not_in(("cancelled", "no_show")),
        *await branches.seen(db, user, A, warehouse_id)).order_by(A.time_slot, A.queue_number, A.id))).all()
    here = await scheduling.find(db, [i for a, *_ in found if (i := bookings.id_of(a.id))])
    money = _has_clinic_perm(user, "clinic:billing")
    bills = {i.appointment_id: i for i in (await db.execute(select(ClinicInvoice).where(
        ClinicInvoice.tenant_id == tid, ClinicInvoice.appointment_id.in_([a.id for a, *_ in found])))).scalars()} if money and found else {}
    on, rows = await features.of_workspace(db), []
    for a, phone, percent in found:
        booking, start = here.get(bookings.id_of(a.id)), bookings.moment(a.appointment_date, a.time_slot)
        rows.append(DayRow(id=a.id, warehouse_id=_branched(a, bills.get(a.id)).warehouse_id, patient_id=a.patient_id, name=a.patient_name, phone=phone, doctor_user_id=a.doctor_user_id, doctor_name=a.doctor_name,
                           department=a.department, status=a.status, waits=on.has("clinic.waiting_list", a.warehouse_id), at=f"{start:%H:%M}" if start else a.time_slot,
                           since=_local(scheduling.since(booking)) if booking else None, **(_owed(a, bills.get(a.id), percent) if money else {"fee": None})))
    doctors = {(r.doctor_user_id or r.doctor_name): DayDoctor(user_id=r.doctor_user_id, name=r.doctor_name) for r in rows}
    for d in await _working(db, tid, day):
        doctors.setdefault(d.user_id, d)
    return Day(date=day, now=clock.now(), waits=on.has("clinic.waiting_list", warehouse_id), doctors=sorted(doctors.values(), key=lambda d: d.name), rows=rows)


async def _working(db: AsyncSession, tid: uuid.UUID, day: date) -> list[DayDoctor]:
    """The doctors with hours that day, and those whose hours nobody wrote: they may come any day."""
    doctors = {uuid.UUID(c["id"]): c["full_name"] for c in await access.clinicians(db, tid) if c["is_doctor"]}
    days: dict[uuid.UUID, set[int]] = {}
    for h in await sched.schedules_for(db, tid, list(doctors)):
        days.setdefault(h.doctor_user_id, set()).add(h.weekday)
    return [DayDoctor(user_id=i, name=name) for i, name in doctors.items() if day.weekday() in days.get(i, {day.weekday()})]


def _owed(appt: ClinicAppointment, bill: ClinicInvoice | None, percent: float) -> dict:
    fee = None if appt.consultation_fee is None else _money(appt.consultation_fee)
    if bill:
        return {"fee": fee, "lines": [Line(what=c.get("description", ""), amount=_money(c.get("amount", 0))) for c in bill.charges],
                "insurer": _money(bill.insurance_amount), "total": _money(bill.patient_amount), "paid": _money(bill.paid_amount), "left": _money(bill.patient_amount - bill.paid_amount)}
    if appt.status != "completed":
        return {"fee": fee}
    if fee is None:
        return {"fee": None, "insured": Decimal(str(percent or 0))}
    insurer, own = map(_money, billing.split(float(fee), percent or 0.0))
    return {"fee": fee, "insurer": insurer, "total": own, "paid": Decimal("0.00"), "left": own}


def _branched(appt: ClinicAppointment, bill: ClinicInvoice | None) -> ClinicAppointment | ClinicInvoice:
    """The one that says the branch the money belongs to: the bill once it has one, else the visit."""
    return bill if bill and bill.warehouse_id else appt


def _local(moment: datetime | None) -> datetime | None:
    """In the clinic's own time, so a screen shows the hour as it is written."""
    return moment and moment.astimezone(clock.TZ)


def _money(value: float) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"))


class When(BaseModel):
    date: str
    time: str


class Person(BaseModel):
    name: str = Field("", max_length=128)
    phone: str = Field("", max_length=32)
    patient_id: str | None = Field(None, description="A patient who has a file here; else one is opened with the name and the phone")
    doctor_user_id: str
    at: When | None = Field(None, description="The appointment. None: he is here and waits from now")
    warehouse_id: uuid.UUID | None = None


class Made(BaseModel):
    id: str


@router.post("/day/people", response_model=Made)
async def add_person(payload: Person, db: AsyncSession = Depends(get_db), user: User = Depends(require_clinic_manage)):
    """Someone who walked in, or an appointment for someone who may have no file yet."""
    at = (payload.at.date, payload.at.time) if payload.at else None
    appt = await visits.add(db, user, **payload.model_dump(exclude={"at"}), at=at)
    await db.commit()
    return Made(id=appt.id)


class Collect(BaseModel):
    fee: Decimal | None = Field(None, ge=0, max_digits=10, decimal_places=2, description="The price of the visit, when none was agreed before")
    amount: Decimal = Field(ge=0, max_digits=10, decimal_places=2, description="What is taken now. 0: nothing, only the next appointment")
    next: When | None = Field(None, description="The next appointment, with the same doctor")
    safe_id: uuid.UUID | None = Field(None, description="The safe or the bank account it went into. With no wallet either: the user's own open drawer")
    wallet_id: uuid.UUID | None = None
    warehouse_id: uuid.UUID | None = Field(None, description="The branch of the page, for a visit from before branches were kept")


class Drawer(BaseModel):
    branch: str
    open: bool = Field(description="The user has a shift open in this branch: cash goes into its drawer")


class Collected(BaseModel):
    left: Decimal
    next_id: str | None


@router.get("/drawer", response_model=Drawer)
async def drawer(warehouse_id: uuid.UUID | None = None, db: AsyncSession = Depends(get_db), user: User = Depends(require_clinic_billing)):
    """Where cash taken now would go, so the window says it first. Asked of the clinic: a desk takes money without the shifts' own permission."""
    branch = await branches.said(db, user, warehouse_id)
    try:
        await billing.own_drawer(db, user.id, branch)
    except HTTPException:
        found = False
    else:
        found = True
    return Drawer(branch=await db.scalar(select(Warehouse.name).where(Warehouse.id == branch)) or "", open=found)


@router.post("/day/{appt_id}/collect", response_model=Collected)
async def collect(appt_id: str, payload: Collect, db: AsyncSession = Depends(get_db), user: User = Depends(require_clinic_billing)):
    """Take what is left for a visit and book the next one. All of it or none: a time that was just taken takes no money either. Cash goes into
    the user's own open drawer in the visit's branch; with none open there, the safe or the wallet it went into is named."""
    appt = (await db.execute(select(ClinicAppointment).where(
        ClinicAppointment.id == appt_id, ClinicAppointment.tenant_id == user.tenant_id))).scalar_one_or_none()
    if appt is None:
        raise HTTPException(status_code=404, detail="الموعد الطبي غير موجود")
    await branches.must_change_visit(db, user, appt)
    bill = await billing.existing(db, appt)
    if payload.amount > 0 and not (payload.safe_id or payload.wallet_id):
        await billing.drawer(db, user, _branched(appt, bill), payload.warehouse_id)
    await db.refresh(appt, with_for_update=True)
    if appt.consultation_fee is None:
        if payload.fee is None:
            raise HTTPException(status_code=400, detail="اكتب سعر الكشف الأول.")
        appt.consultation_fee = float(payload.fee)
    after = None
    if payload.next:
        after = await visits.book(db, user, patient_id=appt.patient_id, appointment_date=payload.next.date, time_slot=payload.next.time,
                                  consultation_fee=None, doctor_user_id=str(appt.doctor_user_id) if appt.doctor_user_id else None,
                                  doctor_name=appt.doctor_name, department=appt.department, department_id=appt.department_id,
                                  warehouse_id=appt.warehouse_id, any_department=True)
    bill = await billing.existing(db, appt)
    if bill is None and appt.consultation_fee > 0:
        bill = await billing.of_visit(db, user, appt)
    if payload.amount > 0:
        if bill is None:
            raise HTTPException(status_code=400, detail="الكشف ده مجاني، مفيش فلوس تتحصّل.")
        await billing.pay(db, user, bill, float(payload.amount), "cash", payload.warehouse_id, safe_id=payload.safe_id, wallet_id=payload.wallet_id)
    await db.commit()
    return Collected(left=_money(bill.patient_amount - bill.paid_amount) if bill else Decimal("0.00"), next_id=after.id if after else None)
