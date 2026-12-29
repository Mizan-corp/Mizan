"""Tenant Plan Gating, Quota Enforcement & Trial Lifecycle Service."""
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any, Dict

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.plans import UNLIMITED_FROM
from app.core.exceptions import Refusal
from app.framework.settings import counted
from app.platform.billing.plans import get_plan, get_plan_limits
from app.platform.tenancy import clock
from app.activities.general.modules.inventory.models.product import Product
from app.activities.general.modules.sales.models.sale import Sale, SaleStatus
from app.platform.tenancy.models import Tenant
from app.platform.auth.models.user import User
from app.activities.general.modules.inventory.models.warehouse import Warehouse


async def get_tenant_by_id(db: AsyncSession, tenant_id: uuid.UUID) -> Tenant:
    """Fetch tenant or raise 404."""
    stmt = select(Tenant).where(Tenant.id == tenant_id)
    tenant = (await db.execute(stmt)).scalar_one_or_none()
    if not tenant:
        raise HTTPException(status_code=404, detail="مساحة العمل غير موجودة")
    return tenant


def _aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=UTC) if dt is not None and dt.tzinfo is None else dt


def ends_at(tenant: Tenant) -> datetime | None:
    """When the trial or the paid period ends; None for a plan without an end."""
    return _aware(tenant.trial_ends_at if tenant.plan == "trial" else getattr(tenant, "paid_until", None))


def lapse(tenant: Tenant, now: datetime | None = None) -> str | None:
    """Why the workspace is read-only: "trial" (the trial ended) or "paid" (the paid period
    ended, no grace, #66); None while it is writable."""
    end = ends_at(tenant)
    if end is None or (now or datetime.now(UTC)) <= end:
        return None
    return "trial" if tenant.plan == "trial" else "paid"


# A change proven to be made before the end, and sent after it, is taken for this long.
LATE_DAYS = 7


READ_ONLY_DETAIL = {
    "trial": "انتهت الفترة التجريبية لمساحة العمل — مساحة العمل في وضع القراءة فقط. اشترك من لوحة المالك لتفعيل الإضافة والتعديل.",
    "paid": "انتهت فترة الاشتراك المدفوعة — مساحة العمل في وضع القراءة فقط وبياناتك محفوظة. جدّد الاشتراك من لوحة المالك.",
}


async def check_tenant_active_and_writable(db: AsyncSession, tenant_id: uuid.UUID, *, made_at: datetime | None = None) -> Tenant:
    """Verify the workspace is not suspended and its trial or paid period has not ended. A change made before the
    end (`made_at`, which the caller has to prove) is still taken for LATE_DAYS after it."""
    tenant = await get_tenant_by_id(db, tenant_id)

    if tenant.status == "suspended":
        raise HTTPException(
            status_code=403,
            detail="تم تعليق مساحة العمل من قبل إدارة المنصة. يرجى مراجعة الدعم الفني.",
        )
    reason = lapse(tenant)
    end = ends_at(tenant)
    late = made_at is not None and end is not None and made_at <= end and datetime.now(UTC) <= end + timedelta(days=LATE_DAYS)
    if reason and not late:
        raise HTTPException(status_code=403, detail=READ_ONLY_DETAIL[reason], headers={"X-Mizan-Read-Only": reason})
    return tenant


