"""The one way Mizan writes a notification: its title and body in Arabic and in English (E1-06b).

The ERP shows a notification in the screen's language: `title_en` / `body_en` on an English screen
when it has them, else the Arabic as written (the rows from before v170 have only their Arabic).
Every place that notifies calls `add_notification` with each text as an (Arabic, English) pair;
tests/test_notification_english.py holds them to it. The English carries the shop's data as the shop
wrote it (a customer's name, a product with no English name).

A notification without a user is read by everyone in the workspace, the cashiers too. What Mizan tells
a shop by itself goes to the people it is for: `notify_people`, by the permission that opens what it is
about (tests/test_notification_recipients.py in the ERP).
"""
from __future__ import annotations

import re
import uuid
from collections import Counter
from datetime import timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.notifications.models.notification import Notification

Words = tuple[str, str | None]
# How long the workspace isn't told the same thing again.
ALERT_AGAIN_AFTER = timedelta(hours=20)
NAMED = 4  # how many of an audience are named; the rest are counted
_DIRECTION_MARKS = re.compile("[\u200e\u200f\u202a-\u202e\u2066-\u2069]")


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


async def people(db: AsyncSession, tenant_id: uuid.UUID, *permissions: str, branch: uuid.UUID | None = None,
                 everywhere: bool | None = None) -> list[uuid.UUID]:
    """The workspace's active users who may see something: one of their roles has any of
    `permissions`, or they own the workspace. Of a `branch`'s, those who work there; of what is the whole company's
    (permissions/branches.py), those who reach every branch. `everywhere`: only who reaches every branch, or only
    who doesn't, for an alert that says each of the two something else; in a shop of one place it is the same people."""
    from app.platform.permissions.branches import COMPANY

    return list((await db.execute(text("""
        WITH shop AS (SELECT count(*) < 2 AS one_place FROM warehouses WHERE tenant_id = :t)
        SELECT u.id FROM users u CROSS JOIN shop
        WHERE u.tenant_id = :t AND u.is_active
          AND (CAST(:branch AS uuid) IS NULL OR shop.one_place OR u.all_branches OR u.owner_account_id IS NOT NULL
               OR EXISTS (SELECT 1 FROM user_warehouses uw WHERE uw.user_id = u.id AND uw.warehouse_id = :branch))
          AND (CAST(:everywhere AS boolean) IS NULL OR shop.one_place OR (u.all_branches OR u.owner_account_id IS NOT NULL) = :everywhere)
          AND (u.owner_account_id IS NOT NULL OR EXISTS (
            SELECT 1 FROM user_role_assignments a JOIN sys_roles r ON r.id = a.role_id
            WHERE a.tenant_id = :t AND a.user_id = u.id AND a.is_active
              AND (a.valid_from IS NULL OR a.valid_from <= now()) AND (a.valid_until IS NULL OR a.valid_until > now())
              AND (r.grants ?| CAST(:p AS text[]) OR ((shop.one_place OR u.all_branches) AND r.grants ?| CAST(:company AS text[])))))
    """), {"t": tenant_id, "p": sorted({*permissions} - COMPANY), "company": sorted({*permissions} & COMPANY), "branch": branch,
          "everywhere": everywhere})).scalars().all())


async def names_told(db: AsyncSession, tenant_id: uuid.UUID, audiences: set[str]) -> dict[str, dict[str, str]]:
    """Who each audience is (a permission, or `a|b`: any of them), in words for a person to read: the same people
    `people` tells, by first name unless two share it, and the first few of many."""
    found = {audience: set(await people(db, tenant_id, *audience.split("|"))) for audience in sorted(audiences)}
    everyone = (await db.execute(text("SELECT id, full_name FROM users WHERE tenant_id = :t ORDER BY owner_account_id IS NULL, full_name"),
                                 {"t": tenant_id})).all()
    first = {u.id: (u.full_name.split() or [""])[0] for u in everyone}
    shared = {name for name, n in Counter(first.values()).items() if n > 1}
    out = {}
    for audience, ids in found.items():
        names = [isolated(u.full_name if first[u.id] in shared else first[u.id]) for u in everyone if u.id in ids]
        more = len(names) - NAMED
        out[audience] = {"ar": "، ".join(names[:NAMED]) + (f" و{more} كمان" if more > 0 else ""),
                         "en": ", ".join(names[:NAMED]) + (f" and {more} more" if more > 0 else "")}
    return out


async def notify_people(db: AsyncSession, *permissions: str, tenant_id: uuid.UUID, title: Words, body: Words,
                        branch: uuid.UUID | None = None, everywhere: bool | None = None, **more) -> list[uuid.UUID]:
    """`add_notification` to each of `people`; returns them. The caller commits."""
    ids = await people(db, tenant_id, *permissions, branch=branch, everywhere=everywhere)
    for user_id in ids:
        add_notification(db, tenant_id=tenant_id, user_id=user_id, title=title, body=body, **more)
    return ids


async def claim_alert(db: AsyncSession, tenant_id: uuid.UUID, type: str, within: timedelta, branch: uuid.UUID | None = None) -> bool:
    """Whether the caller should write the workspace's alert of this type now: it got none `within`
    this long. Two requests at the same moment can't both be told yes (#556): the second waits for the
    first one's transaction, then sees its alert. A yes holds the lock until the caller commits, so
    write the alert and commit soon. When there is an alert already, the usual case, nothing is locked. `branch`: that branch's
    alert (`data["branch"]`), which is apart from the others' and the company's."""
    async def sent() -> bool:
        return await db.scalar(text(
            "SELECT 1 FROM notifications WHERE tenant_id = :t AND type = :k AND created_at >= now() - CAST(:w AS interval)"
            " AND data_json->>'branch' IS NOT DISTINCT FROM CAST(:b AS text) LIMIT 1"),
            {"t": tenant_id, "k": type, "w": within, "b": str(branch) if branch else None}) is not None

    if await sent():
        return False
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"alert:{tenant_id}:{type}" + (f":{branch}" if branch else "")})
    return not await sent()


async def told_items(db: AsyncSession, tenant_id: uuid.UUID, type: str, branch: uuid.UUID | None = None) -> set[str]:
    """The ids the workspace's alerts (or this branch's) of this type were about (`data["items"]`) in the last ALERT_AGAIN_AFTER."""
    return set((await db.execute(text("""
        SELECT DISTINCT jsonb_array_elements_text(data_json->'items') FROM notifications
        WHERE tenant_id = :t AND type = :k AND created_at >= now() - CAST(:w AS interval) AND jsonb_typeof(data_json->'items') = 'array'
          AND data_json->>'branch' IS NOT DISTINCT FROM CAST(:b AS text)
    """), {"t": tenant_id, "k": type, "w": ALERT_AGAIN_AFTER, "b": str(branch) if branch else None})).scalars())


def count(n: int, one: str, many: str | None = None) -> str:
    """"1 product", "3 products": a count in an English notification. In an Arabic one: framework/settings.counted."""
    return f"{n} {one if n == 1 else many or one + 's'}"


def isolated(value) -> str:
    """A name, an amount, a code or someone's own words inside a sentence, kept whole in its own direction
    (a bidi isolate). Without it an Arabic name in an English sentence pulls the amount after it to its
    other side: «From 377 ,أحمد EGP». Marks of direction the value brings are dropped: they'd reach outside it."""
    return f"\u2068{_DIRECTION_MARKS.sub('', str(value))}\u2069"
