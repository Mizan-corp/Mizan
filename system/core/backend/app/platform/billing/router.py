"""Billing in the ERP: read-only plan, usage and invoices.

Subscribing and paying happen in the owner panel (owner/), through Paymob, so
nobody inside a workspace can change its plan. The old checkout,
simulate-payment and unsigned webhook endpoints were removed: the simulator
let any signed-in user activate a paid plan for free.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.billing.plans import PLANS_CONFIG
from app.platform.tenancy import clock
from app.platform.tenancy.context import current_tenant_id
from app.db.base import get_db
from app.core.config import settings
from app.dependencies import get_current_user, require_perm
from app.platform.billing.models import BillingInvoice
from app.platform.auth.models.user import User
from app.platform.billing.services.end_notice import who_pays
from app.platform.billing.services.plan_gating import ends_at, get_tenant_by_id, get_tenant_limits_and_usage, lapse
from app.platform.billing.services.subscriptions import plan_months

router = APIRouter(prefix="/billing", tags=["billing"])


# Pydantic Schemas
@router.get("/plans")
async def list_available_plans() -> dict[str, Any]:
    """Return all public SaaS subscription plans and tiers."""
    return {"plans": list(PLANS_CONFIG.values())}


class WorkspaceAccess(BaseModel):
    trial: bool
    ends_at: datetime | None
    days_left: int | None  # clock.days_left: 1 is the last day
    ended: Literal["trial", "paid", "licence"] | None
    pays: bool


@router.get("/access", response_model=WorkspaceAccess)
async def workspace_access(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)) -> WorkspaceAccess:
    """When the workspace becomes read-only, or why it is: every screen and the till say it to whoever is signed in.
    `pays`: the next step is theirs; the others ask the owner. What the plan costs and was paid is /subscription.
    On-site installs follow their licence."""
    if settings.MIZAN_MODE != "cloud":
        from app.onprem import licence

        lic = licence.current()
        return WorkspaceAccess(trial=False, ends_at=lic.get("valid_until"), days_left=lic.get("days_left"),
                               ended=None if lic["status"] == "active" else "licence", pays=False)
    tenant = await get_tenant_by_id(db, current_user.tenant_id)
    end = ends_at(tenant)
    return WorkspaceAccess(trial=tenant.plan == "trial", ends_at=end, days_left=clock.days_left(end) if end else None, ended=lapse(tenant),
                           pays=current_user.id in await who_pays(db, tenant.id))


class Amounts(BaseModel):
    """What the plan limits, by the names of the plans file."""
    max_monthly_sales: float
    max_users: float
    max_branches: float
    max_storage_mb: float


class Paid(BaseModel):
    ref: str
    on: datetime | None
    plan: str
    months: int  # 0 for one-off items alone (setup)
    amount_egp: float


class PlanPage(BaseModel):
    plan: str
    ends_at: datetime | None
    days_left: int | None
    ended: Literal["trial", "paid"] | None
    used: Amounts
    limits: Amounts
    paid: list[Paid]


def _what_was_paid(tenant_id):
    """Money received, newest first: a free period has nothing to receipt, and one undone wasn't paid."""
    return (select(BillingInvoice).where(BillingInvoice.tenant_id == tenant_id, BillingInvoice.status == "paid", BillingInvoice.amount_egp > 0)
            .order_by(desc(BillingInvoice.paid_at), desc(BillingInvoice.created_at)))


@router.get("/plan", response_model=PlanPage)
async def plan_page(db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("settings"))) -> PlanPage:
    """The settings' page of the plan: until when it is paid, what is used of it, and every payment to Mizan."""
    from app.framework.storage import usage

    tenant = await get_tenant_by_id(db, user.tenant_id)
    plan, end = await get_tenant_limits_and_usage(db, tenant.id), ends_at(tenant)
    storage = await usage(db, tenant.id)
    paid = (await db.scalars(_what_was_paid(tenant.id))).all()
    out = PlanPage(
        plan=tenant.plan, ends_at=end, days_left=clock.days_left(end) if end else None, ended=lapse(tenant), limits=Amounts(**plan["limits"]),
        used=Amounts(max_monthly_sales=plan["usage"]["current_monthly_sales"], max_users=plan["usage"]["current_users"],
                     max_branches=plan["usage"]["current_branches"], max_storage_mb=round(storage["used_bytes"] / 1024 / 1024, 1)),
        paid=[Paid(ref=i.invoice_ref, on=i.paid_at, plan=i.plan, months=0 if i.months == 0 else plan_months(i), amount_egp=i.amount_egp) for i in paid])
    await db.commit()  # the storage may have been measured now
    return out


@router.get("/invoices/{ref}/receipt.pdf", response_class=Response)
async def receipt(ref: str, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("settings"))) -> Response:
    """The receipt of one payment, the same as the owner panel's."""
    from app.platform.auth.models.owner import OwnerAccount
    from app.platform.billing.receipt import receipt_file

    invoice = await db.scalar(_what_was_paid(user.tenant_id).where(BillingInvoice.invoice_ref == ref))
    if not invoice:
        raise HTTPException(status_code=404, detail="الإيصال غير موجود")
    tenant = await get_tenant_by_id(db, user.tenant_id)
    owner = await db.get(OwnerAccount, tenant.owner_account_id) if tenant.owner_account_id else None
    content, media, ext = await receipt_file(invoice, tenant.name, (owner.full_name or owner.login) if owner else None)
    return Response(content, media_type=media, headers={"Content-Disposition": f'attachment; filename="Mizan-receipt-{invoice.invoice_ref}.{ext}"'})


@router.get("/subscription")
async def get_my_subscription(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_perm("settings")),
) -> dict[str, Any]:
    """The workspace's subscription, quotas and Mizan's recent invoices to it (amounts, payment
    method): for who runs the workspace (`settings`), not every signed-in user."""
    tid = current_tenant_id.get() or current_user.tenant_id
    if not tid:
        raise HTTPException(status_code=400, detail="لا توجد مساحة عمل مرتبطة")

    usage = await get_tenant_limits_and_usage(db, tid)

    # Invoices
    q_invoices = await db.execute(
        select(BillingInvoice)
        .where(BillingInvoice.tenant_id == tid)
        .order_by(desc(BillingInvoice.created_at))
        .limit(10)
    )
    invoices = q_invoices.scalars().all()

    return {
        **usage,
        "invoices": [
            {
                "id": str(inv.id),
                "invoice_ref": inv.invoice_ref,
                "plan": inv.plan,
                "billing_cycle": inv.billing_cycle,
                "amount_egp": inv.amount_egp,
                "payment_method": inv.payment_method,
                "status": inv.status,
                "paid_at": inv.paid_at.isoformat() if inv.paid_at else None,
                "period_end": inv.period_end.isoformat() if inv.period_end else None,
                "created_at": inv.created_at.isoformat() if inv.created_at else None,
            }
            for inv in invoices
        ],
    }