async def check_user_creation_limit(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    """Check if tenant has reached the user limit for their plan."""
    tenant = await check_tenant_active_and_writable(db, tenant_id)
    limits = get_plan_limits(tenant.plan)
    max_users = limits["max_users"]

    stmt = select(func.count(User.id)).where(User.tenant_id == tenant_id, User.is_active == True)
    active_users = (await db.execute(stmt)).scalar() or 0

    if active_users >= max_users:
        raise Refusal(403, f"باقتك فيها {counted(max_users, 'موظف واحد', 'موظفين', 'موظفين', 'موظف')}، وكلهم مستخدمين. عشان تضيف حد، كبّر الباقة أو وقّف دخول حد.",
                      f"Your plan holds {max_users} {'person' if max_users == 1 else 'people'}, and all are used. To add someone, get a bigger plan or stop someone's access.")


def counted_branch():
    """The branches a plan's limit counts: active, and the shop's own. A sample branch (is_demo) isn't,
    until the shop works in it: then it stays when the samples go (framework/samples.py)."""
    worked_in = [text(f"EXISTS (SELECT 1 FROM {t} x WHERE x.warehouse_id = warehouses.id{own})")
                 for t, own in (("sales", " AND NOT x.is_demo"), ("stock_movements", ""), ("shifts", ""))]
    return and_(Warehouse.is_active.is_(True), or_(Warehouse.is_demo.is_(False), *worked_in))


async def check_branch_creation_limit(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    """Check if tenant has reached the warehouse/branch limit for their plan."""
    tenant = await check_tenant_active_and_writable(db, tenant_id)
    limits = get_plan_limits(tenant.plan)
    max_branches = limits["max_branches"]

    stmt = select(func.count(Warehouse.id)).where(Warehouse.tenant_id == tenant_id, counted_branch())
    branches_count = (await db.execute(stmt)).scalar() or 0

    if branches_count >= max_branches:
        raise HTTPException(
            status_code=403,
            detail=f"وصلت إلى الحد الأقصى لعدد الفروع المسموح به في باقتك ({branches_count}/{max_branches}). يرجى ترقية باقتك لإضافة فرع جديد.",
        )


def counted_invoice():
    """The sales rows the monthly invoice limit counts (plans.json "invoice_limit"): confirmed
    sales invoices. A return is its own row (status 'returned', return_of set) and never counts;
    quotations, drafts and cancelled invoices don't either, nor the sample data (is_demo), nor work done
    for nothing (Sale.nothing_paid). A sale partly returned stays confirmed and counts."""
    return and_(Sale.status == SaleStatus.confirmed, Sale.return_of.is_(None), Sale.is_demo.is_(False), ~Sale.nothing_paid)


def month_start() -> datetime:
    """The first moment of the workspace's current month (Africa/Cairo, PLAT-8)."""
    return clock.day_start(clock.today().replace(day=1))


async def monthly_invoice_count(db: AsyncSession, tenant_id: uuid.UUID, day: date | None = None) -> int:
    """Confirmed sales invoices dated this month, or the month of `day` (the sale's date: a draft's
    or a quotation's is the day it was confirmed)."""
    stmt = select(func.count(Sale.id)).where(Sale.tenant_id == tenant_id, counted_invoice())
    if day is None:
        stmt = stmt.where(Sale.created_at >= month_start())
    else:
        first = day.replace(day=1)
        stmt = stmt.where(Sale.created_at >= clock.day_start(first),
                          Sale.created_at < clock.day_start((first + timedelta(days=32)).replace(day=1)))
    return (await db.execute(stmt)).scalar() or 0


INVOICE_NOTICE_FROM = 80  # percent of the month's invoices


def invoice_limit_level(used: int, limit: int) -> str | None:
    """"near" from 80% of the plan's monthly invoices, "reached" at the limit; None below that, and on a
    plan whose invoices are unlimited. It never stops a sale: it is what those who run the workspace
    are told (invoice_notice.py)."""
    if not limit or limit >= UNLIMITED_FROM["max_monthly_sales"] or used * 100 < limit * INVOICE_NOTICE_FROM:
        return None
    return "reached" if used >= limit else "near"


async def get_tenant_limits_and_usage(db: AsyncSession, tenant_id: uuid.UUID) -> Dict[str, Any]:
    """Calculate and return live tenant usage against plan quotas."""
    tenant = await get_tenant_by_id(db, tenant_id)
    plan_info = get_plan(tenant.plan)
    limits = get_plan_limits(tenant.plan)

    now = datetime.now(UTC)
    is_read_only = False
    days_left_in_trial = 0

    if tenant.plan == "trial" and tenant.trial_ends_at:
        days_left_in_trial = max(0, clock.days_left(tenant.trial_ends_at))
    read_only_reason = lapse(tenant, now)
    is_read_only = read_only_reason is not None
    paid_until = _aware(tenant.paid_until)

    # 1. Users
    users_count = (
        await db.execute(
            select(func.count(User.id)).where(User.tenant_id == tenant_id, User.is_active == True)
        )
    ).scalar() or 0

    # 2. Branches / Warehouses
    branches_count = (
        await db.execute(
            select(func.count(Warehouse.id)).where(Warehouse.tenant_id == tenant_id, counted_branch())
        )
    ).scalar() or 0

    # 3. Confirmed sales invoices this month (what the limit counts)
    monthly_sales_count = await monthly_invoice_count(db, tenant_id)

    # 4. Products Count (indicative of storage)
    products_count = (
        await db.execute(
            select(func.count(Product.id)).where(Product.tenant_id == tenant_id, Product.is_demo.is_(False))
        )
    ).scalar() or 0

    return {
        "tenant_id": str(tenant.id),
        "tenant_name": tenant.name,
        "plan": tenant.plan,
        "plan_id": tenant.plan,
        "plan_name": plan_info["name"],
        "plan_price_monthly_egp": plan_info["price_monthly_egp"],
        "status": tenant.status,
        "is_read_only": is_read_only,
        "is_writable": not is_read_only,
        "read_only_reason": read_only_reason,
        "paid_until": paid_until.isoformat() if paid_until else None,
        "days_left_paid": max(0, clock.days_left(paid_until)) if paid_until else None,
        "is_trial": tenant.plan == "trial",
        "trial_ends_at": tenant.trial_ends_at.isoformat() if tenant.trial_ends_at else None,
        "days_left_in_trial": days_left_in_trial,
        "trial_remaining_days": days_left_in_trial,
        "limits": {
            "max_users": limits["max_users"],
            "max_branches": limits["max_branches"],
            "max_monthly_sales": limits["max_monthly_sales"],
            "max_storage_mb": limits["max_storage_mb"],
        },
        "usage": {
            "current_users": users_count,
            "current_branches": branches_count,
            "current_monthly_sales": monthly_sales_count,
            "storage_mb": round(products_count * 0.5 + 50.0, 1),
        },
        "quotas": {
            "users": {
                "used": users_count,
                "max": limits["max_users"],
                "percentage": round(min(100.0, (users_count / limits["max_users"]) * 100), 1) if limits["max_users"] else 0,
            },
            "branches": {
                "used": branches_count,
                "max": limits["max_branches"],
                "percentage": round(min(100.0, (branches_count / limits["max_branches"]) * 100), 1) if limits["max_branches"] else 0,
            },
            "monthly_sales": {
                "used": monthly_sales_count,
                "max": limits["max_monthly_sales"],
                "percentage": round(min(100.0, (monthly_sales_count / limits["max_monthly_sales"]) * 100), 1) if limits["max_monthly_sales"] else 0,
                "notice": invoice_limit_level(monthly_sales_count, limits["max_monthly_sales"]),
            },
            "storage_mb": {
                "used": round(products_count * 0.5 + 50.0, 1),
                "max": limits["max_storage_mb"],
                "percentage": round(min(100.0, ((products_count * 0.5 + 50.0) / limits["max_storage_mb"]) * 100), 1),
            },
        },
    }
