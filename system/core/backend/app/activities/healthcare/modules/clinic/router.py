"""API Router for Healthcare & Clinic/Hospital ERP module (HLT-01..12)."""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, UTC
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.framework.activation import require_module
from app.framework.events import notify
from app.db.base import get_db
from app.dependencies import get_current_user
from app.activities.general.modules.inventory.models.product import Category, Product
from app.activities.general.modules.sales.models.sale import Sale, SaleItem, SaleMode, SaleStatus
from app.activities.general.modules.sales.services.sales import _add_payment as add_sale_payment
from app.activities.general.modules.pos.models import DrawerTransaction, DrawerTxType, Shift, ShiftStatus
from app.platform.auth.models.user import User
from app.platform.audit.service import log as audit_log
from app.platform.notifications.write import isolated
from app.platform.permissions.access import can
from app.activities.healthcare.modules.clinic.models import (
    ClinicAccessGrant,
    ClinicAccessLog,
    ClinicAppointment,
    ClinicCareTeam,
    ClinicEncounter,
    ClinicInpatientBed,
    ClinicInsuranceClaim,
    ClinicInvoice,
    ClinicLabOrder,
    ClinicPatient,
    ClinicPrescription,
)
from app.activities.healthcare.modules.clinic.schemas import (
    BreakGlassRequest,
    BreakGlassReview,
    CareTeamAdd,
)
from app.activities.general.modules.scheduling import service as scheduling
from app.activities.healthcare.modules.clinic import allergies, bookings, branches
from app.activities.healthcare.modules.clinic import scheduling as sched
from app.activities.healthcare.modules.clinic.routes import charts as chart_routes
from app.activities.healthcare.modules.clinic.routes import consents as consent_routes
from app.activities.healthcare.modules.clinic.routes import imaging as imaging_routes
from app.activities.healthcare.modules.clinic.routes import media as media_routes
from app.activities.healthcare.modules.clinic.routes import referrals as referral_routes
from app.activities.healthcare.modules.clinic.routes import scheduling as scheduling_routes
from app.activities.healthcare.modules.clinic import service as access
from app.activities.healthcare.modules.clinic.guards import (  # noqa: F401 (re-exported)
    _clinic_guard,
    _has_clinic_perm,
    get_current_tenant_id,
    require_clinic_billing,
    require_clinic_booking,
    require_clinic_dispense,
    require_clinic_doctor,
    require_clinic_lab,
    require_clinic_manage,
    require_clinic_queue,
    require_clinic_view,
    require_clinic_ward,
)
from app.platform.tenancy import clock
from app.platform.tenancy.context import bound_tenant_id


logger = logging.getLogger(__name__)
router = APIRouter(
    prefix="/clinic",
    tags=["Healthcare & Clinic ERP"],
    dependencies=[Depends(require_clinic_view), Depends(require_module("clinic"))],
)


# ─── Pydantic Schemas ────────────────────────────────────────────────────────
class PatientCreate(BaseModel):
    # The columns' lengths: longer text was a 500 (found by the route sweep).
    patient_mrn: str = Field(max_length=32)
    full_name: str = Field(max_length=128)
    national_id: str = Field(max_length=32)
    phone: str = Field(max_length=32)
    gender: str = Field(max_length=16)
    date_of_birth: str = Field(max_length=32)
    # Empty = nobody recorded it, which is not the same as having none.
    blood_group: str = Field("", max_length=8)
    allergies: str = Field("", max_length=256)
    chronic_conditions: str = Field("", max_length=256)
    insurance_provider: str = Field("", max_length=128)
    insurance_policy_no: str = Field("N/A", max_length=64)
    copay_percent: float = 0.0


class PatientUpdate(BaseModel):
    full_name: str | None = None
    phone: str | None = None
    blood_group: str | None = None
    allergies: str | None = None
    chronic_conditions: str | None = None
    insurance_provider: str | None = None
    insurance_policy_no: str | None = None
    copay_percent: float | None = None


class InBranch(BaseModel):
    warehouse_id: uuid.UUID | None = Field(None, description="The branch; else the one the user works in")


class AppointmentCreate(InBranch):
    patient_id: str
    patient_name: str = ""
    doctor_user_id: str | None = None
    doctor_name: str = ""
    department: str = ""  # the name, for clients that predate the department master (#36)
    department_id: str | None = None
    room_id: str | None = None
    appointment_date: str
    time_slot: str  # "HH:MM" (24h); "11:30 AM" is still read
    consultation_fee: float = Field(ge=0, allow_inf_nan=False, description="0 = a free visit")
    chief_complaint: str = ""


class AppointmentStatusUpdate(BaseModel):
    status: str  # scheduled, waiting, in_consultation, completed, cancelled, no_show


class AppointmentCancelRequest(BaseModel):
    reason: str = Field(..., min_length=2, description="سبب إلغاء الموعد")


class AppointmentRescheduleRequest(BaseModel):
    new_date: str = Field(..., description="تاريخ الموعد الجديد YYYY-MM-DD")
    new_time_slot: str = Field(..., description="الوقت الجديد للموعد")


class EncounterCreate(InBranch):
    patient_id: str
    patient_name: str
    doctor_user_id: str | None = None  # else the doctor signed in (service.writing_doctor)
    doctor_name: str = ""
    department: str
    encounter_date: str
    # Left out means not measured. The limits only refuse what can't be a reading; the form has the same ones.
    bp_systolic: int | None = Field(None, ge=20, le=350, description="mmHg")
    bp_diastolic: int | None = Field(None, ge=10, le=250, description="mmHg")
    heart_rate: int | None = Field(None, ge=10, le=350, description="bpm")
    temperature: float | None = Field(None, ge=20, le=45, description="°C")
    spo2: int | None = Field(None, ge=1, le=100, description="%")
    blood_glucose: float | None = Field(None, ge=10, le=1500, description="سكر الدم mg/dL")
    chief_complaint: str
    icd10_code: str
    icd10_description: str
    clinical_notes: str


class PrescriptionCreate(InBranch):
    encounter_ref: str = ""
    patient_id: str
    patient_name: str
    doctor_user_id: str | None = None
    doctor_name: str = ""
    issue_date: str
    medication_name: str = Field(min_length=1, max_length=128)
    dosage: str = Field(min_length=1, max_length=64)
    frequency: str = Field(min_length=1, max_length=64)
    duration_days: int = Field(ge=1, le=3650)
    quantity: int = 1
    instructions: str = ""
    allergy_override: bool = False


class PrescriptionDispenseRequest(InBranch):
    quantity: int = 1
    notes: str | None = None


class LabOrderCreate(InBranch):
    patient_id: str
    patient_name: str
    doctor_user_id: str | None = None
    doctor_name: str = ""
    test_name: str
    category: str
    specimen_barcode: str = Field("", max_length=64, description="The order's own number when empty")
    reference_range: str = ""
    test_fee: float = Field(ge=0, allow_inf_nan=False, description="0 = a free test")


class LabResultUpdate(BaseModel):
    result_value: str
    numeric_value: float | None = None
    unit: str = ""
    is_critical: bool = False
    is_signed_off: bool = True


class BedAdmitRequest(BaseModel):
    patient_id: str | None = None
    patient_name: str
    admission_date: str


class InvoiceCreate(InBranch):
    patient_id: str
    patient_name: str
    appointment_id: str | None = None
    encounter_ref: str = ""
    charges: list[dict[str, Any]]  # [{description, amount}]
    copay_percent: float = 0.0


class InvoicePayRequest(InBranch):
    amount: float
    payment_method: str = "cash"


class ClaimCreate(BaseModel):
    patient_id: str
    patient_name: str
    invoice_id: str | None = None
    insurance_provider: str
    policy_no: str = "N/A"
    copay_percent: float = 0.0
    claimed_amount: float
    notes: str = ""


class ClaimStatusUpdate(BaseModel):
    status: str  # submitted, approved, rejected, paid
    approved_amount: float | None = None
    notes: str = ""


# ─── Internal Financial & Billing Integration Helpers ───────────────────────
async def _ensure_insurance_claim(
    db: AsyncSession,
    tenant_id: str,
    patient: ClinicPatient,
    invoice: ClinicInvoice,
    current_user: User,
) -> ClinicInsuranceClaim | None:
    """Auto-generate an insurance claim if the invoice has an insurance covered amount."""
    if invoice.insurance_amount <= 0 or not patient.insurance_provider or "نقدي" in patient.insurance_provider:
        return None

    # Check if a claim already exists for this invoice
    existing = await db.execute(
        select(ClinicInsuranceClaim).where(
            ClinicInsuranceClaim.invoice_id == invoice.id,
            ClinicInsuranceClaim.tenant_id == tenant_id,
        )
    )
    if existing.scalar_one_or_none():
        return None

    claim = ClinicInsuranceClaim(
        tenant_id=tenant_id,
        claim_ref=f"CLM-{uuid.uuid4().hex[:6].upper()}",
        patient_id=patient.id,
        patient_name=patient.full_name,
        invoice_id=invoice.id,
        insurance_provider=patient.insurance_provider,
        policy_no=patient.insurance_policy_no or "N/A",
        copay_percent=patient.copay_percent,
        claimed_amount=invoice.insurance_amount,
        approved_amount=0.0,
        status="submitted",
        created_by=current_user.full_name,
        notes=f"مطالبة تأمينية تلقائية لفاتورة الخدمات رقم {invoice.invoice_ref}",
    )
    db.add(claim)
    await audit_log(
        db,
        "clinic_insurance_claim",
        "create_auto_claim",
        current_user.id,
        current_user.full_name,
        None,
        {"claim_ref": claim.claim_ref, "claimed_amount": invoice.insurance_amount},
        f"إنشاء مطالبة تأمينية تلقائية {claim.claim_ref}",
    )
    return claim


