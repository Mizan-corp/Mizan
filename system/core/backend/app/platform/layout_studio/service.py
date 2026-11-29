"""Draft and publish for activity layout overrides. Validation reuses the screen builder's
`check_layout`, so a draft can only reference real screens and widgets. Runtime reads only the
published copy (designer.my_screens passes it to framework.screens.resolve)."""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.framework import variants
from app.framework.screens import check_layout, defaults
from app.platform.permissions.roles import ROLE_LABELS

from .models import PlatformLayoutOverride

OVERRIDE_KEYS = ("home", "menu", "dashboard")


def apply_override(base: dict, override: dict | None) -> dict:
    """A published override replaces the activity's defaults for that role, key by key."""
    if not override:
        return base
    out = dict(base)
    for key in OVERRIDE_KEYS:
        if key in override:
            out[key] = override[key]
    return out


def check_activity(activity_id: str) -> None:
    if not variants.activity(activity_id):
        raise HTTPException(404, f"نشاط غير معروف: {activity_id}")


def check_role(role_code: str) -> None:
    if role_code not in ROLE_LABELS:
        raise HTTPException(404, f"دور غير معروف: {role_code}")


async def _row(db: AsyncSession, activity_id: str, role_code: str) -> PlatformLayoutOverride | None:
    return (await db.execute(select(PlatformLayoutOverride).where(
        PlatformLayoutOverride.activity_id == activity_id,
        PlatformLayoutOverride.role_code == role_code))).scalar_one_or_none()


async def published_override(db: AsyncSession, activity_id: str | None, role_code: str | None) -> dict | None:
    """What resolve() applies over the activity's file layout for this role, or None."""
    if not activity_id or not role_code:
        return None
    row = await _row(db, activity_id, role_code)
    return row.published if row else None


async def state(db: AsyncSession, activity_id: str, role_code: str) -> dict:
    """Everything the studio shows for one (activity, role): file defaults, draft, published."""
    check_activity(activity_id)
    check_role(role_code)
    row = await _row(db, activity_id, role_code)
    draft, published = (row.draft, row.published) if row else (None, None)
    base = defaults(activity_id, role_code)
    return {
        "defaults": base,
        "draft": draft,
        "published": published,
        # What people with this role see today (file + published override, before permissions).
        "effective": apply_override(base, published),
        # What publish would make live (the draft over today's effective layout).
        "preview": apply_override(apply_override(base, published), draft),
    }


async def save_draft(db: AsyncSession, activity_id: str, role_code: str, layout: dict, user_id) -> dict:
    check_activity(activity_id)
    check_role(role_code)
    cleaned = check_layout(layout)
    row = await _row(db, activity_id, role_code)
    if row is None:
        row = PlatformLayoutOverride(activity_id=activity_id, role_code=role_code)
        db.add(row)
    row.draft, row.updated_by = cleaned, user_id
    await db.flush()
    return await state(db, activity_id, role_code)


async def publish(db: AsyncSession, activity_id: str, role_code: str, user_id) -> dict:
    check_activity(activity_id)
    check_role(role_code)
    row = await _row(db, activity_id, role_code)
    if row is None or not row.draft:
        raise HTTPException(409, "لا توجد مسودة للنشر")
    row.published, row.draft, row.updated_by = row.draft, None, user_id
    await db.flush()
    return await state(db, activity_id, role_code)


async def reset(db: AsyncSession, activity_id: str, role_code: str, user_id) -> dict:
    """Drop draft and published override: the activity's file layout is in force again."""
    check_activity(activity_id)
    check_role(role_code)
    row = await _row(db, activity_id, role_code)
    if row is not None:
        row.draft, row.published, row.updated_by = None, None, user_id
        await db.flush()
    return await state(db, activity_id, role_code)
