"""The plan's monthly invoice limit never stops a sale: a customer is waiting at the till. Those who run
the workspace are told instead, once at 80% of the month's invoices and once at the limit (a
notification), in the nightly digest, and on the home and plans pages (plan_gating's usage). A cashier
sees none of it: these notifications are each person's own, never the workspace's shared ones."""
import logging
import uuid
from datetime import date

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.billing.services import plan_gating

logger = logging.getLogger(__name__)

PLANS_PAGE = "/pricing"


async def invoice_limit_state(db: AsyncSession, tenant_id: uuid.UUID, day: date | None = None) -> dict | None:
    """{"level", "used", "max"} once the month of `day` (today's) is near the plan's invoices or past
    them, else None."""
    tenant = await plan_gating.get_tenant_by_id(db, tenant_id)
    limit = plan_gating.get_plan_limits(tenant.plan)["max_monthly_sales"]
    used = await plan_gating.monthly_invoice_count(db, tenant_id, day)
    level = plan_gating.invoice_limit_level(used, limit)
    return {"level": level, "used": used, "max": limit} if level else None


async def people(db: AsyncSession, tenant_id: uuid.UUID) -> list[tuple[uuid.UUID, bool]]:
    """The workspace's active users, and whether each runs it: one of their roles has `settings`, the
    permission that opens its subscription."""
    return [(r.id, r.runs) for r in (await db.execute(text("""
        SELECT u.id, COALESCE(bool_or(r.grants @> '["settings"]'), false) AS runs
        FROM users u
        LEFT JOIN user_role_assignments a ON a.user_id = u.id AND a.is_active
             AND (a.valid_from IS NULL OR a.valid_from <= now()) AND (a.valid_until IS NULL OR a.valid_until > now())
        LEFT JOIN sys_roles r ON r.id = a.role_id
        WHERE u.tenant_id = :t AND u.is_active
        GROUP BY u.id
    """), {"t": tenant_id})).all()]


async def tell_invoice_limit(db: AsyncSession, tenant_id: uuid.UUID) -> bool:
    """Notify those who run the workspace when the month reaches 80% of the plan's invoices, and again
    at the limit: each once a month, or again after a change of plan. The caller commits."""
    from app.platform.notifications.write import add_notification

    state = await invoice_limit_state(db, tenant_id)
    if not state:
        return False
    # Two tills can cross it together: the second waits for the first one's notice, then sees it.
    already = text("""
        SELECT 1 FROM notifications
        WHERE tenant_id = :t AND type = 'billing_alert' AND created_at >= :since
          AND data_json->>'invoice_limit' IN (:level, 'reached') AND data_json->>'max' = :max LIMIT 1
    """).bindparams(t=tenant_id, since=plan_gating.month_start(), level=state["level"], max=str(state["max"]))
    if await db.scalar(already):
        return False
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"invoice-limit:{tenant_id}"})
    if await db.scalar(already):
        return False
    used, limit, reached = f"{state['used']:,}", f"{state['max']:,}", state["level"] == "reached"
    for user_id, runs in await people(db, tenant_id):
        if not runs:
            continue
        add_notification(
            db, tenant_id=tenant_id, user_id=user_id, type="billing_alert", severity="warning",
            title=(f"وصلت إلى حد فواتير الباقة: {used} من {limit} هذا الشهر" if reached else
                   f"اقتربت من حد فواتير الباقة: {used} من {limit} هذا الشهر",
                   f"Your plan's invoices for this month are used up: {used} of {limit}" if reached else
                   f"Close to your plan's invoices for this month: {used} of {limit}"),
            body=("البيع مستمر ولا يتوقف عند الحد. لو كان هذا حجم مبيعاتك كل شهر، فباقة أكبر تناسبك.",
                  "Sales carry on past the limit. If you sell this much every month, a bigger plan fits you."),
            link=PLANS_PAGE, data={"invoice_limit": state["level"], "used": state["used"], "max": state["max"]})
    await db.flush()
    return True


async def after_sale(db: AsyncSession, tenant_id: uuid.UUID | None) -> None:
    """tell_invoice_limit once a sale is recorded. The sale is made: whatever fails here is only logged."""
    if not tenant_id:
        return
    try:
        async with db.begin_nested():
            await tell_invoice_limit(db, tenant_id)
        await db.commit()
    except Exception as e:
        logger.warning("Failed the invoice limit notice: %s", e)
