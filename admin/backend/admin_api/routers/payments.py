"""Recording a payment a shop made by agreement (InstaPay, a wallet, a bank transfer, cash), and undoing one.

It makes the invoice an online payment would make (app/platform/billing/services/payments.py): the owner sees it in
his panel and gets the receipt by email. Recording and voiding take the acting admin's own proof
(confirm_acting_admin), like changing who can sign in here."""
import uuid
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from admin_api.common import get_tenant, iso, record
from admin_api.routers.session import Confirmation, confirm_acting_admin
from app.db.base import get_db
from app.platform.auth.admin_session import require_admin
from app.platform.auth.models.staff import PlatformStaff
from app.platform.billing.models import BillingInvoice
from app.platform.billing.services import payments
from app.platform.billing.services.subscriptions import PAID_PLANS
from app.platform.tenancy import clock

router = APIRouter(prefix="/admoon", tags=["admin: payments"])
MAX_EGP = 1_000_000
RECORD_WITHIN_DAYS = 90


def _paid_plan(plan: str) -> str:
    if plan not in PAID_PLANS:
        raise HTTPException(status_code=422, detail="Choose a paid plan")
    return plan


@router.get("/tenants/{tenant_id}/payment-quote")
async def payment_quote(tenant_id: uuid.UUID, plan: str | None = None, months: int = Query(1, ge=1, le=payments.MAX_MONTHS),
                        amount: float | None = Query(None, gt=0, le=MAX_EGP), db: AsyncSession = Depends(get_db),
                        _: PlatformStaff = Depends(require_admin)):
    """What it costs by the plans file, the days it would run if recorded now, and the setup fee's state (all there
    is without a plan)."""
    tenant = await get_tenant(db, tenant_id)
    if plan is None:
        return {"setup": await payments.setup_state(db, tenant.id)}
    q = await payments.quote(db, tenant, plan=_paid_plan(plan), months=months, amount=amount)
    return {**q, "period_start": iso(q["period_start"]), "period_end": iso(q["period_end"]),
            "current_paid_until": iso(q["current_paid_until"]), "setup": await payments.setup_state(db, tenant.id)}


class Setup(BaseModel):
    amount_egp: float = Field(ge=0, le=MAX_EGP)
    reason: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def free_needs_a_reason(self):
        self.reason = (self.reason or "").strip() or None
        if not self.amount_egp and not self.reason:
            raise ValueError("Say why setup is free")
        return self


class Payment(Confirmation):
    """`key`: made once when the form opens, so pressing twice records once."""
    key: uuid.UUID
    plan: str | None = None
    months: int = Field(default=0, ge=0, le=payments.MAX_MONTHS)
    amount_egp: float = Field(default=0, ge=0, le=MAX_EGP)
    setup: Setup | None = None
    method: Literal["instapay", "wallet", "bank_transfer", "cash"]
    reference: str | None = Field(default=None, max_length=128)
    received_on: date
    note: str | None = Field(default=None, max_length=500)

    @field_validator("reference", "note")
    @classmethod
    def blank_is_none(cls, v: str | None) -> str | None:
        return (v or "").strip() or None

    @model_validator(mode="after")
    def adds_up(self):
        if bool(self.plan) != bool(self.months):
            raise ValueError("A plan needs its months")
        if self.plan and self.amount_egp <= 0:
            raise ValueError("Enter what they paid. For a free period, change the plan and choose its end date")
        if not self.plan and (self.setup is None or not self.setup.amount_egp):
            raise ValueError("Nothing was paid")
        if self.method != "cash" and not self.reference:
            raise ValueError("Enter the transfer's reference")
        today = clock.today()
        if not today - timedelta(days=RECORD_WITHIN_DAYS) <= self.received_on <= today:
            raise ValueError(f"The date received is in the last {RECORD_WITHIN_DAYS} days")
        return self


def _out(i: BillingInvoice) -> dict:
    return {"ref": i.invoice_ref, "plan": i.plan, "months": i.months, "amount_egp": i.amount_egp, "items": i.items,
            "period_start": iso(i.period_start), "period_end": iso(i.period_end), "status": i.status}


@router.post("/tenants/{tenant_id}/payments", status_code=201)
async def record_payment(tenant_id: uuid.UUID, body: Payment, request: Request, db: AsyncSession = Depends(get_db),
                         admin: PlatformStaff = Depends(require_admin)):
    tenant = await get_tenant(db, tenant_id)
    if body.plan:
        _paid_plan(body.plan)
    confirmed = await confirm_acting_admin(db, admin, body)
    invoice, new = await payments.record_payment(
        db, tenant.id, key=body.key, plan=body.plan, months=body.months, amount=body.amount_egp,
        setup=body.setup.model_dump() if body.setup else None, method=body.method, reference=body.reference,
        received_on=body.received_on, note=body.note)
    await db.commit()
    if not new:
        return {**_out(invoice), "receipt_emailed": None}
    await record(db, admin, "payment_recorded", tenant_id=tenant.id, request=request, invoice=invoice.invoice_ref,
                 plan=body.plan, months=body.months or None, amount_egp=invoice.amount_egp,
                 setup_egp=body.setup.amount_egp if body.setup else None, setup_reason=body.setup.reason if body.setup else None,
                 method=body.method, reference=body.reference, received_on=body.received_on.isoformat(),
                 until=iso(invoice.period_end), confirmed_with=confirmed)
    from app.platform.billing.owner_emails import email_receipt

    return {**_out(invoice), "receipt_emailed": await email_receipt(db, invoice)}


class Void(Confirmation):
    reason: str = Field(max_length=500)

    @field_validator("reason")
    @classmethod
    def says_why(cls, v: str) -> str:
        if len(v.strip()) < 3:
            raise ValueError("Say why: the activity log keeps it")
        return v.strip()


@router.post("/billing/invoices/{ref}/void")
async def void_payment(ref: str, body: Void, request: Request, db: AsyncSession = Depends(get_db),
                       admin: PlatformStaff = Depends(require_admin)):
    """Undo a payment recorded by mistake: the workspace goes back to the plan and the dates it had before."""
    invoice = await db.scalar(select(BillingInvoice).where(BillingInvoice.invoice_ref == ref))
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found")
    if refusal := await payments.refuse_void(db, invoice):
        raise HTTPException(status_code=409, detail=refusal)
    confirmed = await confirm_acting_admin(db, admin, body)
    tenant = await payments.void(db, invoice, body.reason)
    await db.commit()
    await record(db, admin, "payment_voided", tenant_id=invoice.tenant_id, request=request, invoice=ref,
                 amount_egp=invoice.amount_egp, reason=body.reason, plan=tenant.plan if tenant else None,
                 until=iso(tenant.paid_until) if tenant else None, confirmed_with=confirmed)
    return {"ok": True, "plan": tenant.plan if tenant else None, "paid_until": iso(tenant.paid_until) if tenant else None}
