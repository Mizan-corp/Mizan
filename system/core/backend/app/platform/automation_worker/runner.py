"""Automation Worker execution runner and task definitions."""
from __future__ import annotations

import datetime
import logging
import time
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import AsyncSessionLocal
from app.framework.settings import counted
from app.platform.permissions.branches import EVERY_BRANCH_SQL
from app.platform.notifications.write import add_notification, count, isolated, notify_people, people
from app.activities.general.modules.inventory.services.stock import short_of
from app.activities.general.modules.sales.models.sale import Sale
from app.activities.general.modules.pos.models import Shift, ShiftStatus
from app.platform.tenancy.context import current_tenant_id
from app.platform.tenancy.models import Tenant
from app.platform.automation_worker.models import AutomationJobLog, AutomationSchedule

logger = logging.getLogger("mizan.automation")


async def auto_close_stale_shifts(db: AsyncSession) -> dict[str, Any]:
    """Closes the shifts open for more than 24 hours. Nobody counted their drawers, so none gets a counted figure
    or a difference: a manager enters the count later (pos/uncounted.py)."""
    cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=24)
    stmt = select(Shift).where(Shift.status == ShiftStatus.open, Shift.started_at <= cutoff)
    res = await db.execute(stmt)
    stale_shifts = res.scalars().all()

    closed_count = 0
    closed_details = []

    for shift in stale_shifts:
        from app.activities.general.modules.pos.service import compute_summary

        # Confirmed sales of the shift (for the run's log), and the cash the drawer should hold, worked
        # out exactly as a cashier's close does (pos.service.compute_summary).
        sales_stmt = select(
            func.count(Sale.id),
            func.coalesce(func.sum(Sale.net_total), Decimal("0")),
        ).where(Sale.shift_id == shift.id, Sale.status == "confirmed")
        sales_res = await db.execute(sales_stmt)
        sales_cnt, sales_sum = sales_res.one()
        expected = (await compute_summary(db, shift.id))["expected_balance"]

        shift.status = ShiftStatus.closed
        shift.closed_at = datetime.datetime.now(datetime.timezone.utc)
        shift.expected_balance = expected

        closed_count += 1
        closed_details.append(
            {
                "shift_id": str(shift.id),
                "warehouse_id": str(shift.warehouse_id) if shift.warehouse_id else None,
                "sales_total": float(sales_sum),
                "sales_count": sales_cnt,
            }
        )

    await db.commit()
    return {
        "message": f"أُغلقت {closed_count} وردية مفتوحة منذ أكثر من 24 ساعة، من غير عدّ",
        "items_processed": closed_count,
        "details": closed_details,
    }


async def enforce_subscription_expiry(db: AsyncSession) -> dict[str, Any]:
    """Inspects tenant trials and active subscription expiry dates, alerts owners and updates status."""
    now = datetime.datetime.now(datetime.timezone.utc)
    stmt = select(Tenant).where(
        Tenant.status.in_(["active", "trial"]),
        Tenant.trial_ends_at.is_not(None),
        Tenant.trial_ends_at < now,
    )
    res = await db.execute(stmt)
    expired_tenants = res.scalars().all()

    processed_count = 0
    for tenant in expired_tenants:
        tenant.status = "expired"

        await notify_people(
            db, "settings",
            tenant_id=tenant.id,
            title=("انتهاء فترة الاشتراك التجريبي", "The free trial has ended"),
            body=(f"انتهت الفترة التجريبية لـ«{isolated(tenant.name)}» وأصبحت مساحة العمل للقراءة فقط، والبيانات محفوظة. يشترك صاحب المحل من لوحة المالك.",
                  f"The free trial of “{isolated(tenant.name)}” has ended: the workspace is now read-only and the data is kept. "
                  "The owner subscribes from the owner portal."),
            type="billing_alert",
            severity="warning",
        )
        processed_count += 1

    # Plans paid ahead that start now (a downgrade after the dearer period, #68).
    from app.platform.billing.services.subscriptions import apply_due_plan_changes

    processed_count += await apply_due_plan_changes(db)

    # Paid periods that ended (#66): read-only from the end date itself; this marks and tells them.
    paid = (await db.execute(select(Tenant).where(
        Tenant.status == "active", Tenant.plan != "trial",
        Tenant.paid_until.is_not(None), Tenant.paid_until < now,
    ))).scalars().all()
    for tenant in paid:
        tenant.status = "expired"
        await notify_people(
            db, "settings",
            tenant_id=tenant.id,
            title=("انتهت فترة الاشتراك المدفوعة", "The paid subscription has ended"),
            body=(f"انتهت فترة اشتراك «{isolated(tenant.name)}» وأصبحت مساحة العمل للقراءة فقط، والبيانات محفوظة. يجدّده صاحب المحل من لوحة المالك.",
                  f"The subscription of “{isolated(tenant.name)}” has ended: the workspace is now read-only and the data is kept. "
                  "The owner renews it from the owner portal."),
            type="billing_alert",
            severity="error",
        )
        processed_count += 1

    await db.commit()
    return {
        "message": f"تم فحص الاشتراكات وتحديث {processed_count} منشأة منتهية وتوجيه تنبيهات مباشرة",
        "items_processed": processed_count,
    }


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


