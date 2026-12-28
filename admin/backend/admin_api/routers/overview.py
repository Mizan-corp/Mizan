"""Overview: the state of the platform and what needs attention today."""
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from admin_api.common import iso, tenant_names
from admin_api.routers.activity import recent_activity
from app.db.base import get_db
from app.platform.auth.admin_session import require_admin
from app.platform.billing.models import BillingInvoice
from app.platform.tenancy import clock
from app.platform.tenancy.models import Tenant
from app.platform.auth.models.staff import PlatformStaff
from app.platform.auth.models.user import User
from app.platform.billing.services.subscriptions import PAID_PLANS, revenue_breakdown

router = APIRouter(prefix="/admoon/overview", tags=["admin: overview"])

WEEKS = 12


def _activity_name(activity_id: str) -> str | None:
    from app.framework.variants import activity

    return activity(activity_id).get("name_en") or activity(activity_id).get("name")


@router.get("")
async def overview(db: AsyncSession = Depends(get_db), _: PlatformStaff = Depends(require_admin)):
    now = datetime.now(UTC)
    on_trial = (Tenant.plan == "trial") & (Tenant.status != "suspended")
    total, active, trial, paying, suspended = (await db.execute(select(
        func.count(Tenant.id),
        func.count(case((Tenant.status == "active", 1))),
        func.count(case((on_trial, 1))),
        func.count(case(((Tenant.status == "active") & Tenant.plan.in_(PAID_PLANS), 1))),
        func.count(case((Tenant.status == "suspended", 1))),
    ))).one()

    # Signups per week for the last WEEKS weeks (oldest first, empty weeks included).
    week = func.date_trunc("week", Tenant.created_at)
    since = (now - timedelta(weeks=WEEKS - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    since -= timedelta(days=since.weekday())
    by_week = {w.date(): n for w, n in (await db.execute(
        select(week, func.count()).where(Tenant.created_at >= since).group_by(week)
    )).all()}
    signups = [{"week": (since + timedelta(weeks=i)).date().isoformat(),
                "count": by_week.get((since + timedelta(weeks=i)).date(), 0)} for i in range(WEEKS)]

    # Needs attention, most urgent first.
    attention: list[dict] = []
    expired = (await db.execute(select(Tenant).where(on_trial, Tenant.trial_ends_at < now)
                                .order_by(Tenant.trial_ends_at))).scalars().all()
    attention += [{"kind": "trial_expired", "tenant_id": str(t.id), "tenant_name": t.name,
                   "days": -clock.days_left(t.trial_ends_at), "at": iso(t.trial_ends_at)} for t in expired]

    # Open Paymob checkouts settle themselves; only manual invoices need a person.
    pending = (await db.execute(select(BillingInvoice).where(BillingInvoice.status == "pending", BillingInvoice.payment_method != "paymob")
                                .order_by(BillingInvoice.created_at))).scalars().all()
    names = await tenant_names(db, {i.tenant_id for i in pending})
    attention += [{"kind": "invoice_pending", "tenant_id": str(i.tenant_id), "tenant_name": names.get(i.tenant_id),
                   "ref": i.invoice_ref, "amount_egp": i.amount_egp, "plan": i.plan,
                   "at": iso(i.created_at)} for i in pending]

    # Owners asking to change a workspace's activity (#107).
    from app.platform.tenancy.activity_change import ActivityChange

    asks = (await db.execute(select(ActivityChange).where(ActivityChange.status == "requested")
                             .order_by(ActivityChange.created_at))).scalars().all()
    names = await tenant_names(db, {c.tenant_id for c in asks})
    attention += [{"kind": "activity_change", "tenant_id": str(c.tenant_id), "tenant_name": names.get(c.tenant_id),
                   "change_id": str(c.id), "from_activity": c.from_activity, "to_activity": c.to_activity,
                   "from_name": _activity_name(c.from_activity), "to_name": _activity_name(c.to_activity),
                   "at": iso(c.created_at)} for c in asks]

    # Developers' submissions waiting for review (#105).
    from app.platform.marketplace.listings import MarketplaceVersion

    reviews = (await db.execute(select(MarketplaceVersion).where(MarketplaceVersion.status == "in_review")
                                .order_by(MarketplaceVersion.submitted_at))).scalars().all()
    attention += [{"kind": "marketplace_review", "tenant_id": "", "tenant_name": None, "version_id": str(v.id),
                   "item_id": v.item_id, "version": v.version, "item_kind": v.kind, "name": v.manifest.get("name"),
                   "at": iso(v.submitted_at)} for v in reviews]

    ending = (await db.execute(select(Tenant).where(on_trial, Tenant.trial_ends_at >= now,
                                                    Tenant.trial_ends_at < now + timedelta(days=7))
                               .order_by(Tenant.trial_ends_at))).scalars().all()
    attention += [{"kind": "trial_ending", "tenant_id": str(t.id), "tenant_name": t.name,
                   "days": clock.days_left(t.trial_ends_at), "at": iso(t.trial_ends_at)} for t in ending]

    # Paid periods (#66): read-only since they ended, or ending within a week.
    paid = Tenant.plan.in_(PAID_PLANS) & (Tenant.status != "suspended") & Tenant.paid_until.is_not(None)
    lapsed = (await db.execute(select(Tenant).where(paid, Tenant.paid_until < now)
                               .order_by(Tenant.paid_until))).scalars().all()
    attention += [{"kind": "paid_ended", "tenant_id": str(t.id), "tenant_name": t.name,
                   "days": -clock.days_left(t.paid_until), "at": iso(t.paid_until)} for t in lapsed]
    renewing = (await db.execute(select(Tenant).where(paid, Tenant.paid_until >= now,
                                                      Tenant.paid_until < now + timedelta(days=7))
                                 .order_by(Tenant.paid_until))).scalars().all()
    attention += [{"kind": "paid_ending", "tenant_id": str(t.id), "tenant_name": t.name,
                   "days": clock.days_left(t.paid_until), "at": iso(t.paid_until)} for t in renewing]

    newest = (await db.execute(select(Tenant).order_by(Tenant.created_at.desc()).limit(5))).scalars().all()

    return {
        "counts": {"workspaces": total, "active": active, "on_trial": trial, "paying": paying, "suspended": suspended,
                   "users": await db.scalar(select(func.count(User.id))) or 0},
        "revenue": await revenue_breakdown(db),
        "signups": signups,
        "signups_last_30_days": await db.scalar(select(func.count(Tenant.id))
                                                .where(Tenant.created_at >= now - timedelta(days=30))) or 0,
        "attention": attention,
        "newest": [{"id": str(t.id), "name": t.name, "sector": t.sector, "plan": t.plan,
                    "created_at": iso(t.created_at)} for t in newest],
        "activity": await recent_activity(db, limit=8),
    }
