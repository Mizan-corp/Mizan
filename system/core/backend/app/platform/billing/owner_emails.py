"""Billing emails to owners (#72): the receipt after a payment, and trial and renewal reminders.

Sent only to a verified address, each once (owner_mail.send_once), never blocking or failing the
payment or the job that triggers it. Cloud workspaces only: on-site installs bill differently.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger("mizan.billing_emails")


def _panel(path: str = "/") -> str:
    from app.core.config import settings

    return settings.OWNER_APP_URL.rstrip("/") + path


async def _tenant_owner(db: AsyncSession, tenant_id):
    from app.platform.auth.models.owner import OwnerAccount
    from app.platform.tenancy.models import Tenant

    tenant = await db.get(Tenant, tenant_id)
    owner = (await db.get(OwnerAccount, tenant.owner_account_id, populate_existing=True)
             if tenant and tenant.owner_account_id else None)
    return tenant, owner


async def email_receipt(db: AsyncSession, invoice) -> bool:
    """The paid invoice's receipt to the workspace owner. Call after the payment is committed;
    never raises."""
    from app.platform.auth.services.owner_mail import send_once
    from app.platform.billing.plans import PLANS_CONFIG
    from app.platform.billing.receipt import price_lines, receipt_file
    from app.platform.notifications.emails import receipt_email
    from app.platform.tenancy.clock import local_date

    try:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        tenant, owner = await _tenant_owner(db, invoice.tenant_id)
        if not tenant or not owner:
            return False
        content, media, ext = await receipt_file(invoice, tenant.name, owner.full_name)
        period = None
        lines = [f"{label}: {price}" for label, price in price_lines(invoice)[0 if invoice.months == 0 else 1:]]
        if invoice.months != 0:
            lines.insert(0, PLANS_CONFIG.get(invoice.plan, {}).get("name") or invoice.plan)
            days = [f"{local_date(d):%Y-%m-%d}" for d in (invoice.period_start, invoice.period_end) if d]
            period = " → ".join(days)
        subject, html, plain = receipt_email(owner.full_name, tenant.name, invoice.invoice_ref, f"{invoice.amount_egp:,.2f} ج.م",
                                             "، ".join(lines), period, _panel("/invoices"))
        return await send_once(db, owner, "receipt", invoice.invoice_ref, subject, html, plain,
                               attachments=[{"filename": f"Mizan-{invoice.invoice_ref}.{ext}", "content": content,
                                             "type": media.split(";")[0]}])
    except Exception as e:
        logger.warning("Receipt email for %s failed: %s", getattr(invoice, "invoice_ref", "?"), e)
        return False


async def billing_reminders(db: AsyncSession, now: datetime | None = None) -> dict:
    """Trials and paid periods ending in 7, 3 and 1 days, and ended: one email each (per workspace and end date)
    to the owner's verified address."""
    from app.platform.auth.models.owner import OwnerAccount
    from app.platform.auth.services.owner_mail import send_once
    from app.platform.billing.services.end_notice import warn_step
    from app.platform.billing.services.plan_gating import ends_at
    from app.platform.notifications.emails import reminder_email
    from app.platform.tenancy import clock
    from app.platform.tenancy.models import Tenant

    await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
    now = now or datetime.now(UTC)
    rows = (await db.execute(
        select(Tenant, OwnerAccount).join(OwnerAccount, OwnerAccount.id == Tenant.owner_account_id)
        .where(Tenant.deployment_mode == "cloud_saas", OwnerAccount.email_verified_at.is_not(None), OwnerAccount.is_active)
        .execution_options(populate_existing=True)  # current rows, not what the session already holds
    )).all()
    sent = failed = 0
    for tenant, owner in rows:
        end = ends_at(tenant)
        if end is None:
            continue
        kind, ref = "trial" if tenant.plan == "trial" else "paid", f"{tenant.id}:{end:%Y-%m-%d}"
        if now >= end:
            if now - end > timedelta(days=7):
                continue  # long gone: don't start mailing about it now
            kind += "_expired"
        elif step := warn_step(end, now):
            kind, ref = f"{kind}_ending", f"{ref}:{step}"
        else:
            continue
        subject, html, plain = reminder_email(kind, owner.full_name, tenant.name, clock.days_left(end, now), _panel(f"/workspaces/{tenant.id}"))
        try:
            if await send_once(db, owner, kind, ref, subject, html, plain):
                sent += 1
        except Exception as e:
            failed += 1
            logger.warning("Reminder %s for %s failed: %s", kind, tenant.id, e)
    return {"message": f"أُرسل {sent} تذكيرًا بالبريد" + (f"، وتعذر إرسال {failed}" if failed else ""),
            "items_processed": sent, "failed": failed}
