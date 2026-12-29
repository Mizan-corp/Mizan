"""An appointment as the clinic keeps it, made with its booking in `general/scheduling` (bookings.py): at a time, or now for
someone who walked in. The caller commits."""
from __future__ import annotations

import uuid

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.scheduling import service as scheduling
from app.activities.healthcare.modules.clinic import bookings, branches
from app.activities.healthcare.modules.clinic import scheduling as sched
from app.activities.healthcare.modules.clinic import service as access
from app.activities.healthcare.modules.clinic.models import ClinicAppointment, ClinicPatient
from app.platform.audit.service import log as audit_log
from app.platform.auth.models.user import User
from app.platform.tenancy import clock


async def book(db: AsyncSession, user: User, *, patient_id: str, appointment_date: str, time_slot: str, consultation_fee: float | None,
               doctor_user_id: str | None = None, doctor_name: str = "", department: str = "", department_id: str | None = None,
               room_id: str | None = None, chief_complaint: str = "", warehouse_id: uuid.UUID | None = None, any_department: bool = False) -> ClinicAppointment:
    """At a time. Department and room come from the doctor's hours, when he has any. `any_department` doesn't ask for one."""
    patient = await _patient(db, user, patient_id)
    doctor, name = await _doctor(db, user, patient, doctor_user_id, doctor_name)
    dep = await sched.department(db, user.tenant_id, department_id) if department_id else None
    if room_id:
        await sched.room(db, user.tenant_id, room_id)
    slot = sched.normalize_slot(time_slot)
    sched.parse_date(appointment_date)
    doctor_uuid = uuid.UUID(doctor["id"]) if doctor else None
    await bookings.catch_up(db, doctor_id=doctor_uuid, day=appointment_date, room_id=room_id)
    who = await scheduling.person(db, name=name, user_id=doctor_uuid)
    where = await bookings.where(db, user.tenant_id, who=who.id, doctor_id=doctor_uuid, day=appointment_date, slot=slot,
                                 department_id=dep.id if dep else None, room_id=room_id)
    if where["department_id"] and (not dep or dep.id != where["department_id"]):
        dep = await sched.department(db, user.tenant_id, where["department_id"], active_only=False)
    if not dep and department.strip():
        dep = await sched.department_by_name(db, user.tenant_id, department)
    if not dep and not department.strip() and not any_department:
        raise HTTPException(status_code=400, detail="اختر القسم / العيادة")
    branch = await branches.said(db, user, warehouse_id)
    booking = await scheduling.book(
        db, name=patient.full_name, phone=patient.phone, by=user.id, resource_id=who.id, warehouse_id=branch,
        place_id=bookings.place(where), start=where["start"], minutes=where["minutes"])
    return await _keep(db, user, booking, patient, doctor, name, fee=consultation_fee, complaint=chief_complaint, room_id=where["room_id"],
                       department_id=dep.id if dep else None, department=dep.name if dep else department.strip())


async def add(db: AsyncSession, user: User, *, name: str, phone: str, patient_id: str | None, doctor_user_id: str,
              warehouse_id: uuid.UUID | None, at: tuple[str, str] | None) -> ClinicAppointment:
    """Someone from the desk, by a name and a phone; the rest is asked by whoever needs it. `at` is a day and a time; without it he
    is here and waits from now. No price is agreed yet, so none is written."""
    patient = await _patient(db, user, patient_id) if patient_id else await _new_patient(db, user, name.strip(), phone.strip())
    if at:
        return await book(db, user, patient_id=patient.id, appointment_date=at[0], time_slot=at[1], consultation_fee=None, doctor_user_id=doctor_user_id,
                          warehouse_id=warehouse_id, any_department=True)
    doctor, doctor_name = await _doctor(db, user, patient, doctor_user_id, "")
    today = clock.today()
    await bookings.catch_up(db, doctor_id=uuid.UUID(doctor["id"]))
    who = await scheduling.person(db, name=doctor_name, user_id=uuid.UUID(doctor["id"]))
    at = await scheduling.hours_at(db, who.id, clock.now())
    hours = next((h for h in await sched.schedules_for(db, user.tenant_id, [who.user_id], today.weekday()) if at and h.id == str(at[0].id)), None)
    dep = await sched.department(db, user.tenant_id, hours.department_id, active_only=False) if hours and hours.department_id else None
    booking = await scheduling.book(db, name=patient.full_name, phone=patient.phone, by=user.id, resource_id=who.id, day=today,
                                    warehouse_id=await branches.said(db, user, warehouse_id), status=scheduling.ARRIVED)
    return await _keep(db, user, booking, patient, doctor, doctor_name, fee=None, complaint="", room_id=None,
                       department_id=dep.id if dep else None, department=dep.name if dep else "")