async def _their_branches(db: AsyncSession, tenant_id: uuid.UUID, users: list[uuid.UUID]) -> dict[uuid.UUID, tuple[uuid.UUID, ...] | None]:
    """The branches each of them reads, None for every one (platform/permissions/branches.py). Who works in none yet is left out."""
    rows = (await db.execute(text(f"""
        SELECT u.id, {EVERY_BRANCH_SQL} AS every,
               ARRAY(SELECT uw.warehouse_id FROM user_warehouses uw WHERE uw.user_id = u.id ORDER BY uw.warehouse_id) AS there
          FROM users u WHERE u.tenant_id = :t AND u.id = ANY(:ids)"""), {"t": tenant_id, "ids": users})).all()
    return {r.id: None if r.every else tuple(r.there) for r in rows if r.every or r.there}


def _sales_in_words(sales: dict, theirs: bool) -> tuple[str, str]:
    net, returned = Decimal(sales["total_sales"]), Decimal(sales["returns_total"])
    invoices, returns = sales["invoice_count"], sales["returns_count"]
    where_ar, where_en = (" في فروعك", " in your branches") if theirs else ("", "")
    if not invoices and not returns:
        return f"مفيش مبيعات{where_ar}", f"no sales{where_en}"
    ar = (f"صافي المبيعات{where_ar} {isolated(f'{net:,.2f} ج.م')} من "
          + counted(invoices, "فاتورة واحدة", "فاتورتين", "فواتير", "فاتورة"))
    en = f"net sales{where_en} of {isolated(f'{net:,.2f} EGP')} from {count(invoices, 'invoice')}"
    if returns:
        ar += (f"، بعد خصم {counted(returns, 'مرتجع واحد', 'مرتجعين', 'مرتجعات', 'مرتجع')} "
               f"بقيمة {isolated(f'{returned:,.2f} ج.م')}")
        en += f", after {count(returns, 'return')} worth {isolated(f'{returned:,.2f} EGP')}"
    return ar, en


def _short_in_words(low: int) -> tuple[str, str]:
    if not low:
        return "مفيش أصناف محتاجة توريد.", "No items need restocking."
    return (f"محتاج توريد: {counted(low, 'صنف واحد', 'صنفين', 'أصناف', 'صنف')} عند حد الطلب أو أقل.",
            f"{count(low, 'item')} reached {'its' if low == 1 else 'their'} reorder point or ran out "
            f"and {'needs' if low == 1 else 'need'} restocking.")


