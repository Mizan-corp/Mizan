"""Platform staff: Mizan's own admins, whose login is still a `users` row of some workspace.

Until they have their own table (ADR-022), whatever happens to that row happens to the admin panel's
access: it goes with its workspace, and the workspace's people could change it. These checks keep both away.
"""
from __future__ import annotations

import uuid

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.auth.models.user import User

IS_STAFF = or_(User.is_superadmin.is_(True), User.role == "superadmin")


def is_staff(user: User) -> bool:
    return bool(user.is_superadmin or user.role == "superadmin")


async def staff_in_workspace(db: AsyncSession, tenant_id: uuid.UUID) -> list[str]:
    """The usernames of the platform staff whose login lives in this workspace, active or not."""
    return list((await db.scalars(
        select(User.username).where(User.tenant_id == tenant_id, IS_STAFF).order_by(User.username))).all())
