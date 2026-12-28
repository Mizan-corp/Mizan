"""Website customers: the Website tab's panel over storefront accounts.

docs/storefront-accounts-design.md slice 2b. The accounts themselves are created
by the public code endpoints (website_api/routers/public_accounts.py) and live in
site_customers / site_customer_codes. This module is the merchant's authenticated
view over them: the pending one-time codes the merchant has to read out while the
merchant-visible sender is the only one enabled (D3a), the workspace's customers,
one customer's orders, and deleting an account (customer_delete.py).

Every route is guarded by site.customers and filtered to the caller's workspace, the
same way the orders surface next door is. A code's plaintext copy is shown only
while that code is unused and unexpired: the row keeps it for exactly that window
(D3a) and verification never reads it.

An order belongs to a customer in two ways (D7): it carries the customer_id a
signed-in checkout set, or its phone resolves to the account's verified number
through app/platform/site/phone_match.py - the last ten digits of each side. Both
arms live in app/platform/site/customer_orders.py, and the visitor's own order
history reads through the same module, so the panel and the account page always
agree about which orders are whose.
"""
from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.storefront.models import StorefrontOrder
from app.db.base import get_db
from app.dependencies import require_perm
from app.platform.auth.models.user import User
from app.platform.site.code_sender import WhatsAppSender, build_code_sender
from app.framework.stages import stage_out
from app.platform.site.customer_orders import owner_condition
from app.platform.site.models import SiteCustomer, SiteCustomerCode
from app.platform.site.phone_match import phone_digits, phone_tail_expr
from app.platform.site.send_ceiling import last_reached
from app.platform.tenancy.context import current_tenant_id

from .orders import _order, _stages

customers_router = APIRouter(prefix="/site/customers", tags=["Site customers"])

_MAX_PENDING_CODES = 50
_MAX_CUSTOMER_ORDERS = 50


def _tenant_id(user: User) -> uuid.UUID:
    tid = current_tenant_id.get() or user.tenant_id
    if not tid:
        raise HTTPException(status_code=400, detail="لا توجد مساحة عمل مرتبطة")
    return tid


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


# A dead gateway must not make every merchant page load wait for its timeout, so
# the session answer is cached briefly, keyed by the gateway and session.
_SENDER_CACHE_SECONDS = 30
_sender_cache: dict[str, tuple[float, dict]] = {}


@customers_router.get("/sender")
async def sender_status(user: User = Depends(require_perm("site.customers"))):
    """Which channel carries sign-in codes, and whether the WhatsApp session is up.

    The panel shows this next to the pending codes: a merchant reading a code out
    is using the fallback, and should see whether the primary channel is down
    (design doc, "When the session drops").
    """
    sender = build_code_sender()
    if not isinstance(sender, WhatsAppSender):
        return {"channel": sender.channel, "state": None, "ready": False}
    cached = _sender_cache.get(sender.cache_key)
    now = time.monotonic()
    if cached and now - cached[0] < _SENDER_CACHE_SECONDS:
        return cached[1]
    state = await sender.session_state()
    payload = {"channel": sender.channel, "state": state, "ready": state == "ready"}
    _sender_cache[sender.cache_key] = (now, payload)
    return payload


@customers_router.get("/pending-codes")
async def list_pending_codes(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_perm("site.customers")),
):
    """The codes the merchant can still read out: unused, unexpired, plaintext.

    `interim` tells the panel that this delivery path is the fallback one; the
    panel labels it as such rather than presenting it as the product.
    """
    tid = _tenant_id(user)
    now = datetime.now(timezone.utc)
    codes = (await db.execute(
        select(SiteCustomerCode)
        .where(
            SiteCustomerCode.tenant_id == tid,
            SiteCustomerCode.used_at.is_(None),
            SiteCustomerCode.expires_at > now,
            SiteCustomerCode.code_plain.is_not(None),
        )
        .order_by(SiteCustomerCode.created_at.desc())
        .limit(_MAX_PENDING_CODES)
    )).scalars().all()

    names: dict[str, str | None] = {}
    if codes:
        rows = (await db.execute(
            select(SiteCustomer.phone_e164, SiteCustomer.name)
            .where(
                SiteCustomer.tenant_id == tid,
                SiteCustomer.phone_e164.in_({c.phone_e164 for c in codes}),
            )
        )).all()
        names = {phone: name for phone, name in rows}

    return {
        "interim": True,
        "items": [
            {
                "id": str(c.id),
                "phone_e164": c.phone_e164,
                "code": c.code_plain,
                "customer_name": names.get(c.phone_e164),
                "attempts": c.attempts,
                "created_at": _iso(c.created_at),
                "expires_at": _iso(c.expires_at),
                "seconds_left": max(0, int((c.expires_at - now).total_seconds())),
            }
            for c in codes
        ],
        # When the hour's ceiling on sent codes was last reached (send_ceiling.py), or None.
        "ceiling": await last_reached(db, tid),
    }