async def generate_daily_metrics_digest(db: AsyncSession, due: datetime.datetime | None = None) -> dict[str, Any]:
    """Tells every active workspace's people who may see its reports (`reports`) their day: net sales by
    the reports' rule, and how many products are short (inventory/services/stock.py), both of the branches each of them reads, the sample data
    left out. The nightly timer fires at midnight in Cairo (01:00 in summer), when the shop's new day has no
    sales yet, so the day is the one six hours ago: the day that just ended. `due`: when it should have run, for
    one that runs late because the shop's server was off."""
    from app.activities.general.modules.reporting.service import workspace_day_sales
    from app.platform.billing.services.invoice_notice import PLANS_PAGE, RUNS, invoice_limit_state
    from app.platform.tenancy.clock import local_date

    day = local_date((due or _now()) - datetime.timedelta(hours=6))
    date = f"{day:%d/%m/%Y}"
    tenant_ids = (await db.execute(select(Tenant.id).where(Tenant.status.in_(["active", "trial"])))).scalars().all()
    for tenant_id in tenant_ids:
        # Near the plan's monthly invoices, those of them who run the workspace read it here too.
        plan = await invoice_limit_state(db, tenant_id, day)
        run_it = set(await people(db, tenant_id, RUNS)) if plan else set()
        told: dict[tuple[uuid.UUID, ...] | None, tuple[tuple[str, str], tuple[str, str]]] = {}
        for user_id, theirs in (await _their_branches(db, tenant_id, await people(db, tenant_id, "reports"))).items():
            if theirs not in told:
                told[theirs] = (_sales_in_words(await workspace_day_sales(db, tenant_id, day, theirs), theirs is not None),
                                _short_in_words((await short_of(db, theirs, tenant_id=tenant_id, samples=False)).products))
            (sales_ar, sales_en), (low_ar, low_en) = told[theirs]
            plan_ar = plan_en = ""
            if user_id in run_it:
                used, limit = f"{plan['used']:,}", f"{plan['max']:,}"
                plan_ar = f" فواتير الشهر في الباقة: {used} من {limit}، والبيع مكمّل بعد الحد. تقدر تكبّر الباقة من صفحة الباقات."
                plan_en = f" The month's invoices in your plan: {used} of {limit}. Sales carry on past the limit; upgrade from the plans page."
            add_notification(
                db,
                tenant_id=tenant_id,
                user_id=user_id,
                title=("ملخص اليوم", "Daily performance digest"),
                body=(f"يوم {date}: {sales_ar}. {low_ar}{plan_ar}", f"{date}: {sales_en}. {low_en}{plan_en}"),
                type="system",
                severity="info",
                link=PLANS_PAGE if user_id in run_it else None,
            )

    await db.commit()
    return {
        "message": f"تم توليد ونشر {len(tenant_ids)} ملخصاً تشغيلياً يومياً لكافة المنشآت النشطة",
        "items_processed": len(tenant_ids),
    }


async def cleanup_system_stale_data(db: AsyncSession) -> dict[str, Any]:
    """Prunes expired auth sessions and old automation logs older than 30 days."""
    cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=30)
    del_stmt = (
        AutomationJobLog.__table__.delete().where(AutomationJobLog.created_at < cutoff)
    )
    res = await db.execute(del_stmt)
    deleted_rows = res.rowcount if hasattr(res, "rowcount") else 0
    await db.commit()
    return {
        "message": f"تم تنظيف السجلات المؤقتة القديمة بنجاح ({deleted_rows} سجل تم حذفه)",
        "items_processed": deleted_rows,
    }


async def measure_storage(db: AsyncSession) -> dict[str, Any]:
    """Each workspace's storage, analysed by module; a warning at 80% (ADR-006 D3). The message also
    says what the photos' widths take on the disk, which no workspace is charged for."""
    from app.framework.storage import generated_everywhere, measure_all

    n = await measure_all(db)
    widths = await generated_everywhere(db)
    return {"message": f"قيست مساحة التخزين لـ {n} منشأة. مقاسات الصور اللي المنصة بتعملها واخدة "
                       f"{widths / 1024 / 1024:.1f} ميجا على القرص، ومش محسوبة على أي منشأة", "items_processed": n}


async def accounting_reconciliation(db: AsyncSession) -> dict[str, Any]:
    """The ledger against the operational balances in every workspace with accounting (ADR-014 D8);
    differences are notified to whoever reads the accounting reports, at most once a day. Before it, what rounding left in
    every workspace's stock goes to the cost of goods sold (inventory/services/cost_rounding.py)."""
    from app.activities.general.modules.accounting.services.nightly import reconcile_all
    from app.activities.general.modules.inventory.services.cost_rounding import settle_all

    rounded = await settle_all(db)
    out = await reconcile_all(db)
    if rounded["failed"]:
        out["failed"] = out.get("failed", 0) + rounded["failed"]
        out["message"] += f"، وتعذر ترحيل فروق تقريب التكلفة في {rounded['failed']}"
    return out


async def recurring_expenses(db: AsyncSession) -> dict[str, Any]:
    """The next draft of every recurring expense whose date has come, in every workspace (FIN-9)."""
    from app.activities.general.modules.finance.services.recurring import run_all

    return await run_all(db)


async def idempotency_cleanup(db: AsyncSession) -> dict[str, Any]:
    """Idempotency keys older than a week, in every workspace (app/framework/idempotency.py), the
    refused checkouts' drafts an earlier version kept (app/platform/site/checkout_draft.py) and the
    site carts left open past their days (app/platform/site/cart_retention.py, #521)."""
    from app.framework.idempotency import KEEP_DAYS, purge_old
    from app.platform.site.cart_retention import GUEST_DAYS, purge_abandoned
    from app.platform.site.checkout_draft import KEEP_MINUTES, purge_expired

    n = await purge_old(db)
    drafts = await purge_expired(db)
    carts = await purge_abandoned(db)
    return {"message": f"حُذف {n} مفتاح منع تكرار أقدم من {KEEP_DAYS} أيام، واتمسحت {drafts} بيانات طلب "
                       f"مرفوض أقدم من {KEEP_MINUTES} دقيقة، واتحذفت {carts} سلة متروكة "
                       f"(أكثر من {GUEST_DAYS} يوم بدون تعديل)", "items_processed": n + drafts + carts}