async def _record_invoice_payment(
    db: AsyncSession,
    tenant_id: str,
    inv: ClinicInvoice,
    amount: Decimal,
    method: str,
    current_user: User,
) -> Sale | None:
    """A clinic invoice is one sale (the patient's share), made at its first payment; every payment
    is a payment line on it, and cash goes into the cashier's open drawer as at the POS (ADR-014 D4)."""
    try:
        t_uuid = uuid.UUID(str(tenant_id))
    except Exception:
        return None

    sale = await db.get(Sale, inv.sale_id) if inv.sale_id else None
    if sale is None:
        sale = await _invoice_sale(db, t_uuid, inv, current_user)
        inv.sale_id = sale.id
    sale.paid_amount = (sale.paid_amount or Decimal("0")) + amount
    sale.last_paid_at = datetime.now(UTC)
    payment_id = await add_sale_payment(db, sale.id, method, amount)
    shift = None
    if method == "cash":
        shift = (await db.execute(
            select(Shift).where(
                Shift.warehouse_id == sale.warehouse_id, Shift.cashier_id == current_user.id,
                Shift.status == ShiftStatus.open,
            ).order_by(Shift.started_at.desc()).limit(1)
        )).scalar_one_or_none()
        if shift:
            db.add(DrawerTransaction(shift_id=shift.id, type=DrawerTxType.sale, amount=amount, ref_id=sale.id,
                                     created_by=current_user.id, note=f"سداد فاتورة {inv.invoice_ref}"))
            if not sale.shift_id:
                sale.shift_id = shift.id
    # The ledger posts the invoice (once) and this payment, in this transaction (ADR-014 D3).
    await db.flush()
    await notify("clinic.invoice_paid", db, user_id=current_user.id, invoice={
        "id": uuid.UUID(str(inv.id)), "tenant_id": t_uuid, "invoice_ref": inv.invoice_ref, "patient_name": inv.patient_name,
        "patient_amount": Decimal(str(inv.patient_amount or 0)), "insurance_amount": Decimal(str(inv.insurance_amount or 0)),
        "paid_before": Decimal(str(inv.paid_amount or 0)) - amount, "warehouse_id": sale.warehouse_id,
    }, payment={"id": payment_id, "amount": amount, "method": method, "shift_id": shift.id if shift else None})
    return sale


async def _invoice_sale(db: AsyncSession, t_uuid: uuid.UUID, inv: ClinicInvoice, current_user: User) -> Sale:

    # Find or create a Service Product for Medical Services
    prod = (await db.execute(
        select(Product).where(Product.tenant_id == t_uuid, Product.name == "خدمات واستشارات طبية").limit(1)
    )).scalar_one_or_none()
    if not prod:
        cat = (await db.execute(
            select(Category).where(Category.tenant_id == t_uuid).limit(1)
        )).scalar_one_or_none()
        if not cat:
            cat = Category(tenant_id=t_uuid, name="الخدمات الطبية والسريرية")
            db.add(cat)
            await db.flush()
        prod = Product(
            tenant_id=t_uuid,
            category_id=cat.id,
            name="خدمات واستشارات طبية",
            code="SRV-MED-01",
            kind="service",
            unit="خدمة",
            retail_price=Decimal("0.0"),
            wholesale_price=Decimal("0.0"),
        )
        db.add(prod)
        await db.flush()

    sale = Sale(
        tenant_id=t_uuid,
        invoice_number=inv.invoice_ref,
        warehouse_id=await branches.of(db, current_user, inv),
        cashier_id=current_user.id,
        created_by=current_user.id,
        sale_mode=SaleMode.retail,
        status=SaleStatus.confirmed,
        total=Decimal(str(round(inv.total, 2))),
        discount_amount=Decimal("0.0"),
        net_total=Decimal(str(round(inv.patient_amount, 2))),
        paid_amount=Decimal("0"),
        payment_method=inv.payment_method or "cash",
        notes=f"سداد فاتورة عيادات/مستشفى — المريض: {inv.patient_name} — {inv.invoice_ref}",
    )
    db.add(sale)
    await db.flush()

    # Add charges as sale items
    for c in inv.charges:
        amt = Decimal(str(round(float(c.get("amount", 0.0)), 2)))
        si = SaleItem(
            tenant_id=t_uuid,
            sale_id=sale.id,
            product_id=prod.id,
            qty=Decimal("1.0"),
            unit_price=amt,
            unit_cost=Decimal("0.0"),
            discount=Decimal("0.0"),
        )
        db.add(si)

    return sale


