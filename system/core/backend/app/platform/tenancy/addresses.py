"""The addresses a workspace has had (`workspace_addresses`, v199).

A workspace's URL name is its address: its staff's (<slug>.allmizan.live) and its site's
(<slug>-c.allmizan.live). When it changes, the old one leads to the new one and is never another
workspace's. The table holds every name, current and old, once: its primary key settles two people
asking for the same one. A trigger on `tenants` writes it, so whatever sets a slug is covered.
A row without a workspace is a name kept after its workspace was deleted."""
from __future__ import annotations

import uuid

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.tenancy.models import Tenant, WorkspaceAddress


async def _row(db: AsyncSession, slug: str):
    """The name's row, whoever's it is (`workspace_address` in v199 sees past RLS for this one read)."""
    return (await db.execute(text("SELECT slug, tenant_id FROM workspace_address(:s)"), {"s": slug})).first()


async def is_taken(db: AsyncSession, slug: str, by_other_than: uuid.UUID | None = None) -> bool:
    """Whether a workspace has, or had, this name. One may go back to a name of its own."""
    row = await _row(db, slug)
    return row is not None and (by_other_than is None or row.tenant_id != by_other_than)


async def moved_workspace(db: AsyncSession, old: str) -> Tenant | None:
    """The workspace that had the name `old` and has another now."""
    row = await _row(db, old)
    if row is None or row.tenant_id is None:
        return None
    return await db.scalar(select(Tenant).where(Tenant.id == row.tenant_id, Tenant.slug != old))


async def delete_workspace(db: AsyncSession, tenant: Tenant) -> None:
    """Delete a workspace; the caller commits. Its names are free again when it never paid and its site
    never took an order. Otherwise nobody gets them: people may still come looking for that shop."""
    from app.platform.billing.models import BillingInvoice

    # Platform work across the workspace's tables: until the caller's commit, not held to one tenant.
    await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
    paid = select(BillingInvoice.id).where(BillingInvoice.tenant_id == tenant.id, BillingInvoice.status == "paid")
    if (tenant.plan != "trial" or await db.scalar(paid.limit(1))
            or await db.scalar(text("SELECT 1 FROM storefront_orders WHERE tenant_id = :t LIMIT 1"), {"t": tenant.id})):
        await db.execute(update(WorkspaceAddress).where(WorkspaceAddress.tenant_id == tenant.id).values(tenant_id=None))
    await db.delete(tenant)