async def _patient(db: AsyncSession, user: User, patient_id: str) -> ClinicPatient:
    patient = (await db.execute(select(ClinicPatient).where(
        ClinicPatient.id == patient_id, ClinicPatient.tenant_id == user.tenant_id))).scalar_one_or_none()
    if not patient:
        raise HTTPException(status_code=404, detail="المريض غير مسجل في قاعدة البيانات الطبية")
    return patient


async def _new_patient(db: AsyncSession, user: User, name: str, phone: str) -> ClinicPatient:
    if not name:
        raise HTTPException(status_code=400, detail="اكتب اسم المريض.")
    patient = ClinicPatient(tenant_id=user.tenant_id, patient_mrn=f"MRN-{clock.today().year}-{uuid.uuid4().hex[:6].upper()}", full_name=name, phone=phone,
                            national_id="", gender="", date_of_birth="", created_by=user.full_name)
    db.add(patient)
    await db.flush()
    await audit_log(db, "clinic_patient", "create_patient", user.id, user.full_name, None,
                    {"patient_mrn": patient.patient_mrn, "full_name": name}, f"تسجيل مريض جديد: {name} ({patient.patient_mrn})")
    return patient


async def _doctor(db: AsyncSession, user: User, patient: ClinicPatient, doctor_user_id: str | None, name: str) -> tuple[dict | None, str]:
    doctor = await access.clinician(db, user.tenant_id, doctor_user_id) if doctor_user_id else None
    if doctor:
        await access.refuse_self_assignment(db, user, patient.id, doctor["id"])
    if not (name := doctor["full_name"] if doctor else name.strip()):
        raise HTTPException(status_code=400, detail="اختر الطبيب المعالج للموعد")
    return doctor, name


async def _keep(db: AsyncSession, user: User, booking, patient: ClinicPatient, doctor: dict | None, doctor_name: str, *, fee: float | None,
                complaint: str, room_id: str | None, department_id: str | None, department: str) -> ClinicAppointment:
    """The clinic's side of a booking just made, with its id. The doctor may open the patient's file from now."""
    before = await db.scalar(select(func.count(ClinicAppointment.id)).where(
        ClinicAppointment.tenant_id == user.tenant_id, ClinicAppointment.appointment_date == booking.day.isoformat(),
        ClinicAppointment.doctor_name == doctor_name, ClinicAppointment.warehouse_id == booking.warehouse_id))
    appt = ClinicAppointment(
        id=str(booking.id), tenant_id=user.tenant_id, appointment_ref=f"APT-{uuid.uuid4().hex[:6].upper()}", warehouse_id=booking.warehouse_id,
        patient_id=patient.id, patient_name=patient.full_name, doctor_name=doctor_name, doctor_user_id=uuid.UUID(doctor["id"]) if doctor else None,
        department=department, department_id=department_id, room_id=room_id, queue_number=(before or 0) + 1, consultation_fee=fee,
        chief_complaint=complaint, created_by=user.full_name)
    await bookings.write_down(db, appt, booking)
    db.add(appt)
    if doctor:
        await access.add_to_care_team(db, user.tenant_id, patient.id, appt.doctor_user_id, "attending" if doctor["is_doctor"] else "nurse", user.id)
    await audit_log(db, "clinic_appointment", "create_appointment", user.id, user.full_name, None,
                    {"appointment_ref": appt.appointment_ref, "patient_name": appt.patient_name, "doctor": doctor_name},
                    f"حجز موعد جديد: {appt.patient_name} مع {doctor_name} بتاريخ {appt.appointment_date}",
                    branch_id=appt.warehouse_id)
    return appt
