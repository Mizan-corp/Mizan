"""The name on a shop's documents."""
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.tenancy.context import bound_tenant_id


async def shop_name(db: AsyncSession, typed: str | None) -> str:
    """The name typed in the settings (`store_name`), else the workspace's own; never Mizan's."""
    return (typed or "").strip() or await db.scalar(
        text("SELECT name FROM tenants WHERE id = :tid"), {"tid": bound_tenant_id()}) or ""
