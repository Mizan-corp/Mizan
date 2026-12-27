"""The one way Mizan writes a notification: its title and body in Arabic and in English (E1-06b).

The ERP shows a notification in the screen's language: `title_en` / `body_en` on an English screen
when it has them, else the Arabic as written (the rows from before v170 have only their Arabic).
Every place that notifies calls `add_notification` with each text as an (Arabic, English) pair;
tests/test_notification_english.py holds them to it. The English carries the shop's data as the shop
wrote it (a customer's name, a product with no English name).
"""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.notifications.models.notification import Notification

Words = tuple[str, str | None]


def add_notification(db: AsyncSession, *, tenant_id: uuid.UUID, title: Words, body: Words, type: str = "system",
                     severity: str = "info", link: str | None = None, data: dict | None = None,
                     user_id: uuid.UUID | None = None) -> Notification:
    """Add a notification to `db`; the caller commits. Without `user_id` it is the whole workspace's."""
    (title_ar, title_en), (body_ar, body_en) = title, body
    notification = Notification(
        id=uuid.uuid4(), tenant_id=tenant_id, user_id=user_id, type=type, severity=severity,
        title=title_ar, title_en=title_en or None, body=body_ar, body_en=body_en or None,
        link=link, data_json=data, is_read=False,
    )
    db.add(notification)
    return notification


async def claim_alert(db: AsyncSession, tenant_id: uuid.UUID, type: str, within: timedelta) -> bool:
    """Whether the caller should write the workspace's alert of this type now: it got none `within`
    this long. Two requests at the same moment can't both be told yes (#556): the second waits for the
    first one's transaction, then sees its alert. A yes holds the lock until the caller commits, so
    write the alert and commit soon. When there is an alert already, the usual case, nothing is locked."""
    async def sent() -> bool:
        return await db.scalar(text(
            "SELECT 1 FROM notifications WHERE tenant_id = :t AND type = :k AND created_at >= now() - CAST(:w AS interval) LIMIT 1"),
            {"t": tenant_id, "k": type, "w": within}) is not None

    if await sent():
        return False
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"alert:{tenant_id}:{type}"})
    return not await sent()


def count(n: int, one: str, many: str | None = None) -> str:
    """"1 product", "3 products": a count in an English notification."""
    return f"{n} {one if n == 1 else many or one + 's'}"