@customers_router.get("")
async def list_customers(
    search: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_perm("site.customers")),
):
    """The workspace's customers, newest first, each with its order count."""
    tid = _tenant_id(user)
    stmt = select(SiteCustomer).where(SiteCustomer.tenant_id == tid)
    if search:
        like = f"%{search}%"
        conds = [SiteCustomer.name.ilike(like), SiteCustomer.phone_e164.ilike(like)]
        digits = "".join(ch for ch in search if ch.isdigit())
        if digits:
            conds.append(SiteCustomer.phone_e164.ilike(f"%{digits}%"))
        stmt = stmt.where(or_(*conds))
    stmt = (
        stmt.order_by(SiteCustomer.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    customers = (await db.execute(stmt)).scalars().all()

    counts: dict[uuid.UUID, tuple[int, datetime | None]] = {}
    if customers:
        # One query for the whole page, grouped by the two things that can link an
        # order to a customer: the customer_id it carries and its phone tail. A
        # group is then attributed to every customer it belongs to (D7's rule),
        # so an order is counted once even when both arms point at the same
        # customer.
        tail = phone_tail_expr(StorefrontOrder.customer_phone)
        tails = {c.id: phone_digits(c.phone_e164) for c in customers}
        rows = (await db.execute(
            select(StorefrontOrder.customer_id, tail,
                   func.count(StorefrontOrder.id), func.max(StorefrontOrder.created_at))
            .where(
                StorefrontOrder.tenant_id == tid,
                or_(StorefrontOrder.customer_id.in_(list(tails)),
                    tail.in_([d for d in tails.values() if d])),
            )
            .group_by(StorefrontOrder.customer_id, tail)
        )).all()
        for group_customer, group_tail, n, last in rows:
            for c in customers:
                digits = tails[c.id]
                if group_customer == c.id or (digits and group_tail == digits):
                    total, previous = counts.get(c.id, (0, None))
                    if previous is None or (last is not None and last > previous):
                        previous = last
                    counts[c.id] = (total + n, previous)

    items = []
    for c in customers:
        total, last = counts.get(c.id, (0, None))
        items.append({
            "id": str(c.id),
            "phone_e164": c.phone_e164,
            "name": c.name,
            "verified_at": _iso(c.verified_at),
            "last_seen_at": _iso(c.last_seen_at),
            "created_at": _iso(c.created_at),
            "orders_count": total,
            "last_order_at": _iso(last),
        })
    return {"items": items, "page": page, "page_size": page_size}


@customers_router.delete("/{customer_id}")
async def delete_customer_account(
    customer_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_perm("site.customers")),
):
    """Delete one visitor account and its personal data (platform/site/customer_delete.py): its
    sessions, codes, addresses and wishlist go, its carts and orders stay unlinked, the orders with
    the name and phone they recorded. Another workspace's account is a 404, like a missing one.
    The audit line names the account by id only."""
    from app.platform.audit.service import log as audit_log
    from app.platform.site.customer_delete import delete_customer

    tid = _tenant_id(user)
    counts = await delete_customer(db, tid, customer_id)
    if counts is None:
        raise HTTPException(status_code=404, detail="العميل غير موجود")
    await audit_log(db, "site_customer", "delete", user.id, getattr(user, "full_name", None), customer_id, counts,
                    "حذف حساب عميل من الموقع")
    await db.commit()
    return {"deleted": True, **counts}


@customers_router.get("/{customer_id}/orders")
async def customer_orders(
    customer_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_perm("site.customers")),
):
    """One customer's orders, newest first. A customer of another workspace is a
    404, exactly like a missing one: the panel must not learn that a phone exists
    somewhere else."""
    tid = _tenant_id(user)
    customer = (await db.execute(
        select(SiteCustomer).where(
            SiteCustomer.id == customer_id,
            SiteCustomer.tenant_id == tid,
        )
    )).scalar_one_or_none()
    if not customer:
        raise HTTPException(status_code=404, detail="العميل غير موجود")
    orders = (await db.execute(
        select(StorefrontOrder)
        .where(
            StorefrontOrder.tenant_id == tid,
            owner_condition(customer.id, customer.phone_e164),
        )
        .order_by(StorefrontOrder.created_at.desc())
        .limit(_MAX_CUSTOMER_ORDERS)
    )).scalars().all()
    # The workspace's stages too, so the panel names each order's stage as the orders list does
    # (renamed in Settings › Stages, in Arabic and English).
    return {"items": [_order(o) for o in orders], "stages": [stage_out(st) for st in await _stages(db)]}
