"""A visit's bill and its payments. Step 7 of `mizan-redesign/clinic/DESIGN.md` replaces all of it with the shared sale and the shared
payment; until then this is the only place that makes a clinic bill for a visit or takes money for one."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.finance.services import payments
from app.activities.general.modules.inventory.models.product import Category, Product
from app.activities.general.modules.pos.models import DrawerTransaction, DrawerTxType, Shift
from app.activities.general.modules.pos.service import own_drawer
from app.activities.general.modules.sales.models.sale import Sale, SaleItem, SaleMode, SaleStatus
from app.activities.general.modules.sales.services.sales import _add_payment as add_sale_payment
from app.activities.healthcare.modules.clinic import branches
from app.activities.healthcare.modules.clinic.models import ClinicAppointment, ClinicInsuranceClaim, ClinicInvoice, ClinicPatient
from app.framework.events import notify
from app.platform.audit.service import log as audit_log
from app.platform.auth.models.user import User
from app.platform.tenancy.context import bound_tenant_id


def split(total: float, percent: float) -> tuple[float, float]:
    """What the insurer pays and what the patient pays. A half piaster goes up, as reception's screen counts it."""
    whole = Decimal(str(total))
    insurer = (whole * Decimal(str(percent)) / 100).quantize(Decimal("0.01"), ROUND_HALF_UP)
    return float(insurer), round(float(whole - insurer), 2)


async def existing(db: AsyncSession, appt: ClinicAppointment) -> ClinicInvoice | None:
    return (await db.execute(select(ClinicInvoice).where(
        ClinicInvoice.appointment_id == appt.id, ClinicInvoice.tenant_id == appt.tenant_id))).scalars().first()


async def of_visit(db: AsyncSession, user: User, appt: ClinicAppointment) -> ClinicInvoice:
    """The visit's bill, made now if it has none: its agreed fee, less the insurer's share."""
    if found := await existing(db, appt):
        return found
    if appt.consultation_fee is None:
        raise HTTPException(status_code=400, detail="اكتب سعر الكشف الأول.")
    patient = (await db.execute(select(ClinicPatient).where(
        ClinicPatient.id == appt.patient_id, ClinicPatient.tenant_id == appt.tenant_id))).scalar_one_or_none()
    percent, total = patient.copay_percent if patient else 0.0, round(appt.consultation_fee, 2)
    insurer, own = split(total, percent)
    inv = ClinicInvoice(
        tenant_id=appt.tenant_id, invoice_ref=f"INV-{uuid.uuid4().hex[:6].upper()}", patient_id=appt.patient_id, patient_name=appt.patient_name,
        appointment_id=appt.id, warehouse_id=appt.warehouse_id,
        charges=[{"description": f"رسوم كشف — {appt.doctor_name}" + (f" ({appt.department})" if appt.department else ""), "amount": total}],
        total=total, copay_percent=percent, insurance_amount=insurer, patient_amount=own, paid_amount=0.0, status="pending", created_by=user.full_name)
    db.add(inv)
    await db.flush()
    if patient and insurer > 0:
        await claim(db, appt.tenant_id, patient, inv, user)
    return inv


async def drawer(db: AsyncSession, user: User, record=None, named: uuid.UUID | None = None, *, needed: bool = True) -> Shift | None:
    """The user's own open drawer in the branch of a visit or a bill, else in the one named, held until the money is written. With none open
    there it is refused, or None when it isn't `needed`. Asked before anything is locked: closing a shift locks the shift first, and two orders
    would wait for each other."""
    branch = (record and record.warehouse_id) or await branches.said(db, user, named)
    try:
        return await own_drawer(db, user.id, branch)
    except HTTPException:
        if needed:
            raise
        return None


async def _way(db: AsyncSession, safe_id: uuid.UUID | None, wallet_id: uuid.UUID | None) -> str:
    """How money that went into a safe, a bank account or a wallet was paid: a card or a transfer into a bank account isn't cash."""
    bank = safe_id and await db.scalar(text("SELECT 1 FROM safes WHERE tenant_id = :t AND id = :i AND safe_type = 'bank'"), {"t": bound_tenant_id(), "i": safe_id})
    return "bank" if bank else payments.method_of(safe_id, wallet_id)


