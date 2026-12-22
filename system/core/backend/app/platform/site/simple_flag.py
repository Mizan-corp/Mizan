"""Whether the Simple Studio is on for a workspace (ADR-017 D6).

One setting, SIMPLE_STUDIO_WORKSPACES: a comma list of workspace slugs, or "*" for every
workspace, read like PAYMOB_TEST_OWNERS. Empty keeps it off everywhere. Every Simple Studio
endpoint except GET /site/simple/state answers 404 while it is off, so rolling back is turning
the setting off: nothing it wrote needs a migration back.
"""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.platform.tenancy.context import current_tenant_id
from app.platform.tenancy.models import Tenant


def flagged_workspaces() -> set[str]:
    return {x.strip().lower() for x in settings.SIMPLE_STUDIO_WORKSPACES.split(",") if x.strip()}


def workspace_flagged(slug: str | None) -> bool:
    names = flagged_workspaces()
    return "*" in names or (isinstance(slug, str) and slug.strip().lower() in names)


async def simple_studio_enabled(db: AsyncSession, tenant_id: uuid.UUID | None = None) -> bool:
    """The flag for the bound workspace (or `tenant_id`). No workspace means off."""
    names = flagged_workspaces()
    if not names:
        return False
    tid = tenant_id or current_tenant_id.get()
    if tid is None:
        return False
    if "*" in names:
        return True
    return workspace_flagged(await db.scalar(select(Tenant.slug).where(Tenant.id == tid)))
