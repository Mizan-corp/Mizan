"""The name on a shop's documents and messages."""
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.tenancy.context import bound_tenant_id


async def shop_name(db: AsyncSession, typed: str | None) -> str:
    """The name typed in the settings (`store_name`), else the workspace's own; never Mizan's."""
    return (typed or "").strip() or await db.scalar(
        text("SELECT name FROM tenants WHERE id = :tid"), {"tid": bound_tenant_id()}) or ""


async def shop_of(db: AsyncSession, lang: str) -> dict:
    """The shop as its papers and messages in `lang` name it, as the till's receipt does: its name in
    that language, else the store's (get_settings: else the workspace's own)."""
    from app.platform.printing.routes import get_settings, store_of

    settings = await get_settings(db)
    store = store_of(settings)
    return {**store, "name": str(settings.get(f"company_name_{lang}") or store["name"] or "").strip()}
