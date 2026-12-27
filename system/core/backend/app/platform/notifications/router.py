"""
notifications.py — In-App Notification Center & Push Alerts Infrastructure.
- In-App Alerts (Storefront Orders, Low Stock, Overdue AR/AP, Shifts, Subscription)
- Mark as read / Read all / Delete (a shared notification: per user)
- Automated system alert generator
- Device tokens & Firebase FCM push notifications
"""
import logging
import os
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import DateTime, and_, bindparam, case, delete, func, literal, or_, select, update
from sqlalchemy.dialects.postgresql import UUID as PG_UUID, insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import get_current_user, require_perm
from app.platform.notifications.models.device_token import DeviceToken
from app.platform.notifications.models.notification import Notification, NotificationUserState
from app.platform.notifications.write import add_notification, count
from app.platform.tenancy.models import Tenant
from app.platform.auth.models.user import User

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/notifications", tags=["notifications"])

_firebase_app = None


def _get_firebase_app():
    """Lazy-initialize Firebase Admin SDK."""
    global _firebase_app
    if _firebase_app is not None:
        return _firebase_app

    cred_path = os.environ.get("FIREBASE_CREDENTIALS")
    if not cred_path or not os.path.exists(cred_path):
        logger.warning("FIREBASE_CREDENTIALS not set — push notifications disabled")
        return None

    try:
        import firebase_admin
        from firebase_admin import credentials
        cred = credentials.Certificate(cred_path)
        firebase_admin.initialize_app(cred)
        _firebase_app = firebase_admin.get_app()
        logger.info("Firebase Admin SDK initialized")
        return _firebase_app
    except Exception as e:
        logger.error(f"Failed to initialize Firebase: {e}")
        return None


class RegisterTokenRequest(BaseModel):
    token: str
    platform: str = "android"
    device_name: str | None = None


class SendNotificationRequest(BaseModel):
    user_id: uuid.UUID
    title: str
    body: str
    data: dict | None = None


class CreateInAppNotificationIn(BaseModel):
    type: str = "system"
    severity: str = "info"  # info, warning, error, success
    title: str
    body: str
    title_en: str | None = None  # the sender's English, when they give one; else it shows as written
    body_en: str | None = None
    link: str | None = None
    data_json: dict | None = None
    user_id: uuid.UUID | None = None


# =========================================================================
# 1. In-App Notification Center Endpoints
# =========================================================================

# A shared notification (user_id NULL) is the whole workspace's: each user reads it and removes it
# from their own list in NotificationUserState, so nobody changes it for anyone else. Its own
# is_read means "read by everyone" from before per-user reads. One's own notification (user_id
# set) is read and deleted on its row.
_STATE_JOIN = and_(NotificationUserState.notification_id == Notification.id,
                   NotificationUserState.user_id == bindparam("me"))
_SHARED = Notification.user_id.is_(None)
_IS_READ = case((_SHARED, or_(NotificationUserState.read_at.is_not(None), Notification.is_read)),
                else_=Notification.is_read)
_READ_AT = case((_SHARED, func.coalesce(NotificationUserState.read_at, Notification.read_at)),
                else_=Notification.read_at)


def _visible(stmt, user: User):
    """`stmt` over the notifications `user` sees: their own, and the shared ones they kept."""
    return (stmt.select_from(Notification).outerjoin(NotificationUserState, _STATE_JOIN)
            .where(Notification.tenant_id == user.tenant_id,
                   or_(_SHARED, Notification.user_id == user.id),
                   NotificationUserState.hidden_at.is_(None))
            .params(me=user.id))


async def _one(db: AsyncSession, user: User, notification_id: uuid.UUID) -> Notification:
    n = await db.scalar(_visible(select(Notification), user).where(Notification.id == notification_id))
    if n is None:
        raise HTTPException(status_code=404, detail="الإشعار غير موجود")
    return n


