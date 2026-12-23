"""Whether the Simple Studio is on for a workspace (ADR-017 D6).

Two ways in, either is enough:
- the server setting SIMPLE_STUDIO_WORKSPACES: a comma list of workspace slugs, or "*" for every
  workspace, read like PAYMOB_TEST_OWNERS. Empty keeps it off everywhere;
- the workspace's own opt-in, the StoreSetting `site.simple_studio` = {"enabled": true}, which an
  owner with `site.manage` sets from the Studio (PUT /site/simple/opt-in). It lets a workspace try
  the Simple Studio on a deployment whose environment cannot be edited. Every workspace created
  from 23 Dec 2026 on gets this row at creation (`opt_in_new_workspace`), so the Simple Studio is
  on by default for new workspaces; older workspaces without the row stay as they were.
Every Simple Studio endpoint except GET /site/simple/state answers 404 while it is off, so rolling
back is turning the setting or the opt-in off: nothing it wrote needs a migration back.
"""
from __future__ import annotations

import json
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.platform.tenancy.context import current_tenant_id
from app.platform.tenancy.models import Tenant

OPT_IN_KEY = "site.simple_studio"


def flagged_workspaces() -> set[str]:
    return {x.strip().lower() for x in settings.SIMPLE_STUDIO_WORKSPACES.split(",") if x.strip()}


def workspace_flagged(slug: str | None) -> bool:
    names = flagged_workspaces()
    return "*" in names or (isinstance(slug, str) and slug.strip().lower() in names)


def opted_in(raw: str | None) -> bool:
    """The stored opt-in value: exactly {"enabled": true} turns it on; anything else is off."""
    try:
        value = json.loads(raw) if isinstance(raw, str) else None
    except ValueError:
        return False
    return isinstance(value, dict) and value.get("enabled") is True


def opt_in_new_workspace(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    """A workspace created from now on starts with the Simple Studio on: its opt-in row is
    written at creation. Workspaces created before keep whatever they had."""
    from app.platform.settings.models import StoreSetting

    db.add(StoreSetting(tenant_id=tenant_id, key=OPT_IN_KEY, value=json.dumps({"enabled": True})))


async def workspace_opted_in(db: AsyncSession, tenant_id: uuid.UUID) -> bool:
    from app.platform.settings.models import StoreSetting

    raw = await db.scalar(select(StoreSetting.value).where(
        StoreSetting.tenant_id == tenant_id, StoreSetting.key == OPT_IN_KEY))
    return opted_in(raw)


async def env_enabled(db: AsyncSession, tenant_id: uuid.UUID | None = None) -> bool:
    """The server setting alone, for the bound workspace (or `tenant_id`). No workspace means off."""
    names = flagged_workspaces()
    if not names:
        return False
    tid = tenant_id or current_tenant_id.get()
    if tid is None:
        return False
    if "*" in names:
        return True
    return workspace_flagged(await db.scalar(select(Tenant.slug).where(Tenant.id == tid)))


async def simple_studio_enabled(db: AsyncSession, tenant_id: uuid.UUID | None = None) -> bool:
    """The flag for the bound workspace (or `tenant_id`): the server setting, or the workspace's
    own opt-in. No workspace means off."""
    tid = tenant_id or current_tenant_id.get()
    if tid is None:
        return False
    if await env_enabled(db, tid):
        return True
    return await workspace_opted_in(db, tid)
