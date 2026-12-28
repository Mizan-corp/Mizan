"""Telling the shop what a visitor just left on its site: an order, a contact message, a service request.

Each arrival notifies, in Arabic and English, the people who handle it (whoever holds its permission,
and the workspace's owner): their own notifications, never the workspace's shared ones, which a
cashier would read too. The count on the ERP's menu is `waiting`.

`tell` runs in the visitor's transaction, inside a savepoint: the notice is kept exactly when the
arrival is, and whatever fails here is only logged, so it can never lose an order.
"""
from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass

from fastapi import APIRouter, Depends
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.platform.auth.models.user import User
from app.platform.settings import countries
from app.platform.settings.countries import money

logger = logging.getLogger("mizan.site_arrivals")

arrivals_router = APIRouter(prefix="/site", tags=["Site arrivals"])

EXCERPT = 160


@dataclass(frozen=True)
class Kind:
    permission: str  # who handles it
    type: str        # the notification's


KINDS = {
    "order": Kind("site.orders", "storefront_order"),
    "message": Kind("site.messages", "site_message"),
    "request": Kind("helpdesk:view", "site_request"),
}


def link_of(kind: str, record) -> str:
    """The ERP page the arrival opens on."""
    return {"order": f"/website/orders?order={record.id}", "message": "/website/messages", "request": "/helpdesk"}[kind]


def one_line(value: str | None, limit: int = EXCERPT) -> str:
    """A visitor's words on one line, cut at `limit`."""
    flat = " ".join(str(value or "").split())
    return flat if len(flat) <= limit else flat[:limit - 1].rstrip() + "…"


def sender_of(submission) -> str:
    """Who left a contact message, as they named themselves; "" when they didn't."""
    payload = submission.payload if isinstance(submission.payload, dict) else {}
    return one_line(payload.get("name") or payload.get("email") or payload.get("phone"), 80)


def words(kind: str, record, country: str | None) -> tuple[tuple[str, str], tuple[str, str]]:
    """The notification's title and body, each as (Arabic, English)."""
    if kind == "order":
        name = one_line(record.customer_name, 80)
        total = {lang: money.format(money.exact(record.total_amount), lang, country=country) for lang in ("ar", "en")}
        return ((f"طلب جديد من الموقع ({record.order_number})", f"New website order ({record.order_number})"),
                (f"من {name}، بإجمالي {total['ar']}. افتحه وأكّده مع العميل.",
                 f"From {name}, {total['en']} in total. Open it and confirm it with the customer."))
    if kind == "message":
        name, said = sender_of(record), one_line((record.payload or {}).get("message"))
        return (("رسالة جديدة من الموقع", "New message from the website"),
                (f"من {name or 'زائر'}: {said}", f"From {name or 'a visitor'}: {said}"))
    name, service = one_line(record.name, 80), one_line(record.service_name, 80)
    return ((f"طلب خدمة جديد من الموقع ({record.reference})", f"New service request from the website ({record.reference})"),
            (f"من {name}: {service}. راجعه ورد عليه.", f"From {name}: {service}. Review it and get back to them."))


async def people(db: AsyncSession, tenant_id: uuid.UUID, permission: str) -> list[uuid.UUID]:
    """The active users who handle it: one of their roles has `permission`, or they own the workspace."""
    return list((await db.execute(text("""
        SELECT u.id FROM users u
        WHERE u.tenant_id = :t AND u.is_active AND (u.owner_account_id IS NOT NULL OR EXISTS (
            SELECT 1 FROM user_role_assignments a JOIN sys_roles r ON r.id = a.role_id
            WHERE a.tenant_id = :t AND a.user_id = u.id AND a.is_active
              AND (a.valid_from IS NULL OR a.valid_from <= now()) AND (a.valid_until IS NULL OR a.valid_until > now())
              AND r.grants @> CAST(:p AS jsonb)))
    """), {"t": tenant_id, "p": json.dumps([permission])})).scalars().all())


async def tell(db: AsyncSession, tenant_id: uuid.UUID, kind: str, record) -> None:
    """Notify the people who handle this arrival. The caller has flushed or will commit `record`."""
    from app.platform.notifications.write import add_notification

    await db.flush()  # the arrival itself: its own failure is the caller's, not ours to hide
    try:
        async with db.begin_nested():
            title, body = words(kind, record, await countries.workspace_country(db))
            for user_id in await people(db, tenant_id, KINDS[kind].permission):
                add_notification(db, tenant_id=tenant_id, user_id=user_id, type=KINDS[kind].type, severity="info",
                                 title=title, body=body, link=link_of(kind, record), data={"id": str(record.id)})
    except Exception as e:
        logger.warning("Could not notify the shop of a new %s: %s", kind, e)


# ── What still waits on the shop ─────────────────────────────────────────────────────────────

async def _count(db: AsyncSession, stmt) -> int:
    return int(await db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)


async def waiting_orders(db: AsyncSession, tenant_id: uuid.UUID, stages: list[dict]) -> int:
    """Orders nobody has taken on yet: still at the first stage."""
    from app.activities.general.modules.storefront.models import StorefrontOrder as O

    return await _count(db, select(O.id).where(O.tenant_id == tenant_id, O.status == stages[0]["id"]))


async def waiting_messages(db: AsyncSession, tenant_id: uuid.UUID) -> int:
    from app.platform.site.models import SiteFormSubmission as F

    return await _count(db, select(F.id).where(F.tenant_id == tenant_id, F.read_at.is_(None)))


async def waiting_requests(db: AsyncSession, tenant_id: uuid.UUID) -> int:
    from app.activities.general.modules.helpdesk.models import HelpdeskEnquiry as E

    return await _count(db, select(E.id).where(E.tenant_id == tenant_id, E.status == "new"))


@arrivals_router.get("/waiting")
async def waiting(db: AsyncSession = Depends(get_db),
                  user: User = Depends(require_perm("site.orders", "site.messages", "helpdesk:view"))):
    """The counts on the ERP's menu: orders to confirm, messages to read, requests to call back. A
    kind the user may not see is 0."""
    from app.framework.activation import get_active_modules
    from app.framework.stages import stages_for
    from app.platform.permissions.access import can

    tid, modules = user.tenant_id, set(await get_active_modules(db))
    site = "website" in modules
    return {
        "orders": await waiting_orders(db, tid, await stages_for(db, "website_order")) if site and can(user, "site.orders") else 0,
        "messages": await waiting_messages(db, tid) if site and can(user, "site.messages") else 0,
        "requests": await waiting_requests(db, tid) if "helpdesk" in modules and can(user, "helpdesk:view") else 0,
    }