async def _set_state(db: AsyncSession, user: User, notification_id: uuid.UUID, **times) -> None:
    """Record when `user` read or hid a shared notification (the first time stays)."""
    stmt = pg_insert(NotificationUserState).values(
        tenant_id=user.tenant_id, notification_id=notification_id, user_id=user.id, **times)
    table = NotificationUserState.__table__
    await db.execute(stmt.on_conflict_do_update(
        index_elements=[table.c.notification_id, table.c.user_id],
        set_={k: func.coalesce(table.c[k], stmt.excluded[k]) for k in times}))


@router.get("")
async def get_notifications(
    unread_only: bool = False,
    type: str | None = None,
    limit: int = Query(40, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """One's notifications and the workspace's shared ones, newest first, read or not for this user,
    with this user's unread and total counts."""
    q = _visible(select(Notification, _IS_READ.label("is_read"), _READ_AT.label("read_at")), current_user)
    if unread_only:
        q = q.where(_IS_READ.is_(False))
    if type:
        q = q.where(Notification.type == type)

    unread_count = await db.scalar(_visible(select(func.count()), current_user).where(_IS_READ.is_(False))) or 0
    total_count = await db.scalar(_visible(select(func.count()), current_user)) or 0
    rows = (await db.execute(q.order_by(Notification.created_at.desc()).limit(limit))).all()

    return {
        "unread_count": unread_count,
        "total_count": total_count,
        "items": [
            {
                "id": str(n.id),
                "type": n.type,
                "severity": n.severity,
                "title": n.title,
                "body": n.body,
                "title_en": n.title_en,
                "body_en": n.body_en,
                "link": n.link,
                "data": n.data_json or {},
                "is_read": bool(is_read),
                "read_at": read_at.isoformat() if read_at else None,
                "created_at": n.created_at.isoformat() if n.created_at else None,
            }
            for n, is_read, read_at in rows
        ],
    }


@router.post("/{notification_id}/read")
async def mark_notification_read(
    notification_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Mark one of one's notifications, or a shared one for oneself only, as read. Another user's,
    or a shared one this user removed, is a 404."""
    n = await _one(db, current_user, notification_id)
    now = datetime.now(UTC)
    if n.user_id is None:
        await _set_state(db, current_user, n.id, read_at=now)
    elif not n.is_read:
        n.is_read, n.read_at = True, now
    await db.commit()
    return {"ok": True, "detail": "تم تحديد الإشعار كمقروء"}


@router.post("/read-all")
async def mark_all_notifications_read(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Mark everything unread in this user's list as read, for this user only."""
    now = datetime.now(UTC)
    own = await db.execute(
        update(Notification)
        .where(Notification.tenant_id == current_user.tenant_id, Notification.user_id == current_user.id,
               Notification.is_read.is_(False))
        .values(is_read=True, read_at=now)
    )
    unread_shared = _visible(select(
        literal(current_user.tenant_id, PG_UUID(as_uuid=True)), Notification.id,
        literal(current_user.id, PG_UUID(as_uuid=True)), literal(now, DateTime(timezone=True)),
    ), current_user).where(_SHARED, _IS_READ.is_(False))
    stmt = pg_insert(NotificationUserState).from_select(["tenant_id", "notification_id", "user_id", "read_at"],
                                                         unread_shared)
    table = NotificationUserState.__table__
    shared = await db.execute(stmt.on_conflict_do_update(
        index_elements=[table.c.notification_id, table.c.user_id],
        set_={"read_at": func.coalesce(table.c.read_at, stmt.excluded.read_at)}))
    await db.commit()
    return {"ok": True, "marked_count": own.rowcount + shared.rowcount, "detail": "تم تحديد جميع الإشعارات كمقروءة"}


@router.delete("/{notification_id}")
async def delete_notification(
    notification_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete one of one's notifications, or remove a shared one from one's own list (the others
    still see it). Another user's, or one already removed, is a 404."""
    n = await _one(db, current_user, notification_id)
    if n.user_id is None:
        await _set_state(db, current_user, n.id, hidden_at=datetime.now(UTC))
    else:
        await db.delete(n)
    await db.commit()
    return {"ok": True, "detail": "تم حذف الإشعار"}


@router.delete("/{notification_id}/everyone")
async def delete_shared_notification(
    notification_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_perm("settings")),
):
    """Remove a shared notification for the whole workspace. `settings`, as for sending one by hand
    (POST /notifications/create). One's own notifications are deleted by their owner."""
    res = await db.execute(delete(Notification).where(
        Notification.id == notification_id, Notification.tenant_id == current_user.tenant_id, _SHARED))
    await db.commit()
    if res.rowcount == 0:
        raise HTTPException(status_code=404, detail="الإشعار غير موجود")
    return {"ok": True, "detail": "تم حذف الإشعار للجميع"}


@router.post("/create")
async def create_in_app_notification(
    payload: CreateInAppNotificationIn,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_perm("settings")),
):
    """Send an in-app notification by hand (title, text and a link) to one user or everyone. It
    needs `settings`: with a sign-in alone anyone could send colleagues a notice with any link."""
    notif = add_notification(
        db,
        tenant_id=current_user.tenant_id,
        user_id=payload.user_id,
        type=payload.type,
        severity=payload.severity,
        title=(payload.title, payload.title_en),
        body=(payload.body, payload.body_en),
        link=payload.link,
        data=payload.data_json,
    )
    await db.commit()
    return {"ok": True, "id": str(notif.id), "detail": "تم إرسال التنبيه"}


@router.post("/generate-system-alerts")
async def generate_system_alerts(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Intelligent system scanner:
    1. Low stock products alert.
    2. Pending web storefront orders.
    3. Subscription trial expiry reminder.
    Prevents noisy duplicates by checking recent identical alerts in the last 24h.
    """
    now = datetime.now(UTC)
    cutoff = now - timedelta(hours=20)
    generated_count = 0

    # 1. Low stock, by the one rule (inventory/services/stock.LOW_STOCK), unless the workspace switched
    # reorder alerts off (inventory setting `enable_reorder_alerts`, INV-10).
    from app.activities.general.modules.inventory.services.stock import (
        count_low_stock,
        low_stock_products,
        reorder_alerts_enabled,
    )

    low_stock_prods = await low_stock_products(db, 3) if await reorder_alerts_enabled(db) else []

    if low_stock_prods:
        # Check if already notified recently
        existing_stmt = select(Notification).where(
            Notification.tenant_id == current_user.tenant_id,
            Notification.type == "low_stock",
            Notification.created_at >= cutoff,
        )
        if not (await db.execute(existing_stmt.limit(1))).scalars().first():
            low_count = await count_low_stock(db)
            sample_names = "، ".join([str(p.name) for p in low_stock_prods])
            sample_en = ", ".join([str(p.name_en or p.name) for p in low_stock_prods])
            add_notification(
                db,
                tenant_id=current_user.tenant_id,
                type="low_stock",
                severity="warning",
                title=("تنبيه: أصناف قاربت على النفاد بالمستودع", "Products running low in stock"),
                body=(f"يوجد {low_count} منتجات وصلت لحد إعادة الطلب أو نفدت، ومنها: ({sample_names}). يُرجى إصدار أمر شراء.",
                      f"{count(low_count, 'product')} reached their reorder point or ran out, including: ({sample_en}). "
                      "Please raise a purchase order."),
                link="/inventory",
                data={"count": low_count},
            )
            generated_count += 1

    # 2. Storefront pending orders
    try:
        from app.activities.general.modules.storefront.models import StorefrontOrder
        pending_stmt = select(func.count(StorefrontOrder.id)).where(
            StorefrontOrder.tenant_id == current_user.tenant_id,
            StorefrontOrder.status == "pending",
        )
        pending_orders_count = (await db.execute(pending_stmt)).scalar() or 0
        if pending_orders_count > 0:
            existing_order_notif = select(Notification).where(
                Notification.tenant_id == current_user.tenant_id,
                Notification.type == "storefront_order",
                Notification.created_at >= cutoff,
            )
            if not (await db.execute(existing_order_notif.limit(1))).scalars().first():
                add_notification(
                    db,
                    tenant_id=current_user.tenant_id,
                    type="storefront_order",
                    severity="info",
                    title=("طلبات متجر إلكتروني بانتظار التأكيد", "Online shop orders waiting for confirmation"),
                    body=(f"لديك {pending_orders_count} طلبات واردة من المتجر الإلكتروني بانتظار موافقة التجهيز والشحن.",
                          f"You have {count(pending_orders_count, 'online shop order')} waiting to be approved for "
                          "preparing and shipping."),
                    link="/storefront",
                    data={"pending_count": pending_orders_count},
                )
                generated_count += 1
    except Exception as e:
        logger.debug(f"Storefront check skipped: {e}")

    # 3. Tenant subscription / trial check
    tenant = await db.get(Tenant, current_user.tenant_id)
    paid_end = tenant.paid_until if tenant and tenant.plan != "trial" else None
    if paid_end:
        if paid_end.tzinfo is None:
            paid_end = paid_end.replace(tzinfo=UTC)
        left = (paid_end - now).days
        if left <= 7:  # #66: a week of reminders, then read-only on the end date
            recent = select(Notification).where(
                Notification.tenant_id == current_user.tenant_id,
                Notification.type == "billing_alert",
                Notification.created_at >= cutoff,
            )
            if not (await db.execute(recent)).scalars().first():
                add_notification(
                    db,
                    tenant_id=current_user.tenant_id,
                    type="billing_alert",
                    severity="warning" if left > 0 else "error",
                    title=("اقتراب انتهاء فترة الاشتراك" if left > 0 else "انتهت فترة الاشتراك",
                           "Your subscription ends soon" if left > 0 else "Your subscription has ended"),
                    body=(f"تنتهي فترة اشتراك «{tenant.name}» خلال {max(0, left)} أيام، وبعدها تصبح مساحة العمل للقراءة فقط. جدّد من لوحة المالك."
                          if left > 0 else f"انتهت فترة اشتراك «{tenant.name}»: مساحة العمل للقراءة فقط وبياناتك محفوظة. جدّد من لوحة المالك.",
                          f"The subscription of “{tenant.name}” ends in {count(max(0, left), 'day')}; after that the workspace "
                          "becomes read-only. Renew it from the owner portal." if left > 0 else
                          f"The subscription of “{tenant.name}” has ended: the workspace is read-only and your data is kept. "
                          "Renew it from the owner portal."),
                    link="/pricing",
                    data={"remaining_days": left},
                )
                generated_count += 1
    if tenant and tenant.plan == "trial" and tenant.trial_ends_at:
        trial_end = tenant.trial_ends_at
        if trial_end.tzinfo is None:
            trial_end = trial_end.replace(tzinfo=UTC)
        remaining_days = (trial_end - now).days
        if remaining_days <= 5:
            existing_trial_notif = select(Notification).where(
                Notification.tenant_id == current_user.tenant_id,
                Notification.type == "billing_alert",
                Notification.created_at >= cutoff,
            )
            if not (await db.execute(existing_trial_notif.limit(1))).scalars().first():
                add_notification(
                    db,
                    tenant_id=current_user.tenant_id,
                    type="billing_alert",
                    severity="warning" if remaining_days > 0 else "error",
                    title=("تنبيه: اقتراب انتهاء الفترة التجريبية لمساحة العمل", "Your free trial ends soon"),
                    body=(f"متبقي {max(0, remaining_days)} أيام على انتهاء التجربة المجانية لمساحة عملك «{tenant.name}». قم بترقية باقتك للاستمرار دون انقطاع.",
                          f"{count(max(0, remaining_days), 'day')} left in the free trial of “{tenant.name}”. "
                          "Upgrade your plan to carry on without a break."),
                    link="/pricing",
                    data={"remaining_days": remaining_days},
                )
                generated_count += 1

    # 4. The month's invoices against the plan's, for those who run the workspace (never a refusal).
    from app.platform.billing.services.invoice_notice import tell_invoice_limit

    if tenant and await tell_invoice_limit(db, tenant.id):
        generated_count += 1

    await db.commit()

    # Recalculate unread count
    unread_stmt = select(func.count(Notification.id)).where(
        Notification.tenant_id == current_user.tenant_id,
        Notification.is_read.is_(False),
    )
    unread_count = (await db.execute(unread_stmt)).scalar() or 0

    return {
        "ok": True,
        "generated_count": generated_count,
        "unread_count": unread_count,
        "message": f"تم توليد {generated_count} تنبيهات نظام جديدة" if generated_count > 0 else "لا توجد تنبيهات جديدة",
    }


# =========================================================================
# 2. Push Notification Infrastructure (Device Tokens & FCM)
# =========================================================================

@router.post("/register")
async def register_token(
    data: RegisterTokenRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Register a device token for push notifications."""
    existing = (
        await db.execute(
            select(DeviceToken).where(
                DeviceToken.user_id == current_user.id,
                DeviceToken.token == data.token,
            )
        )
    ).scalar_one_or_none()

    if existing:
        existing.is_active = True
        existing.platform = data.platform
        existing.device_name = data.device_name
    else:
        db.add(
            DeviceToken(
                user_id=current_user.id,
                token=data.token,
                platform=data.platform,
                device_name=data.device_name,
            )
        )
    await db.commit()
    return {"detail": "Token registered"}


@router.post("/unregister")
async def unregister_token(
    token: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Deactivate a device token."""
    await db.execute(
        update(DeviceToken)
        .where(
            DeviceToken.user_id == current_user.id,
            DeviceToken.token == token,
        )
        .values(is_active=False)
    )
    await db.commit()
    return {"detail": "Token unregistered"}


@router.post("/send")
async def send_notification(
    data: SendNotificationRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_perm("admin")),
):
    """Send a push notification to a specific user (admin only)."""
    app = _get_firebase_app()
    if not app:
        raise HTTPException(503, "Push notifications not configured (FIREBASE_CREDENTIALS missing)")

    from firebase_admin import messaging

    tokens = (
        await db.execute(
            select(DeviceToken.token).where(
                DeviceToken.user_id == data.user_id,
                DeviceToken.is_active.is_(True),
            )
        )
    ).scalars().all()

    if not tokens:
        return {"detail": "No active devices", "sent": 0}

    message = messaging.MulticastMessage(
        notification=messaging.Notification(title=data.title, body=data.body),
        data=data.data or {},
        tokens=list(tokens),
    )

    try:
        response = messaging.send_each_for_multicast(message)
        return {"detail": "Sent", "success": response.success_count, "failed": response.failure_count}
    except Exception as e:
        logger.error(f"FCM send error: {e}")
        raise HTTPException(500, f"Failed to send: {e}") from e


@router.get("/tokens")
async def list_tokens(
    user_id: uuid.UUID | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_perm("admin")),
):
    """List registered device tokens (admin only)."""
    q = select(DeviceToken)
    if user_id:
        q = q.where(DeviceToken.user_id == user_id)
    tokens = (await db.execute(q.order_by(DeviceToken.created_at.desc()).limit(100))).scalars().all()
    return [
        {
            "id": str(t.id),
            "user_id": str(t.user_id),
            "platform": t.platform,
            "device_name": t.device_name,
            "is_active": t.is_active,
            "created_at": t.created_at.isoformat(),
        }
        for t in tokens
    ]