async def pay(db: AsyncSession, user: User, inv: ClinicInvoice, amount: float, method: str, branch: uuid.UUID | None = None, *,
              safe_id: uuid.UUID | None = None, wallet_id: uuid.UUID | None = None) -> None:
    """Money for a bill, up to what is left on it. The bill is locked, so two presses can't both take the same rest.
    Into the safe or the wallet named, else cash into the user's own open drawer in the bill's branch: with none open there it is refused.
    `branch`: the one named, for a bill from before branches were kept."""
    if safe_id or wallet_id:
        method = await _way(db, safe_id, wallet_id)
    # Cash goes into the drawer; what went into a bank account or a wallet is only on the shift's report, if one is open.
    in_drawer = method == "cash" and not safe_id
    shift = None if method == "cash" and safe_id else await drawer(db, user, inv, branch, needed=in_drawer)
    await db.refresh(inv, with_for_update=True)
    await branches.of(db, user, inv, branch)
    remaining = round(inv.patient_amount - inv.paid_amount, 2)
    if amount <= 0:
        raise HTTPException(status_code=400, detail="المبلغ المدفوع يجب أن يكون أكبر من صفر")
    if amount > remaining + 0.001:
        raise HTTPException(status_code=400, detail=f"المبلغ أكبر من المتبقي على الفاتورة ({remaining})")
    inv.paid_amount = round(inv.paid_amount + amount, 2)
    inv.payment_method = method
    inv.paid_by = user.full_name
    if inv.paid_amount >= inv.patient_amount - 0.001:
        inv.status = "paid"
        inv.paid_at = datetime.now(UTC)
    else:
        inv.status = "partial"
    await _record(db, str(inv.tenant_id), inv, Decimal(str(round(amount, 2))), method, user, shift, safe_id, wallet_id)
    await audit_log(db, "clinic_invoice", "pay_invoice", user.id, user.full_name, None,
                    {"invoice_ref": inv.invoice_ref, "amount": amount, "status": inv.status,
                     "safe_id": str(safe_id) if safe_id else None, "wallet_id": str(wallet_id) if wallet_id else None},
                    f"تحصيل وسداد مبلغ {amount} لفاتورة {inv.invoice_ref} ({inv.status})",
                    branch_id=inv.warehouse_id)


async def claim(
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


async def _record(
    db: AsyncSession,
    tenant_id: str,
    inv: ClinicInvoice,
    amount: Decimal,
    method: str,
    current_user: User,
    shift: Shift | None = None,
    safe_id: uuid.UUID | None = None,
    wallet_id: uuid.UUID | None = None,
) -> Sale | None:
    """A clinic invoice is one sale (the patient's share), made at its first payment; every payment
    is a payment line on it, and the money goes where the payment says (ADR-014 D4)."""
    try:
        t_uuid = uuid.UUID(str(tenant_id))
    except Exception:
        return None

    sale = await db.get(Sale, inv.sale_id) if inv.sale_id else None
    if sale is None:
        sale = await _sale(db, t_uuid, inv, current_user)
        inv.sale_id = sale.id
    sale.paid_amount = (sale.paid_amount or Decimal("0")) + amount
    sale.last_paid_at = datetime.now(UTC)
    payment_id = await add_sale_payment(db, sale.id, method, amount, wallet_id=wallet_id, safe_id=safe_id)
    note = f"سداد فاتورة {inv.invoice_ref}"
    if safe_id or wallet_id:
        await payments.money_in(db, amount, safe_id=safe_id, wallet_id=wallet_id, ref_type="sale", ref_id=sale.id, note=note, user_id=current_user.id)
    elif shift and method == "cash":
        db.add(DrawerTransaction(shift_id=shift.id, type=DrawerTxType.sale, amount=amount, ref_id=sale.id, created_by=current_user.id, note=note))
    if shift and not sale.shift_id:
        sale.shift_id = shift.id
    # The ledger posts the invoice (once) and this payment, in this transaction (ADR-014 D3).
    await db.flush()
    await notify("clinic.invoice_paid", db, user_id=current_user.id, invoice={
        "id": uuid.UUID(str(inv.id)), "tenant_id": t_uuid, "invoice_ref": inv.invoice_ref, "patient_name": inv.patient_name,
        "patient_amount": Decimal(str(inv.patient_amount or 0)), "insurance_amount": Decimal(str(inv.insurance_amount or 0)),
        "paid_before": Decimal(str(inv.paid_amount or 0)) - amount, "warehouse_id": sale.warehouse_id,
    }, payment={"id": payment_id, "amount": amount, "method": method, "shift_id": shift.id if shift else None,
                "safe_id": safe_id, "wallet_id": wallet_id})
    return sale


async def _sale(db: AsyncSession, t_uuid: uuid.UUID, inv: ClinicInvoice, current_user: User) -> Sale:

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