async def owner_billing_reminders(db: AsyncSession) -> dict[str, Any]:
    """Trial and renewal reminders by email to owners with a verified address (#72)."""
    from app.platform.billing.owner_emails import billing_reminders

    return await billing_reminders(db)


async def community_webhooks(db: AsyncSession) -> dict[str, Any]:
    """Webhooks to community modules' servers that are due a retry (ADR-007)."""
    from app.platform.community.events import deliver_due

    return await deliver_due()


# `group`: when it runs, the same as in deploy/server/mizan-cron.sh (production's timers). A shop's own server
# goes by it (app/onprem/jobs.py). `cron` is only what the list shows.
JOB_REGISTRY = {
    "auto_close_shifts": {
        "title": "إغلاق الورديات التلقائي منتصف الليل",
        "title_en": "Midnight Stale Shifts Auto-Close (Z-Report)",
        "description": "إغلاق أي وردية مفتوحة لأكثر من 24 ساعة من غير عدّ الدرج، ويُدخل المدير العدّ لاحقًا",
        "cron": "0 0 * * *",
        "group": "nightly",
        "handler": auto_close_stale_shifts,
    },
    "enforce_subscription_expiry": {
        "title": "متابعة الاشتراكات والتجربة المجانية",
        "title_en": "Subscription & Trial Expiry Enforcement",
        "description": "فحص صلاحية المستأجرين وتحديث حالة الحساب وإصدار إشعارات الترقية والتجديد",
        "cron": "0 */6 * * *",
        "group": "six-hourly",
        "handler": enforce_subscription_expiry,
    },
    "owner_billing_reminders": {
        "title": "تذكير المالكين بالتجديد بالبريد",
        "title_en": "Owner Trial & Renewal Email Reminders",
        "description": "إرسال تذكير بالبريد قبل انتهاء الفترة التجريبية أو الاشتراك وعند انتهائهما، مرة واحدة لكل موعد",
        "cron": "0 7 * * *",
        "group": "daily",
        "handler": owner_billing_reminders,
    },
    "generate_daily_metrics_digest": {
        "title": "ملخص العمليات والتنبيهات اليومي",
        "title_en": "Daily Performance & Low-Stock Digest",
        "description": "تجميع إجمالي مبيعات اليوم والنواقص وإرسال تقرير تشغيلي لكافة المنشآت",
        "cron": "0 23 * * *",
        "group": "nightly",
        "handler": generate_daily_metrics_digest,
    },
    "cleanup_system_stale_data": {
        "title": "تنظيف السجلات والبيانات المؤقتة",
        "title_en": "Maintenance & Stale Data Cleanup",
        "description": "أرشفة وتنظيف سجلات المهام المؤقتة وجلسات المصادقة القديمة",
        "cron": "0 3 * * 0",
        "group": "weekly",
        "handler": cleanup_system_stale_data,
    },
    "community_webhooks": {
        "title": "إعادة محاولة إشعارات وحدات المطورين",
        "title_en": "Retry community module webhooks",
        "description": "إرسال إشعارات وحدات المطورين التي لم تصل بعد، مع مهلة متزايدة حتى يوم كامل",
        "cron": "15 * * * *",
        "group": "hourly",
        "handler": community_webhooks,
    },
    "measure_storage": {
        "title": "قياس مساحة التخزين لكل منشأة",
        "title_en": "Measure each workspace's storage",
        "description": "قياس البيانات والملفات لكل منشأة حسب الوحدة، وتنبيه عند 80% من حد الباقة",
        "cron": "0 4 * * *",
        "group": "nightly",
        "handler": measure_storage,
    },
    "accounting_reconciliation": {
        "title": "مطابقة الدفاتر مع الأرصدة ليلاً",
        "title_en": "Nightly ledger reconciliation",
        "description": "مقارنة حسابات الدفاتر بأرصدة العملاء والموردين والخزائن والمحافظ والمخزون، وتنبيه المحاسب عند وجود فروق",
        "cron": "30 4 * * *",
        "group": "nightly",
        "handler": accounting_reconciliation,
    },
    "recurring_expenses": {
        "title": "إنشاء المصروفات الدورية",
        "title_en": "Create recurring expenses",
        "description": "إنشاء المصروف التالي لكل مصروف دوري حلّ موعده، مسودةً بانتظار الاعتماد (لا يُصرف شيء آليًا)",
        "cron": "0 2 * * *",
        "group": "nightly",
        "handler": recurring_expenses,
    },
    "idempotency_cleanup": {
        "title": "تنظيف مفاتيح منع التكرار القديمة",
        "title_en": "Idempotency keys clean-up",
        "description": "حذف مفاتيح منع تكرار العمليات (إعادة الإرسال) التي مضى عليها أكثر من 7 أيام، "
                       "ومسح بيانات الطلبات المرفوضة في صفحة إتمام الطلب بعد نص ساعة، "
                       "وحذف سلال الموقع المتروكة بعد 30 يوم بدون تعديل (90 للعميل المسجّل)",
        "cron": "15 2 * * *",
        "group": "nightly",
        "handler": idempotency_cleanup,
    },
}


