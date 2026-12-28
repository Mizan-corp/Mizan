"""The end of a workspace's trial or paid period, told in time: 7, 3 and 1 days before, to its owner by email
(owner_emails.py) and to those who run it in the ERP's bell (here), each step once for that end date. The others
aren't counted down to. Once it has ended every screen says so (GET /billing/access)."""
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.billing.services.plan_gating import ends_at
from app.platform.tenancy import clock
from app.platform.tenancy.models import Tenant

WARN_DAYS = (7, 3, 1)


def warn_step(end: datetime | None, now: datetime | None = None) -> int | None:
    """Which of WARN_DAYS is due; None while the end is further, or past. A missed day is caught by the next.
    Counted by the date, not by clock.days_left: the emails go out once a day, and the last one would come an hour
    before an end at 10:00."""
    now = now or datetime.now(UTC)
    if end is None or end <= now:
        return None
    left = (clock.local_date(end) - clock.local_date(now)).days
    return min((d for d in WARN_DAYS if left <= d), default=None)


def within_ar(days: int) -> str:
    return "خلال يومين" if days == 2 else f"خلال {days} {'أيام' if days <= 10 else 'يومًا'}"


async def who_pays(db: AsyncSession, tenant_id: uuid.UUID) -> list[uuid.UUID]:
    """Whose next step paying is: the owner's own users in the workspace; without one, those who run it."""
    from app.platform.billing.services.invoice_notice import RUNS
    from app.platform.notifications.write import people

    owners = (await db.execute(text("SELECT id FROM users WHERE tenant_id = :t AND is_active AND owner_account_id IS NOT NULL"),
                               {"t": tenant_id})).scalars().all()
    return list(owners) or await people(db, tenant_id, RUNS)


async def warn_before_the_end(db: AsyncSession, tenant: Tenant) -> list[uuid.UUID]:
    """The step due now, in the bell of those who run the workspace, once. Returns whom it told. The caller commits."""
    from app.platform.billing.services.invoice_notice import PLANS_PAGE, RUNS
    from app.platform.notifications.write import notify_people

    end = ends_at(tenant)
    step = warn_step(end)
    if step is None:
        return []
    day: date = clock.local_date(end)
    already = text("SELECT 1 FROM notifications WHERE tenant_id = :t AND type = 'billing_alert' "
                   "AND data_json->>'ends' = :day AND (data_json->>'step')::int <= :step LIMIT 1"
                   ).bindparams(t=tenant.id, day=day.isoformat(), step=step)
    if await db.scalar(already):
        return []
    # Several people opening the ERP together write one: the others wait, then see it.
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"plan-end:{tenant.id}"})
    if await db.scalar(already):
        return []
    left, trial = clock.days_left(end), tenant.plan == "trial"
    told = await notify_people(
        db, RUNS, tenant_id=tenant.id, type="billing_alert", severity="warning",
        title=((f"آخر يوم في {'التجربة' if trial else 'الاشتراك'}" if left <= 1 else
                f"{'تنتهي التجربة المجانية' if trial else 'ينتهي الاشتراك'} {within_ar(left)}"),
               (f"Last day of the {'trial' if trial else 'subscription'}" if left <= 1 else
                f"Your {'free trial' if trial else 'subscription'} ends within {left} days")),
        body=("بعدها يصبح النظام للعرض فقط: لا بيع ولا إضافة ولا تعديل، والبيانات محفوظة. الدفع قبلها من لوحة المالك يُبقي البيع مستمرًا.",
              "After that the system is view only: no sales, no additions and no changes, and the data is kept. "
              "Paying before then from the owner portal keeps sales going."),
        link=PLANS_PAGE, data={"ends": day.isoformat(), "step": step})
    await db.flush()
    return told
