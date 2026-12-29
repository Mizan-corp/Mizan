"""Billing in the ERP: read-only plan, usage and invoices.

Subscribing and paying happen in the owner panel (owner/), through Paymob, so
nobody inside a workspace can change its plan. The old checkout,
simulate-payment and unsigned webhook endpoints were removed: the simulator
let any signed-in user activate a paid plan for free.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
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