# ─── Summary / KPIs ─────────────────────────────────────────────────────────
@router.get("/summary")
async def get_clinic_summary(
    warehouse_id: uuid.UUID | None = None,
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Overview operational & financial KPIs for Clinic / Hospital operations."""
    today = clock.today().isoformat()
    visits = await branches.seen(db, current_user, ClinicAppointment, warehouse_id)
    bills = await branches.seen(db, current_user, ClinicInvoice, warehouse_id)

    patients_count = (await db.execute(
        select(func.count(ClinicPatient.id)).where(ClinicPatient.tenant_id == tenant_id)
    )).scalar() or 0

    appts_today = (await db.execute(
        select(func.count(ClinicAppointment.id)).where(
            ClinicAppointment.tenant_id == tenant_id,
            ClinicAppointment.appointment_date == today,
            *visits,
        )
    )).scalar() or 0

    waiting_queue = (await db.execute(
        select(func.count(ClinicAppointment.id)).where(
            ClinicAppointment.tenant_id == tenant_id,
            ClinicAppointment.appointment_date == today,
            *visits,
            ClinicAppointment.status.in_(["waiting", "in_consultation"]),
        )
    )).scalar() or 0

    total_beds = (await db.execute(
        select(func.count(ClinicInpatientBed.id)).where(ClinicInpatientBed.tenant_id == tenant_id)
    )).scalar() or 0

    occupied_beds = (await db.execute(
        select(func.count(ClinicInpatientBed.id)).where(
            ClinicInpatientBed.tenant_id == tenant_id,
            ClinicInpatientBed.status == "occupied",
        )
    )).scalar() or 0

    pending_labs = (await db.execute(
        select(func.count(ClinicLabOrder.id)).where(
            ClinicLabOrder.tenant_id == tenant_id,
            ClinicLabOrder.status != "reported",
        )
    )).scalar() or 0

    # Financial Aggregations
    invoices_q = await db.execute(
        select(
            func.coalesce(func.sum(ClinicInvoice.total), 0.0),
            func.coalesce(func.sum(ClinicInvoice.paid_amount), 0.0),
            func.coalesce(func.sum(ClinicInvoice.patient_amount), 0.0),
        ).where(ClinicInvoice.tenant_id == tenant_id, *bills)
    )
    total_billed, total_paid, total_patient_share = invoices_q.one()

    claims_q = await db.execute(
        select(
            func.coalesce(func.sum(ClinicInsuranceClaim.claimed_amount), 0.0),
            func.coalesce(func.sum(ClinicInsuranceClaim.approved_amount), 0.0),
            func.count(ClinicInsuranceClaim.id),
        ).where(ClinicInsuranceClaim.tenant_id == tenant_id)
    )
    total_claimed, total_approved, total_claims_count = claims_q.one()

    bed_occupancy_pct = round((occupied_beds / total_beds) * 100) if total_beds > 0 else 0

    operational = {
        "total_registered_patients": patients_count,
        "today_appointments_count": appts_today,
        "waiting_queue_count": waiting_queue,
        "total_beds": total_beds,
        "occupied_beds": occupied_beds,
        "bed_occupancy_percent": bed_occupancy_pct,
        "pending_lab_orders_count": pending_labs,
    }
    if not _has_clinic_perm(current_user, "clinic:billing"):
        return operational  # the money figures are billing's
    return {
        **operational,
        "total_revenue_billed": round(float(total_billed), 2),
        "total_revenue_collected": round(float(total_paid), 2),
        "total_revenue_pending": round(float(total_patient_share - total_paid), 2),
        "insurance_claims_total": round(float(total_claimed), 2),
        "insurance_claims_approved": round(float(total_approved), 2),
        "insurance_claims_count": total_claims_count,
    }


# ─── Patient-level clinical access (#113) ───────────────────────────────────
def _row(obj) -> dict[str, Any]:
    return {c.key: getattr(obj, c.key) for c in obj.__mapper__.column_attrs}


def _patient_out(patient: ClinicPatient, how: str | None) -> dict[str, Any]:
    """The patient's demographics for everyone in the clinic; clinical fields only with access."""
    out = _row(patient)
    if not how:
        for f in access.CLINICAL_FIELDS:
            out[f] = None
    out["clinical_access"] = bool(how)
    out["access"] = how
    return out


async def _clinical_list(db: AsyncSession, user: User, model, resource: str, patient_id: str | None,
                         queue_perm: str | None, filters: list, limit: int, offset: int, queue_filters: list | None = None) -> list:
    """A clinical list: one patient's rows (with access), the rows of the patients the user reaches,
    or a whole work queue (pharmacy, lab; `queue_filters`: the branch's). Every read that returns rows is logged."""
    query = select(model).where(model.tenant_id == user.tenant_id, *filters)
    if queue_perm and access.queue_reader(user, queue_perm):
        how = "queue"
        query = query.where(*queue_filters or [])
    elif patient_id:
        how = await access.require_clinical_access(db, user, patient_id)
    else:
        how = await access.access_scope(db, user)
        if how is None:
            return []
        if how == "team":
            query = query.where(access.accessible_condition(user, model.patient_id))
    if patient_id:
        query = query.where(model.patient_id == patient_id)
    rows = (await db.execute(query.order_by(model.created_at.desc()).offset(offset).limit(limit))).scalars().all()
    if rows or patient_id:
        await access.log_access(db, user, resource, how, patient_id, len(rows))
    return list(rows)


async def _get_patient_or_404(db: AsyncSession, tenant_id, patient_id: str) -> ClinicPatient:
    patient = (await db.execute(
        select(ClinicPatient).where(ClinicPatient.id == patient_id, ClinicPatient.tenant_id == tenant_id)
    )).scalar_one_or_none()
    if not patient:
        raise HTTPException(status_code=404, detail="الملف الطبي للمريض غير موجود")
    return patient


def _require_privacy(user: User) -> None:
    if not can(user, "clinic:privacy"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="لا تملك صلاحية مسؤول الخصوصية الطبية (clinic:privacy)")


@router.get("/clinicians")
async def list_clinicians(
    department_id: str | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Users of the workspace who act clinically (clinic:doctor or clinic:nurse), for booking and care
    teams; with department_id, the doctors on that department's roster (#36)."""
    return await access.clinicians(db, current_user.tenant_id, department_id=department_id)


@router.post("/patients/{patient_id}/break-glass")
async def break_glass(
    patient_id: str,
    payload: BreakGlassRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if not access.is_clinician(current_user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="الوصول الطارئ متاح للأطباء وطاقم التمريض فقط")
    reason = payload.reason.strip()
    if len(reason) < 10:
        raise HTTPException(status_code=400, detail="اذكر سبب الوصول الطارئ بوضوح (10 أحرف على الأقل)")
    patient = await _get_patient_or_404(db, current_user.tenant_id, patient_id)
    now = datetime.now(UTC)
    grant = ClinicAccessGrant(
        tenant_id=current_user.tenant_id, patient_id=patient.id, user_id=current_user.id, reason=reason,
        starts_at=now, expires_at=now + timedelta(minutes=access.BREAK_GLASS_MINUTES),
    )
    db.add(grant)
    await db.flush()
    await audit_log(
        db, "clinic_access_grant", "break_glass", current_user.id, current_user.full_name, None,
        {"grant_id": grant.id, "patient_id": patient.id, "expires_at": grant.expires_at.isoformat()},
        f"وصول طارئ إلى الملف الطبي للمريض {patient.full_name}",
    )
    by, whose = isolated(current_user.full_name), isolated(patient.full_name)
    await access.notify_privacy_officers(
        db, current_user.tenant_id, title=("وصول طارئ إلى ملف طبي", "Emergency access to a medical record"),
        body=(f"{by} فتح الملف الطبي للمريض {whose} بالوصول الطارئ. السبب: {isolated(reason)}",
              f"{by} opened the medical record of {whose} with emergency access. "
              f"Reason: {isolated(reason)}"),
        data={"grant_id": grant.id, "patient_id": patient.id},
    )
    await db.commit()
    return {"id": grant.id, "patient_id": patient.id, "expires_at": grant.expires_at,
            "detail": f"تم فتح الملف الطبي لمدة {access.BREAK_GLASS_MINUTES} دقيقة، ويُسجَّل الوصول ويُراجع"}


@router.get("/patients/{patient_id}/care-team")
async def list_care_team(
    patient_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    await _get_patient_or_404(db, current_user.tenant_id, patient_id)
    if not _has_clinic_perm(current_user, "clinic:manage"):
        await access.require_clinical_access(db, current_user, patient_id)
    rows = (await db.execute(
        select(ClinicCareTeam, User.full_name, User.username)
        .join(User, User.id == ClinicCareTeam.user_id)
        .where(ClinicCareTeam.patient_id == patient_id, ClinicCareTeam.tenant_id == current_user.tenant_id,
               ClinicCareTeam.ended_at.is_(None))
        .order_by(ClinicCareTeam.created_at)
    )).all()
    return [{"id": m.id, "user_id": str(m.user_id), "full_name": name or username, "role": m.role,
             "created_at": m.created_at} for m, name, username in rows]


@router.post("/patients/{patient_id}/care-team")
async def add_care_team_member(
    patient_id: str,
    payload: CareTeamAdd,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _: User = Depends(require_clinic_manage),
):
    patient = await _get_patient_or_404(db, current_user.tenant_id, patient_id)
    person = await access.clinician(db, current_user.tenant_id, payload.user_id)
    await access.refuse_self_assignment(db, current_user, patient.id, person["id"])
    member = await access.add_to_care_team(db, current_user.tenant_id, patient.id, uuid.UUID(person["id"]),
                                           payload.role, current_user.id)
    if not member:
        raise HTTPException(status_code=409, detail="هذا المستخدم ضمن فريق رعاية المريض بالفعل")
    await audit_log(
        db, "clinic_care_team", "add_member", current_user.id, current_user.full_name, None,
        {"patient_id": patient.id, "user_id": person["id"], "role": payload.role},
        f"إضافة {person['full_name']} إلى فريق رعاية المريض {patient.full_name}",
    )
    await db.commit()
    return {"id": member.id, "user_id": person["id"], "full_name": person["full_name"], "role": member.role,
            "created_at": member.created_at}


@router.delete("/patients/{patient_id}/care-team/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_care_team_member(
    patient_id: str,
    member_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _: User = Depends(require_clinic_manage),
):
    patient = await _get_patient_or_404(db, current_user.tenant_id, patient_id)
    member = (await db.execute(select(ClinicCareTeam).where(
        ClinicCareTeam.id == member_id, ClinicCareTeam.patient_id == patient.id,
        ClinicCareTeam.tenant_id == current_user.tenant_id, ClinicCareTeam.ended_at.is_(None),
    ))).scalar_one_or_none()
    if not member:
        raise HTTPException(status_code=404, detail="العضو غير موجود في فريق رعاية المريض")
    member.ended_at = datetime.now(UTC)
    await audit_log(
        db, "clinic_care_team", "remove_member", current_user.id, current_user.full_name, None,
        {"patient_id": patient.id, "user_id": str(member.user_id), "member_id": member.id},
        f"إزالة عضو من فريق رعاية المريض {patient.full_name}",
    )
    await db.commit()


@router.get("/access-log")
async def list_access_log(
    patient_id: str | None = None,
    user_id: uuid.UUID | None = None,
    since: datetime | None = None,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_privacy(current_user)
    query = (
        select(ClinicAccessLog, ClinicPatient.full_name)
        .outerjoin(ClinicPatient, ClinicPatient.id == ClinicAccessLog.patient_id)
        .where(ClinicAccessLog.tenant_id == current_user.tenant_id)
    )
    if patient_id:
        query = query.where(ClinicAccessLog.patient_id == patient_id)
    if user_id:
        query = query.where(ClinicAccessLog.user_id == user_id)
    if since:
        query = query.where(ClinicAccessLog.created_at >= since)
    total = await db.scalar(select(func.count()).select_from(query.subquery()))
    rows = (await db.execute(query.order_by(ClinicAccessLog.created_at.desc()).offset(offset).limit(limit))).all()
    return {"total": total or 0, "items": [{**_row(r), "patient_name": name} for r, name in rows]}


@router.get("/break-glass")
async def list_break_glass(
    unreviewed: bool = False,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_privacy(current_user)
    query = (
        select(ClinicAccessGrant, ClinicPatient.full_name, User.full_name)
        .join(ClinicPatient, ClinicPatient.id == ClinicAccessGrant.patient_id)
        .join(User, User.id == ClinicAccessGrant.user_id)
        .where(ClinicAccessGrant.tenant_id == current_user.tenant_id)
    )
    if unreviewed:
        query = query.where(ClinicAccessGrant.reviewed_at.is_(None))
    rows = (await db.execute(query.order_by(ClinicAccessGrant.starts_at.desc()).offset(offset).limit(limit))).all()
    now = datetime.now(UTC)

    def state(g: ClinicAccessGrant) -> str:
        if g.revoked_at:
            return "revoked"
        return "active" if g.expires_at > now else "expired"

    return [{**_row(g), "patient_name": patient_name, "user_name": user_name, "state": state(g)}
            for g, patient_name, user_name in rows]


async def _grant_or_404(db: AsyncSession, tenant_id, grant_id: str) -> ClinicAccessGrant:
    grant = (await db.execute(select(ClinicAccessGrant).where(
        ClinicAccessGrant.id == grant_id, ClinicAccessGrant.tenant_id == tenant_id,
    ))).scalar_one_or_none()
    if not grant:
        raise HTTPException(status_code=404, detail="طلب الوصول الطارئ غير موجود")
    return grant


@router.post("/break-glass/{grant_id}/review")
async def review_break_glass(
    grant_id: str,
    payload: BreakGlassReview,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_privacy(current_user)
    grant = await _grant_or_404(db, current_user.tenant_id, grant_id)
    grant.reviewed_by = current_user.id
    grant.reviewed_at = datetime.now(UTC)
    grant.review_note = payload.note.strip() or None
    await audit_log(
        db, "clinic_access_grant", "review", current_user.id, current_user.full_name, None,
        {"grant_id": grant.id}, "مراجعة وصول طارئ إلى ملف طبي",
    )
    await db.commit()
    return _row(grant)


@router.post("/break-glass/{grant_id}/revoke")
async def revoke_break_glass(
    grant_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    _require_privacy(current_user)
    grant = await _grant_or_404(db, current_user.tenant_id, grant_id)
    if not grant.revoked_at:
        grant.revoked_at = datetime.now(UTC)
        await audit_log(
            db, "clinic_access_grant", "revoke", current_user.id, current_user.full_name, None,
            {"grant_id": grant.id}, "إلغاء وصول طارئ إلى ملف طبي",
        )
        await db.commit()
    return _row(grant)


# ─── Patients Master Index (EMR) ────────────────────────────────────────────
MAX_PAGE_SIZE = 100


async def _page(db: AsyncSession, query, page: int, page_size: int) -> tuple[list, int, int]:
    """One page of a list query: (rows, total, pages)."""
    total = await db.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0
    rows = (await db.execute(query.offset((page - 1) * page_size).limit(page_size))).scalars().all()
    return list(rows), total, max(1, -(-total // page_size))


@router.get("/patients")
async def list_patients(
    search: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=MAX_PAGE_SIZE),
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
):
    """A page of the patient index, searched by name, MRN, national id or phone (#39). Clinical
    fields only where the user reaches the patient; the rows read clinically are logged (#113)."""
    query = select(ClinicPatient).where(ClinicPatient.tenant_id == tenant_id)
    if search and search.strip():
        s = f"%{search.strip()}%"
        query = query.where(
            or_(
                ClinicPatient.full_name.ilike(s),
                ClinicPatient.patient_mrn.ilike(s),
                ClinicPatient.national_id.ilike(s),
                ClinicPatient.phone.ilike(s),
            )
        )
    query = query.order_by(ClinicPatient.created_at.desc(), ClinicPatient.id)
    patients, total, pages = await _page(db, query, page, page_size)
    reach = await access.access_by_patient(db, current_user, [p.id for p in patients])
    if reach:
        hows = set(reach.values())
        await access.log_access(db, current_user, "patient", hows.pop() if len(hows) == 1 else "team", None, len(reach))
    return {"items": [_patient_out(p, reach.get(p.id)) for p in patients], "total": total, "page": page, "pages": pages}


@router.post("/patients")
async def create_patient(
    payload: PatientCreate,
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
    _: User = Depends(require_clinic_manage),
):
    # Check for MRN duplication within tenant
    dup = (await db.execute(
        select(ClinicPatient).where(
            ClinicPatient.tenant_id == tenant_id,
            ClinicPatient.patient_mrn == payload.patient_mrn,
        )
    )).scalar_one_or_none()
    if dup:
        raise HTTPException(status_code=400, detail=f"رقم الملف الطبي {payload.patient_mrn} مسجل مسبقاً")

    patient = ClinicPatient(
        tenant_id=tenant_id,
        patient_mrn=payload.patient_mrn,
        full_name=payload.full_name,
        national_id=payload.national_id,
        phone=payload.phone,
        gender=payload.gender,
        date_of_birth=payload.date_of_birth,
        blood_group=payload.blood_group,
        allergies=payload.allergies,
        chronic_conditions=payload.chronic_conditions,
        insurance_provider=payload.insurance_provider,
        insurance_policy_no=payload.insurance_policy_no,
        copay_percent=payload.copay_percent,
        created_by=current_user.full_name,
    )
    db.add(patient)
    await audit_log(
        db,
        "clinic_patient",
        "create_patient",
        current_user.id,
        current_user.full_name,
        None,
        {"patient_mrn": patient.patient_mrn, "full_name": patient.full_name},
        f"تسجيل مريض جديد: {patient.full_name} ({patient.patient_mrn})",
    )
    if access.is_clinician(current_user):
        # A clinician registering a patient is caring for them.
        await db.flush()
        await access.add_to_care_team(db, tenant_id, patient.id, current_user.id,
                                      "attending" if can(current_user, "clinic:doctor") else "nurse", current_user.id)
    await db.commit()
    await db.refresh(patient)
    return _patient_out(patient, await access.clinical_access(db, current_user, patient.id))


@router.get("/patients/{patient_id}")
async def get_patient(
    patient_id: str,
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
):
    patient = await _get_patient_or_404(db, tenant_id, patient_id)
    how = await access.clinical_access(db, current_user, patient.id)
    if how:
        await access.log_access(db, current_user, "patient", how, patient.id, 1)
    return _patient_out(patient, how)


@router.put("/patients/{patient_id}")
async def update_patient(
    patient_id: str,
    payload: PatientUpdate,
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
    _: User = Depends(require_clinic_manage),
):
    q = await db.execute(
        select(ClinicPatient).where(ClinicPatient.id == patient_id, ClinicPatient.tenant_id == tenant_id)
    )
    patient = q.scalar_one_or_none()
    if not patient:
        raise HTTPException(status_code=404, detail="الملف الطبي للمريض غير موجود")

    changes = {k: v for k, v in payload.model_dump(exclude_unset=True).items() if v is not None}
    if any(f in changes for f in access.CLINICAL_FIELDS):
        await access.require_clinical_access(db, current_user, patient.id)
    for k, v in changes.items():
        setattr(patient, k, v)
    patient.updated_by = current_user.full_name

    await audit_log(
        db,
        "clinic_patient",
        "update_patient",
        current_user.id,
        current_user.full_name,
        None,
        {"patient_id": patient.id, "full_name": patient.full_name},
        f"تحديث بيانات المريض: {patient.full_name}",
    )
    await db.commit()
    await db.refresh(patient)
    return _patient_out(patient, await access.clinical_access(db, current_user, patient.id))


@router.delete("/patients/{patient_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_patient(
    patient_id: str,
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
    _: User = Depends(require_clinic_manage),
):
    q = await db.execute(
        select(ClinicPatient).where(ClinicPatient.id == patient_id, ClinicPatient.tenant_id == tenant_id)
    )
    patient = q.scalar_one_or_none()
    if not patient:
        raise HTTPException(status_code=404, detail="الملف الطبي للمريض غير موجود")

    name = patient.full_name
    await audit_log(
        db,
        "clinic_patient",
        "delete_patient",
        current_user.id,
        current_user.full_name,
        None,
        {"patient_id": patient_id, "full_name": name},
        f"حذف الملف الطبي للمريض: {name}",
    )
    visits = (await db.execute(select(ClinicAppointment.id).where(
        ClinicAppointment.tenant_id == tenant_id, ClinicAppointment.patient_id == patient_id))).scalars().all()
    await db.delete(patient)
    await scheduling.forget(db, [uuid.UUID(v) for v in visits if bookings.shared(v)])  # they hold the name and the phone
    await db.commit()


# ─── Appointments & Scheduling ──────────────────────────────────────────────
@router.get("/appointments")
async def list_appointments(
    search: str | None = None,
    doctor_name: str | None = None,
    appointment_date: str | None = None,
    status_filter: str | None = Query(None, alias="status"),
    warehouse_id: uuid.UUID | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=MAX_PAGE_SIZE),
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
):
    """A page of appointments, searched by patient, doctor or reference, with the filters (#39): the branches the
    user reads, or the one named."""
    query = select(ClinicAppointment).where(ClinicAppointment.tenant_id == tenant_id,
                                            *await branches.seen(db, current_user, ClinicAppointment, warehouse_id))
    if search and search.strip():
        s = f"%{search.strip()}%"
        query = query.where(
            or_(
                ClinicAppointment.patient_name.ilike(s),
                ClinicAppointment.appointment_ref.ilike(s),
                ClinicAppointment.doctor_name.ilike(s),
            )
        )
    if doctor_name:
        query = query.where(ClinicAppointment.doctor_name == doctor_name)
    if appointment_date:
        query = query.where(ClinicAppointment.appointment_date == appointment_date)
    if status_filter:
        query = query.where(ClinicAppointment.status == status_filter)

    query = query.order_by(ClinicAppointment.appointment_date.desc(), ClinicAppointment.queue_number.asc(),
                           ClinicAppointment.id)
    rows, total, pages = await _page(db, query, page, page_size)
    return {"items": [_row(a) for a in rows], "total": total, "page": page, "pages": pages}


@router.post("/appointments")
async def create_appointment(
    payload: AppointmentCreate,
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
    _: User = Depends(require_clinic_booking),
):
    # Referential integrity check
    patient = (await db.execute(
        select(ClinicPatient).where(ClinicPatient.id == payload.patient_id, ClinicPatient.tenant_id == tenant_id)
    )).scalar_one_or_none()
    if not patient:
        raise HTTPException(status_code=404, detail="المريض غير مسجل في قاعدة البيانات الطبية")

    doctor = await access.clinician(db, tenant_id, payload.doctor_user_id) if payload.doctor_user_id else None
    if doctor:
        await access.refuse_self_assignment(db, current_user, patient.id, doctor["id"])
    doctor_name = doctor["full_name"] if doctor else payload.doctor_name.strip()
    if not doctor_name:
        raise HTTPException(status_code=400, detail="اختر الطبيب المعالج للموعد")

    # Department and room from the master (#36); the roster decides them for a rostered doctor.
    dep = await sched.department(db, tenant_id, payload.department_id) if payload.department_id else None
    if payload.room_id:
        await sched.room(db, tenant_id, payload.room_id)
    slot = sched.normalize_slot(payload.time_slot)
    sched.parse_date(payload.appointment_date)
    doctor_uuid = uuid.UUID(doctor["id"]) if doctor else None
    await bookings.catch_up(db, doctor_id=doctor_uuid, day=payload.appointment_date, room_id=payload.room_id)
    who = await scheduling.person(db, name=doctor_name, user_id=doctor_uuid)
    where = await bookings.where(db, tenant_id, who=who.id, doctor_id=doctor_uuid, day=payload.appointment_date, slot=slot,
                                 department_id=dep.id if dep else None, room_id=payload.room_id)
    if where["department_id"] and (not dep or dep.id != where["department_id"]):
        dep = await sched.department(db, tenant_id, where["department_id"], active_only=False)
    if not dep and payload.department.strip():
        dep = await sched.department_by_name(db, tenant_id, payload.department)
    department_name = dep.name if dep else payload.department.strip()
    if not department_name:
        raise HTTPException(status_code=400, detail="اختر القسم / العيادة")

    branch = await branches.said(db, current_user, payload.warehouse_id)
    booking = await scheduling.book(
        db, name=patient.full_name, phone=patient.phone, by=current_user.id, resource_id=who.id, warehouse_id=branch,
        place_id=bookings.place(where), start=where["start"], minutes=where["minutes"])
    ref = f"APT-{uuid.uuid4().hex[:6].upper()}"
    q_count = await db.execute(
        select(func.count(ClinicAppointment.id)).where(
            ClinicAppointment.tenant_id == tenant_id,
            ClinicAppointment.appointment_date == payload.appointment_date,
            ClinicAppointment.doctor_name == doctor_name,
            ClinicAppointment.warehouse_id == branch,
        )
    )
    queue_no = (q_count.scalar() or 0) + 1

    appt = ClinicAppointment(
        id=str(booking.id),
        tenant_id=tenant_id,
        appointment_ref=ref,
        warehouse_id=branch,
        patient_id=patient.id,
        patient_name=patient.full_name,
        doctor_name=doctor_name,
        doctor_user_id=doctor_uuid,
        department=department_name,
        department_id=dep.id if dep else None,
        room_id=where["room_id"],
        queue_number=queue_no,
        consultation_fee=payload.consultation_fee,
        chief_complaint=payload.chief_complaint,
        created_by=current_user.full_name,
    )
    await bookings.write_down(db, appt, booking)
    db.add(appt)
    if doctor:
        await access.add_to_care_team(db, tenant_id, patient.id, appt.doctor_user_id,
                                      "attending" if doctor["is_doctor"] else "nurse", current_user.id)
    await audit_log(
        db,
        "clinic_appointment",
        "create_appointment",
        current_user.id,
        current_user.full_name,
        None,
        {"appointment_ref": ref, "patient_name": appt.patient_name, "doctor": appt.doctor_name},
        f"حجز موعد جديد: {appt.patient_name} مع {appt.doctor_name} بتاريخ {appt.appointment_date}",
        branch_id=appt.warehouse_id,
    )
    await db.commit()
    await db.refresh(appt)
    return appt


@router.post("/appointments/{appt_id}/status")
async def update_appointment_status(
    appt_id: str,
    payload: AppointmentStatusUpdate,
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
    _: User = Depends(require_clinic_queue),
):
    q = await db.execute(
        select(ClinicAppointment).where(ClinicAppointment.id == appt_id, ClinicAppointment.tenant_id == tenant_id)
    )
    appt = q.scalar_one_or_none()
    if not appt:
        raise HTTPException(status_code=404, detail="الموعد الطبي غير موجود")
    await branches.must_change_visit(db, current_user, appt)

    if payload.status not in bookings.STEP:
        raise HTTPException(status_code=400, detail="حالة الموعد غير معروفة")
    old_status = appt.status
    if await bookings.has_booking(db, appt):
        await scheduling.set_status(db, uuid.UUID(appt.id), bookings.STEP[payload.status], by=current_user.id)
    else:
        appt.status = payload.status
    appt.updated_by = current_user.full_name

    # Auto-billing when appointment is marked completed
    if payload.status == "completed" and appt.consultation_fee > 0:
        inv_existing = (await db.execute(
            select(ClinicInvoice).where(ClinicInvoice.appointment_id == appt.id, ClinicInvoice.tenant_id == tenant_id)
        )).scalar_one_or_none()

        if not inv_existing:
            patient = (await db.execute(
                select(ClinicPatient).where(ClinicPatient.id == appt.patient_id, ClinicPatient.tenant_id == tenant_id)
            )).scalar_one_or_none()

            copay = patient.copay_percent if patient else 0.0
            total = round(appt.consultation_fee, 2)
            ins_amt = round(total * (copay / 100.0), 2)
            pat_amt = round(total - ins_amt, 2)

            inv = ClinicInvoice(
                tenant_id=tenant_id,
                invoice_ref=f"INV-{uuid.uuid4().hex[:6].upper()}",
                patient_id=appt.patient_id,
                patient_name=appt.patient_name,
                appointment_id=appt.id,
                warehouse_id=appt.warehouse_id,
                charges=[{"description": f"رسوم كشف واستشارة — {appt.doctor_name} ({appt.department})", "amount": appt.consultation_fee}],
                total=total,
                copay_percent=copay,
                insurance_amount=ins_amt,
                patient_amount=pat_amt,
                paid_amount=0.0,
                status="pending",
                created_by=current_user.full_name,
            )
            db.add(inv)
            await db.flush()

            if patient and ins_amt > 0:
                await _ensure_insurance_claim(db, tenant_id, patient, inv, current_user)

    await audit_log(
        db,
        "clinic_appointment",
        "update_appointment_status",
        current_user.id,
        current_user.full_name,
        None,
        {"appointment_ref": appt.appointment_ref, "from": old_status, "to": appt.status},
        f"تغيير حالة الموعد {appt.appointment_ref} إلى {appt.status}",
        branch_id=appt.warehouse_id,
    )
    await db.commit()
    await db.refresh(appt)
    return appt


@router.post("/appointments/{appt_id}/cancel")
async def cancel_appointment(
    appt_id: str,
    payload: AppointmentCancelRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
    _: User = Depends(require_clinic_manage),
):
    q = await db.execute(
        select(ClinicAppointment).where(ClinicAppointment.id == appt_id, ClinicAppointment.tenant_id == tenant_id)
    )
    appt = q.scalar_one_or_none()
    if not appt:
        raise HTTPException(status_code=404, detail="الموعد الطبي غير موجود")
    await branches.must_change_visit(db, current_user, appt)

    if await bookings.has_booking(db, appt):
        await scheduling.set_status(db, uuid.UUID(appt.id), scheduling.CANCELLED, by=current_user.id, reason=payload.reason)
    appt.status = "cancelled"
    appt.cancellation_reason = payload.reason
    appt.updated_by = current_user.full_name
    await audit_log(
        db,
        "clinic_appointment",
        "cancel_appointment",
        current_user.id,
        current_user.full_name,
        None,
        {"appointment_ref": appt.appointment_ref},
        f"إلغاء الموعد {appt.appointment_ref}",
        branch_id=appt.warehouse_id,
    )
    await db.commit()
    await db.refresh(appt)
    return appt


@router.post("/appointments/{appt_id}/reschedule")
async def reschedule_appointment(
    appt_id: str,
    payload: AppointmentRescheduleRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
    _: User = Depends(require_clinic_manage),
):
    q = await db.execute(
        select(ClinicAppointment).where(ClinicAppointment.id == appt_id, ClinicAppointment.tenant_id == tenant_id)
    )
    appt = q.scalar_one_or_none()
    if not appt:
        raise HTTPException(status_code=404, detail="الموعد الطبي غير موجود")
    await branches.must_change_visit(db, current_user, appt)

    sched.parse_date(payload.new_date)
    slot = sched.normalize_slot(payload.new_time_slot)
    old_slot = f"{appt.appointment_date} {appt.time_slot}"
    known = await bookings.has_booking(db, appt)
    await bookings.catch_up(db, doctor_id=appt.doctor_user_id, day=payload.new_date, room_id=appt.room_id)
    who = await scheduling.person(db, name=appt.doctor_name, user_id=appt.doctor_user_id)
    where = await bookings.where(db, tenant_id, who=who.id, doctor_id=appt.doctor_user_id, day=payload.new_date, slot=slot,
                                 department_id=appt.department_id, room_id=appt.room_id)
    await bookings.move(db, appt, known, who.id, where, current_user.id)
    appt.updated_by = current_user.full_name
    await audit_log(
        db,
        "clinic_appointment",
        "reschedule_appointment",
        current_user.id,
        current_user.full_name,
        None,
        {"appointment_ref": appt.appointment_ref, "old_slot": old_slot, "new_slot": f"{payload.new_date} {appt.time_slot}"},
        f"إعادة جدولة الموعد {appt.appointment_ref} من {old_slot} إلى {payload.new_date} {appt.time_slot}",
        branch_id=appt.warehouse_id,
    )
    await db.commit()
    await db.refresh(appt)
    return appt


# ─── Clinical Encounters & Diagnoses ────────────────────────────────────────
@router.get("/encounters")
async def list_encounters(
    patient_id: str | None = None,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
):
    return await _clinical_list(db, current_user, ClinicEncounter, "encounters", patient_id, None, [], limit, offset)


@router.post("/encounters")
async def create_encounter(
    payload: EncounterCreate,
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
    _: User = Depends(require_clinic_doctor),
):
    # Validate patient existence
    patient = (await db.execute(
        select(ClinicPatient).where(ClinicPatient.id == payload.patient_id, ClinicPatient.tenant_id == tenant_id)
    )).scalar_one_or_none()
    if not patient:
        raise HTTPException(status_code=404, detail="المريض غير مسجل في النظام")
    await access.require_clinical_access(db, current_user, patient.id)
    doctor_id, doctor_name = await access.writing_doctor(db, current_user, payload.doctor_user_id, payload.doctor_name)

    ref = f"ENC-{uuid.uuid4().hex[:6].upper()}"
    encounter = ClinicEncounter(
        tenant_id=tenant_id,
        encounter_ref=ref,
        warehouse_id=await branches.working_in(db, current_user, payload.warehouse_id),
        patient_id=patient.id,
        patient_name=patient.full_name,
        doctor_name=doctor_name,
        doctor_user_id=doctor_id,
        department=payload.department,
        encounter_date=payload.encounter_date,
        bp_systolic=payload.bp_systolic,
        bp_diastolic=payload.bp_diastolic,
        heart_rate=payload.heart_rate,
        temperature=payload.temperature,
        spo2=payload.spo2,
        blood_glucose=payload.blood_glucose,
        chief_complaint=payload.chief_complaint,
        icd10_code=payload.icd10_code,
        icd10_description=payload.icd10_description,
        clinical_notes=payload.clinical_notes,
        created_by=current_user.full_name,
    )
    db.add(encounter)
    await audit_log(
        db,
        "clinic_encounter",
        "create_encounter",
        current_user.id,
        current_user.full_name,
        None,
        {"encounter_ref": ref, "patient_name": patient.full_name},
        f"تسجيل كشف سريري جديد {ref} للمريض {patient.full_name}",
        branch_id=encounter.warehouse_id,
    )
    await db.commit()
    await db.refresh(encounter)
    return encounter


# ─── Electronic Prescriptions (e-Rx) ────────────────────────────────────────
@router.get("/prescriptions")
async def list_prescriptions(
    patient_id: str | None = None,
    status_filter: str | None = Query(None, alias="status"),
    warehouse_id: uuid.UUID | None = None,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
):
    filters = [ClinicPrescription.status == status_filter] if status_filter else []
    return await _clinical_list(db, current_user, ClinicPrescription, "prescriptions", patient_id,
                                "clinic:dispense", filters, limit, offset,
                                queue_filters=await branches.seen(db, current_user, ClinicPrescription, warehouse_id))


@router.post("/prescriptions")
async def create_prescription(
    payload: PrescriptionCreate,
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
    _: User = Depends(require_clinic_doctor),
):
    patient = (await db.execute(
        select(ClinicPatient).where(ClinicPatient.id == payload.patient_id, ClinicPatient.tenant_id == tenant_id)
    )).scalar_one_or_none()
    if not patient:
        raise HTTPException(status_code=404, detail="المريض غير مسجل في النظام")
    await access.require_clinical_access(db, current_user, patient.id)
    doctor_id, doctor_name = await access.writing_doctor(db, current_user, payload.doctor_user_id, payload.doctor_name)

    if allergies.clashes(patient.allergies, payload.medication_name) and not payload.allergy_override:
        return JSONResponse(status_code=400, content={"code": "allergy", **allergies.refusal(patient.allergies)})

    ref = f"RX-{uuid.uuid4().hex[:6].upper()}"
    rx = ClinicPrescription(
        tenant_id=tenant_id,
        rx_ref=ref,
        encounter_ref=payload.encounter_ref or f"ENC-{uuid.uuid4().hex[:6].upper()}",
        warehouse_id=await branches.of_encounter(db, payload.encounter_ref) or await branches.working_in(db, current_user, payload.warehouse_id),
        patient_id=patient.id,
        patient_name=patient.full_name,
        doctor_name=doctor_name,
        doctor_user_id=doctor_id,
        issue_date=payload.issue_date,
        medication_name=payload.medication_name,
        dosage=payload.dosage,
        frequency=payload.frequency,
        duration_days=payload.duration_days,
        quantity=payload.quantity,
        instructions=payload.instructions,
        status="pending",
        created_by=current_user.full_name,
    )
    db.add(rx)
    await audit_log(
        db,
        "clinic_prescription",
        "create_prescription",
        current_user.id,
        current_user.full_name,
        None,
        {"rx_ref": ref, "patient": patient.full_name},
        f"إصدار روشتة طبية رقم {ref} للمريض {patient.full_name}",
        branch_id=rx.warehouse_id,
    )
    await db.commit()
    await db.refresh(rx)
    return rx


async def _priced_medicine(db: AsyncSession, medication: str, user: User):
    """The product a medicine is dispensed as (matched by trade or scientific name), with its price.
    Refused when there is none: 0 is a price nobody set, and a price is never made up."""
    product = (await db.execute(text("""
        SELECT id, retail_price FROM products
        WHERE tenant_id = :tid AND is_active AND (name ILIKE :m OR extra->>'scientific_name' ILIKE :m) ORDER BY name LIMIT 1
    """), {"tid": bound_tenant_id(), "m": f"%{medication}%"})).first()
    if product is not None and (product.retail_price or 0) > 0:
        return product
    from app.platform.permissions.access import can

    missing = "لسه من غير سعر" if product is not None else "مش متسجل في المنتجات"
    who = "حط له سعر من المنتجات الأول." if can(user, "inventory") else "اطلب من المدير يحط له سعر من المنتجات."
    raise HTTPException(status_code=400, detail=f"«{medication}» {missing}، فما ينفعش يتصرف. {who}")


@router.post("/prescriptions/{rx_id}/dispense")
async def dispense_prescription(
    rx_id: str,
    payload: PrescriptionDispenseRequest = PrescriptionDispenseRequest(),
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
    _: User = Depends(require_clinic_dispense),
):
    q = await db.execute(
        select(ClinicPrescription).where(ClinicPrescription.id == rx_id, ClinicPrescription.tenant_id == tenant_id)
    )
    rx = q.scalar_one_or_none()
    if not rx:
        raise HTTPException(status_code=404, detail="الروشتة الطبية غير موجودة")
    await branches.must_change_in(db, current_user, rx.warehouse_id, missing="الروشتة الطبية غير موجودة", what="الروشتة دي")
    if rx.status == "dispensed":
        raise HTTPException(status_code=400, detail="تم صرف هذه الروشتة مسبقاً")

    product = await _priced_medicine(db, rx.medication_name, current_user)
    unit_price = float(product.retail_price)
    warehouse = await branches.of(db, current_user, rx, payload.warehouse_id)
    rx.status = "dispensed"
    rx.dispensed_at = datetime.now(UTC)
    rx.dispensed_by = current_user.full_name
    qty_dispensed = payload.quantity or rx.quantity or 1

    # Stock leaves through the one stock path (ADR-006 phase 4): in a pharmacy-tracking
    # workspace its batches go first-expiry-first-out.
    try:
        from app.activities.general.modules.inventory.models.stock import MovementType
        from app.activities.general.modules.inventory.services.stock import apply_movement, get_balance
        from app.activities.pharmacy.modules.pharmacy.models import PharmacyPrescription

        if await get_balance(db, product.id, warehouse, for_update=True) >= qty_dispensed:
            async with db.begin_nested():  # no valid batch: dispensing still records, stock untouched
                await apply_movement(db, product_id=product.id, warehouse_id=warehouse, movement_type=MovementType.sale,
                                     qty=qty_dispensed, unit_price=unit_price, created_by=current_user.id,
                                     ref_type="clinic_dispense", note=f"صرف روشتة عيادة: {rx.medication_name}")
        db.add(PharmacyPrescription(
            tenant_id=tenant_id,
            rx_number=f"PH-RX-{clock.today():%Y%m%d}-{uuid.uuid4().hex[:4].upper()}",
            patient_name=rx.patient_name, patient_phone="", doctor_name=rx.doctor_name,
            doctor_license="MED-LIC-AUTO", diagnosis="صرف عيادات خارجية", insurance_company="",
            copay_percentage=0.0, total_amount=round(unit_price * qty_dispensed, 2),
            patient_paid=round(unit_price * qty_dispensed, 2), insurance_covered=0.0, status="dispensed",
        ))
    except Exception:
        logger.warning("Clinic dispense: stock not deducted for %s", rx.medication_name, exc_info=True)

    # Create medication invoice
    total_med_cost = round(unit_price * qty_dispensed, 2)
    patient = (await db.execute(
        select(ClinicPatient).where(ClinicPatient.id == rx.patient_id, ClinicPatient.tenant_id == tenant_id)
    )).scalar_one_or_none()

    copay = patient.copay_percent if patient else 0.0
    ins_share = round(total_med_cost * (copay / 100.0), 2)
    pat_share = round(total_med_cost - ins_share, 2)

    inv = ClinicInvoice(
        tenant_id=tenant_id,
        invoice_ref=f"INV-RX-{uuid.uuid4().hex[:6].upper()}",
        warehouse_id=warehouse,
        patient_id=rx.patient_id,
        patient_name=rx.patient_name,
        encounter_ref=rx.encounter_ref,
        # Neutral line text: billing staff see the invoice, not the medication (#131).
        charges=[{"description": f"صرف أدوية — روشتة {rx.rx_ref}", "amount": total_med_cost}],
        total=total_med_cost,
        copay_percent=copay,
        insurance_amount=ins_share,
        patient_amount=pat_share,
        paid_amount=0.0,
        status="pending",
        created_by=current_user.full_name,
    )
    db.add(inv)
    await db.flush()

    if patient and ins_share > 0:
        await _ensure_insurance_claim(db, tenant_id, patient, inv, current_user)

    await audit_log(
        db,
        "clinic_prescription",
        "dispense_prescription",
        current_user.id,
        current_user.full_name,
        None,
        {"rx_ref": rx.rx_ref, "quantity": qty_dispensed, "cost": total_med_cost},
        f"صرف روشتة طبية رقم {rx.rx_ref} للمريض {rx.patient_name}",
        branch_id=rx.warehouse_id,
    )
    await db.commit()
    await db.refresh(rx)
    return rx


# ─── Laboratory & Diagnostics ───────────────────────────────────────────────
@router.get("/lab-orders")
async def list_lab_orders(
    patient_id: str | None = None,
    status_filter: str | None = Query(None, alias="status"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
):
    filters = [ClinicLabOrder.status == status_filter] if status_filter else []
    return await _clinical_list(db, current_user, ClinicLabOrder, "lab_orders", patient_id,
                                "clinic:lab", filters, limit, offset)


@router.post("/lab-orders")
async def create_lab_order(
    payload: LabOrderCreate,
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
    _: User = Depends(require_clinic_doctor),
):
    patient = (await db.execute(
        select(ClinicPatient).where(ClinicPatient.id == payload.patient_id, ClinicPatient.tenant_id == tenant_id)
    )).scalar_one_or_none()
    if not patient:
        raise HTTPException(status_code=404, detail="المريض غير مسجل في النظام")
    await access.require_clinical_access(db, current_user, patient.id)
    doctor_id, doctor_name = await access.writing_doctor(db, current_user, payload.doctor_user_id, payload.doctor_name)

    ref = f"LAB-{uuid.uuid4().hex[:6].upper()}"
    order = ClinicLabOrder(
        tenant_id=tenant_id,
        order_ref=ref,
        warehouse_id=await branches.working_in(db, current_user, payload.warehouse_id),
        patient_id=patient.id,
        patient_name=patient.full_name,
        doctor_name=doctor_name,
        doctor_user_id=doctor_id,
        test_name=payload.test_name,
        category=payload.category,
        specimen_barcode=payload.specimen_barcode.strip() or ref,
        reference_range=payload.reference_range,
        result_value="قيد الفحص والتحليل",
        status="ordered",
        test_fee=payload.test_fee,
        created_by=current_user.full_name,
    )
    db.add(order)
    await audit_log(
        db,
        "clinic_lab_order",
        "create_lab_order",
        current_user.id,
        current_user.full_name,
        None,
        {"order_ref": ref, "patient": patient.full_name},
        f"طلب تحليل مخبري جديد {ref} للمريض {patient.full_name}",
        branch_id=order.warehouse_id,
    )
    await db.commit()
    await db.refresh(order)
    return order


@router.post("/lab-orders/{order_id}/result")
async def record_lab_result(
    order_id: str,
    payload: LabResultUpdate,
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
    _: User = Depends(require_clinic_lab),
):
    q = await db.execute(
        select(ClinicLabOrder).where(ClinicLabOrder.id == order_id, ClinicLabOrder.tenant_id == tenant_id)
    )
    order = q.scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="طلب الفحص المخبري غير موجود")

    order.result_value = payload.result_value
    order.numeric_value = payload.numeric_value
    order.unit = payload.unit
    order.is_critical = payload.is_critical
    order.status = "reported"
    order.updated_by = current_user.full_name

    if payload.is_signed_off:
        order.is_signed_off = True
        order.signed_off_by = current_user.full_name
        order.signed_off_at = datetime.now(UTC)

    # Billing for lab order
    if order.test_fee > 0:
        inv_existing = (await db.execute(
            select(ClinicInvoice).where(
                ClinicInvoice.patient_id == order.patient_id,
                ClinicInvoice.encounter_ref == order.order_ref,
                ClinicInvoice.tenant_id == tenant_id,
            )
        )).scalar_one_or_none()

        if not inv_existing:
            patient = (await db.execute(
                select(ClinicPatient).where(ClinicPatient.id == order.patient_id, ClinicPatient.tenant_id == tenant_id)
            )).scalar_one_or_none()

            copay = patient.copay_percent if patient else 0.0
            total = round(order.test_fee, 2)
            ins_amt = round(total * (copay / 100.0), 2)
            pat_amt = round(total - ins_amt, 2)

            inv = ClinicInvoice(
                tenant_id=tenant_id,
                invoice_ref=f"INV-LAB-{uuid.uuid4().hex[:6].upper()}",
                warehouse_id=order.warehouse_id,
                patient_id=order.patient_id,
                patient_name=order.patient_name,
                encounter_ref=order.order_ref,
                charges=[{"description": f"رسوم فحص مخبري — طلب {order.order_ref}", "amount": order.test_fee}],
                total=total,
                copay_percent=copay,
                insurance_amount=ins_amt,
                patient_amount=pat_amt,
                paid_amount=0.0,
                status="pending",
                created_by=current_user.full_name,
            )
            db.add(inv)
            await db.flush()

            if patient and ins_amt > 0:
                await _ensure_insurance_claim(db, tenant_id, patient, inv, current_user)

    await audit_log(
        db,
        "clinic_lab_order",
        "record_lab_result",
        current_user.id,
        current_user.full_name,
        None,
        {"order_ref": order.order_ref},
        f"تسجيل واعتماد نتيجة الفحص المخبري {order.order_ref}",
        branch_id=order.warehouse_id,
    )
    await db.commit()
    await db.refresh(order)
    return order


# ─── Inpatient Beds Management ──────────────────────────────────────────────
@router.get("/beds")
async def list_beds(
    status_filter: str | None = Query(None, alias="status"),
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
):
    query = select(ClinicInpatientBed).where(ClinicInpatientBed.tenant_id == tenant_id)
    if status_filter:
        query = query.where(ClinicInpatientBed.status == status_filter)
    query = query.order_by(ClinicInpatientBed.ward_name, ClinicInpatientBed.bed_code)
    q = await db.execute(query)
    return q.scalars().all()


@router.post("/beds/{bed_id}/admit")
async def admit_bed(
    bed_id: str,
    payload: BedAdmitRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
    _: User = Depends(require_clinic_ward),
):
    q = await db.execute(
        select(ClinicInpatientBed).where(ClinicInpatientBed.id == bed_id, ClinicInpatientBed.tenant_id == tenant_id)
    )
    bed = q.scalar_one_or_none()
    if not bed:
        raise HTTPException(status_code=404, detail="السرير الطبي غير موجود")
    if bed.status == "occupied":
        raise HTTPException(status_code=400, detail="السرير مشغول حالياً بمريض آخر")

    patient = None
    if payload.patient_id:
        patient = (await db.execute(
            select(ClinicPatient).where(ClinicPatient.id == payload.patient_id, ClinicPatient.tenant_id == tenant_id)
        )).scalar_one_or_none()
        if not patient:
            raise HTTPException(status_code=404, detail="المريض المراد تنويمه غير مسجل في النظام")

    bed.status = "occupied"
    bed.current_patient_id = patient.id if patient else None
    bed.current_patient_name = patient.full_name if patient else payload.patient_name
    bed.admission_date = payload.admission_date or clock.today().isoformat()
    bed.updated_by = current_user.full_name

    await audit_log(
        db,
        "clinic_bed",
        "admit_bed",
        current_user.id,
        current_user.full_name,
        None,
        {"bed_code": bed.bed_code, "patient": bed.current_patient_name},
        f"تنويم في السرير {bed.bed_code} للمريض {bed.current_patient_name}",
    )
    await db.commit()
    await db.refresh(bed)
    return bed


@router.post("/beds/{bed_id}/discharge")
@router.post("/beds/{bed_id}/discharge-bill")
async def discharge_bed(
    bed_id: str,
    payload: InBranch = InBranch(),
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
    _: User = Depends(require_clinic_ward),
):
    q = await db.execute(
        select(ClinicInpatientBed).where(ClinicInpatientBed.id == bed_id, ClinicInpatientBed.tenant_id == tenant_id)
    )
    bed = q.scalar_one_or_none()
    if not bed:
        raise HTTPException(status_code=404, detail="السرير الطبي غير موجود")

    patient_name = bed.current_patient_name
    patient_id = bed.current_patient_id

    # Compute stay days
    days = 1
    try:
        adm = datetime.fromisoformat(bed.admission_date).date()
        days = max(1, (clock.today() - adm).days)
    except Exception:
        days = 1

    total_charge = round(bed.daily_rate * days, 2)
    rate = await access.in_shop_currency(db, bed.daily_rate)
    inv = None

    if patient_id or patient_name:
        patient = None
        if patient_id:
            patient = (await db.execute(
                select(ClinicPatient).where(ClinicPatient.id == patient_id, ClinicPatient.tenant_id == tenant_id)
            )).scalar_one_or_none()

        copay = patient.copay_percent if patient else 0.0
        ins_amt = round(total_charge * (copay / 100.0), 2)
        pat_amt = round(total_charge - ins_amt, 2)

        inv = ClinicInvoice(
            tenant_id=tenant_id,
            warehouse_id=await branches.said(db, current_user, payload.warehouse_id),
            invoice_ref=f"INV-BED-{uuid.uuid4().hex[:6].upper()}",
            patient_id=patient.id if patient else (patient_id or "N/A"),
            patient_name=patient.full_name if patient else patient_name,
            charges=[{
                "description": f"إقامة وتنويم سريري — {bed.ward_name} ({bed.bed_code}) لمدة {days} يوم بواقع {rate} لليوم",
                "amount": total_charge,
            }],
            total=total_charge,
            copay_percent=copay,
            insurance_amount=ins_amt,
            patient_amount=pat_amt,
            paid_amount=0.0,
            status="pending",
            created_by=current_user.full_name,
        )
        db.add(inv)
        await db.flush()

        if patient and ins_amt > 0:
            await _ensure_insurance_claim(db, tenant_id, patient, inv, current_user)

    bed.status = "cleaning"
    bed.current_patient_id = None
    bed.current_patient_name = ""
    bed.admission_date = ""
    bed.updated_by = current_user.full_name

    await audit_log(
        db,
        "clinic_bed",
        "discharge_bed",
        current_user.id,
        current_user.full_name,
        None,
        {"bed_code": bed.bed_code, "patient": patient_name, "days": days, "charge": total_charge},
        f"خروج المريض {patient_name} من السرير {bed.bed_code} وحساب إقامة {days} يوم بقيمة {total_charge}",
    )
    await db.commit()
    await db.refresh(bed)
    return {"bed": bed, "billed_days": days, "charge": total_charge, "invoice": inv}


@router.post("/beds/{bed_id}/clean")
async def clean_bed(
    bed_id: str,
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
    _: User = Depends(require_clinic_ward),
):
    q = await db.execute(
        select(ClinicInpatientBed).where(ClinicInpatientBed.id == bed_id, ClinicInpatientBed.tenant_id == tenant_id)
    )
    bed = q.scalar_one_or_none()
    if not bed:
        raise HTTPException(status_code=404, detail="السرير الطبي غير موجود")
    bed.status = "available"
    bed.updated_by = current_user.full_name
    await audit_log(
        db,
        "clinic_bed",
        "clean_bed",
        current_user.id,
        current_user.full_name,
        None,
        {"bed_code": bed.bed_code},
        f"اكتمال تعقيم وتجهيز السرير {bed.bed_code} وأصبح متاحاً",
    )
    await db.commit()
    await db.refresh(bed)
    return bed


# ─── Invoices & Billing ─────────────────────────────────────────────────────
@router.get("/invoices")
async def list_invoices(
    patient_id: str | None = None,
    warehouse_id: uuid.UUID | None = None,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
    _: User = Depends(require_clinic_billing),
):
    query = select(ClinicInvoice).where(ClinicInvoice.tenant_id == tenant_id, *await branches.seen(db, current_user, ClinicInvoice, warehouse_id))
    if patient_id:
        query = query.where(ClinicInvoice.patient_id == patient_id)
    query = query.order_by(ClinicInvoice.created_at.desc()).offset(offset).limit(limit)
    q = await db.execute(query)
    return q.scalars().all()


@router.post("/invoices")
async def create_invoice(
    payload: InvoiceCreate,
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
    _: User = Depends(require_clinic_billing),
):
    await _get_patient_or_404(db, tenant_id, payload.patient_id)  # this workspace's patient (was a 500)
    try:
        total = round(sum(float(c.get("amount", 0)) for c in payload.charges), 2)
    except (TypeError, ValueError):
        raise HTTPException(422, "مبلغ بند غير صالح") from None
    appt = await db.scalar(select(ClinicAppointment).where(
        ClinicAppointment.id == payload.appointment_id, ClinicAppointment.tenant_id == tenant_id)) if payload.appointment_id else None
    if appt:
        await branches.must_change_visit(db, current_user, appt)
    branch = (appt and appt.warehouse_id) or await branches.of_encounter(db, payload.encounter_ref) \
        or await branches.said(db, current_user, payload.warehouse_id)
    ref = f"INV-{uuid.uuid4().hex[:6].upper()}"
    copay = max(0.0, min(100.0, payload.copay_percent))
    insurance_amount = round(total * (copay / 100.0), 2)
    patient_amount = round(total - insurance_amount, 2)

    inv = ClinicInvoice(
        tenant_id=tenant_id,
        invoice_ref=ref,
        warehouse_id=branch,
        patient_id=payload.patient_id,
        patient_name=payload.patient_name,
        appointment_id=payload.appointment_id,
        encounter_ref=payload.encounter_ref,
        charges=payload.charges,
        total=total,
        copay_percent=copay,
        insurance_amount=insurance_amount,
        patient_amount=patient_amount,
        paid_amount=0.0,
        status="pending",
        created_by=current_user.full_name,
    )
    db.add(inv)
    await db.flush()

    patient = (await db.execute(
        select(ClinicPatient).where(ClinicPatient.id == payload.patient_id, ClinicPatient.tenant_id == tenant_id)
    )).scalar_one_or_none()
    if patient and insurance_amount > 0:
        await _ensure_insurance_claim(db, tenant_id, patient, inv, current_user)

    await audit_log(
        db,
        "clinic_invoice",
        "create_invoice",
        current_user.id,
        current_user.full_name,
        None,
        {"invoice_ref": ref, "total": total, "patient": payload.patient_name},
        f"إصدار فاتورة طبية جديدة {ref} للمريض {payload.patient_name} بإجمالي {total}",
        branch_id=inv.warehouse_id,
    )
    await db.commit()
    await db.refresh(inv)
    return inv


@router.post("/appointments/{appt_id}/bill")
async def bill_appointment(
    appt_id: str,
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
    _: User = Depends(require_clinic_billing),
):
    q = await db.execute(
        select(ClinicAppointment).where(ClinicAppointment.id == appt_id, ClinicAppointment.tenant_id == tenant_id)
    )
    appt = q.scalar_one_or_none()
    if not appt:
        raise HTTPException(status_code=404, detail="الموعد الطبي غير موجود")
    await branches.must_change_visit(db, current_user, appt)

    existing = await db.execute(
        select(ClinicInvoice).where(ClinicInvoice.appointment_id == appt_id, ClinicInvoice.tenant_id == tenant_id)
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="تم إصدار فاتورة لهذا الموعد مسبقاً")

    patient = (await db.execute(
        select(ClinicPatient).where(ClinicPatient.id == appt.patient_id, ClinicPatient.tenant_id == tenant_id)
    )).scalar_one_or_none()

    copay = patient.copay_percent if patient else 0.0
    total = round(appt.consultation_fee, 2)
    insurance_amount = round(total * (copay / 100.0), 2)
    patient_amount = round(total - insurance_amount, 2)

    inv = ClinicInvoice(
        tenant_id=tenant_id,
        invoice_ref=f"INV-{uuid.uuid4().hex[:6].upper()}",
        patient_id=appt.patient_id,
        patient_name=appt.patient_name,
        appointment_id=appt.id,
        warehouse_id=appt.warehouse_id,
        charges=[{"description": f"رسوم كشف — {appt.doctor_name} ({appt.department})", "amount": appt.consultation_fee}],
        total=total,
        copay_percent=copay,
        insurance_amount=insurance_amount,
        patient_amount=patient_amount,
        paid_amount=0.0,
        status="pending",
        created_by=current_user.full_name,
    )
    db.add(inv)
    await db.flush()

    if patient and insurance_amount > 0:
        await _ensure_insurance_claim(db, tenant_id, patient, inv, current_user)

    await audit_log(
        db,
        "clinic_invoice",
        "bill_appointment",
        current_user.id,
        current_user.full_name,
        None,
        {"invoice_ref": inv.invoice_ref, "appt_ref": appt.appointment_ref},
        f"فوترة موعد طبي {appt.appointment_ref} — فاتورة: {inv.invoice_ref}",
        branch_id=inv.warehouse_id,
    )
    await db.commit()
    await db.refresh(inv)
    return inv


@router.post("/invoices/{inv_id}/pay")
async def pay_invoice(
    inv_id: str,
    payload: InvoicePayRequest,
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
    _: User = Depends(require_clinic_billing),
):
    q = await db.execute(
        select(ClinicInvoice).where(ClinicInvoice.id == inv_id, ClinicInvoice.tenant_id == tenant_id)
    )
    inv = q.scalar_one_or_none()
    if not inv:
        raise HTTPException(status_code=404, detail="الفاتورة غير موجودة")
    await branches.must_change_in(db, current_user, inv.warehouse_id, missing="الفاتورة غير موجودة", what="الفاتورة دي")
    await branches.of(db, current_user, inv, payload.warehouse_id)

    remaining = round(inv.patient_amount - inv.paid_amount, 2)
    if payload.amount <= 0:
        raise HTTPException(status_code=400, detail="المبلغ المدفوع يجب أن يكون أكبر من صفر")
    if payload.amount > remaining + 0.001:
        raise HTTPException(status_code=400, detail=f"المبلغ أكبر من المتبقي على الفاتورة ({remaining})")

    inv.paid_amount = round(inv.paid_amount + payload.amount, 2)
    inv.payment_method = payload.payment_method
    inv.paid_by = current_user.full_name

    if inv.paid_amount >= inv.patient_amount - 0.001:
        inv.status = "paid"
        inv.paid_at = datetime.now(UTC)
    elif inv.paid_amount > 0:
        inv.status = "partial"

    await _record_invoice_payment(db, tenant_id, inv, Decimal(str(round(payload.amount, 2))),
                                  payload.payment_method or "cash", current_user)

    await audit_log(
        db,
        "clinic_invoice",
        "pay_invoice",
        current_user.id,
        current_user.full_name,
        None,
        {"invoice_ref": inv.invoice_ref, "amount": payload.amount, "status": inv.status},
        f"تحصيل وسداد مبلغ {payload.amount} لفاتورة {inv.invoice_ref} ({inv.status})",
        branch_id=inv.warehouse_id,
    )
    await db.commit()
    await db.refresh(inv)
    return inv


# ─── Insurance Claims ────────────────────────────────────────────────────────
@router.get("/claims")
async def list_claims(
    status_filter: str | None = Query(None, alias="status"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
    _: User = Depends(require_clinic_billing),
):
    query = select(ClinicInsuranceClaim).where(ClinicInsuranceClaim.tenant_id == tenant_id)
    if status_filter:
        query = query.where(ClinicInsuranceClaim.status == status_filter)
    query = query.order_by(ClinicInsuranceClaim.submitted_at.desc()).offset(offset).limit(limit)
    q = await db.execute(query)
    return q.scalars().all()


@router.post("/claims")
async def create_claim(
    payload: ClaimCreate,
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
    _: User = Depends(require_clinic_billing),
):
    await _get_patient_or_404(db, tenant_id, payload.patient_id)  # this workspace's patient and invoice (was a 500)
    if payload.invoice_id:
        bill = await db.scalar(select(ClinicInvoice).where(ClinicInvoice.id == payload.invoice_id, ClinicInvoice.tenant_id == tenant_id))
        if bill is None:
            raise HTTPException(404, "الفاتورة غير موجودة")
        await branches.must_change_in(db, current_user, bill.warehouse_id, missing="الفاتورة غير موجودة", what="الفاتورة دي")
    ref = f"CLM-{uuid.uuid4().hex[:6].upper()}"
    claim = ClinicInsuranceClaim(
        tenant_id=tenant_id,
        claim_ref=ref,
        patient_id=payload.patient_id,
        patient_name=payload.patient_name,
        invoice_id=payload.invoice_id,
        insurance_provider=payload.insurance_provider,
        policy_no=payload.policy_no,
        copay_percent=payload.copay_percent,
        claimed_amount=payload.claimed_amount,
        approved_amount=0.0,
        status="submitted",
        created_by=current_user.full_name,
        notes=payload.notes,
    )
    db.add(claim)
    await audit_log(
        db,
        "clinic_insurance_claim",
        "create_claim",
        current_user.id,
        current_user.full_name,
        None,
        {"claim_ref": ref, "claimed_amount": payload.claimed_amount, "provider": payload.insurance_provider},
        f"تقديم مطالبة تأمينية رقم {ref} لشركة {payload.insurance_provider} بقيمة {payload.claimed_amount}",
    )
    await db.commit()
    await db.refresh(claim)
    return claim


@router.post("/claims/{claim_id}/status")
async def update_claim_status(
    claim_id: str,
    payload: ClaimStatusUpdate,
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
    _: User = Depends(require_clinic_billing),
):
    q = await db.execute(
        select(ClinicInsuranceClaim).where(ClinicInsuranceClaim.id == claim_id, ClinicInsuranceClaim.tenant_id == tenant_id)
    )
    claim = q.scalar_one_or_none()
    if not claim:
        raise HTTPException(status_code=404, detail="المطالبة غير موجودة")

    old_status = claim.status
    claim.status = payload.status
    if payload.approved_amount is not None:
        claim.approved_amount = payload.approved_amount
    if payload.notes:
        claim.notes = payload.notes
    if payload.status in ("approved", "rejected", "paid"):
        claim.resolved_at = datetime.now(UTC)

    await audit_log(
        db,
        "clinic_insurance_claim",
        "update_claim_status",
        current_user.id,
        current_user.full_name,
        None,
        {"claim_ref": claim.claim_ref, "from": old_status, "to": payload.status, "approved": claim.approved_amount},
        f"تحديث حالة المطالبة التأمينية {claim.claim_ref} من {old_status} إلى {payload.status}",
    )
    await db.commit()
    await db.refresh(claim)
    return claim


@router.post("/seed")
async def seed_clinic_data(
    db: AsyncSession = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant_id),
    current_user: User = Depends(get_current_user),
    _: User = Depends(require_clinic_manage),
):
    """Seed initial sample clinical, appointment, EMR, and inpatient bed data."""
    from app.activities.healthcare.modules.clinic.seed import seed_clinic_records

    seeded = await seed_clinic_records(db, tenant_id)
    await db.commit()
    if not seeded:
        return {"message": "بيانات المركز الطبي والعناية السريرية مسجلة مسبقاً"}
    return {"message": "تم تهيئة وتوليد بيانات العيادات والملفات الطبية والأسرة بنجاح"}


# ─── Route areas in routes/ (under /clinic, behind the same guards) ─────────
router.include_router(scheduling_routes.router)
router.include_router(referral_routes.router)
router.include_router(chart_routes.router)
router.include_router(consent_routes.router)
router.include_router(imaging_routes.router)

# The module's router: the guarded /clinic routes, plus the signed-link file route, which can't sit
# behind the session guards (an <img> sends no Authorization header; routes/media.py checks instead).
clinic_router = router
router = APIRouter()
router.include_router(clinic_router)
router.include_router(media_routes.router)