FAILED = "المهمة ما اكتملتش. السبب متسجل عندنا."
ABOUT_A_MOMENT = {"generate_daily_metrics_digest"}


async def run_job(job_name: str, db: AsyncSession, tenant_id: str | None = None, *,
                  due: datetime.datetime | None = None) -> dict[str, Any]:
    """Execute a single registered automation worker task by key. A handler that goes on past a workspace it couldn't
    do says how many in `failed`: the run then failed, though the others' work is done and kept. `due`: when it should
    have run, for the jobs that are about a moment (the digest's day)."""
    if job_name not in JOB_REGISTRY:
        raise KeyError(f"Automation job '{job_name}' is not registered.")

    job_def = JOB_REGISTRY[job_name]
    start_ts = time.time()
    job_log = AutomationJobLog(
        job_name=job_name,
        tenant_id=uuid.UUID(tenant_id) if tenant_id else None,
        status="running",
        start_time=datetime.datetime.now(datetime.timezone.utc),
    )
    db.add(job_log)
    await db.commit()
    await db.refresh(job_log)
    run_id = job_log.id

    try:
        handler = job_def["handler"]
        result = await (handler(db, due=due) if due and job_name in ABOUT_A_MOMENT else handler(db))
        duration_ms = int((time.time() - start_ts) * 1000)

        status = "failed" if result.get("failed") else "success"
        job_log.status = status
        job_log.end_time = datetime.datetime.now(datetime.timezone.utc)
        job_log.duration_ms = duration_ms
        job_log.items_processed = result.get("items_processed", 0)
        job_log.message = result.get("message", "Job completed successfully")

        # Update schedule last_run
        sched_stmt = (
            update(AutomationSchedule)
            .where(AutomationSchedule.job_name == job_name)
            .values(last_run_at=datetime.datetime.now(datetime.timezone.utc))
        )
        await db.execute(sched_stmt)
        await db.commit()

        return {
            "status": status,
            "job_name": job_name,
            "title": job_def["title"],
            "duration_ms": duration_ms,
            "items_processed": job_log.items_processed,
            "message": job_log.message,
        }

    except Exception as exc:
        duration_ms = int((time.time() - start_ts) * 1000)
        logger.error("Job %s failed after %dms: %s", job_name, duration_ms, exc, exc_info=True)
        # A job may stop with a workspace still bound, which hides its run from it, or in a transaction the database
        # has given up on. So its run is written on a connection of its own; without that it stayed "running".
        current_tenant_id.set(None)
        try:
            await db.commit()
        except Exception:  # noqa: BLE001 (the job's own error is the one to report)
            await db.rollback()
        async with AsyncSessionLocal() as own:
            await own.execute(update(AutomationJobLog).where(AutomationJobLog.id == run_id).values(
                status="failed", end_time=datetime.datetime.now(datetime.timezone.utc), duration_ms=duration_ms,
                error_details=str(exc), message=FAILED))
            await own.commit()
        return {
            "status": "failed",
            "job_name": job_name,
            "title": job_def["title"],
            "duration_ms": duration_ms,
            "error": type(exc).__name__,  # its text is in the log above, not in an answer
        }


async def run_all_jobs(db: AsyncSession) -> list[dict[str, Any]]:
    """Execute all registered automation jobs sequentially."""
    results = []
    for job_name in JOB_REGISTRY.keys():
        res = await run_job(job_name, db)
        results.append(res)
    return results
