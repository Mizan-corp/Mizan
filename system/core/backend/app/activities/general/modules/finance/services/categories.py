"""The financial categories the system names itself."""
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.tenancy.context import bound_tenant_id

OTHER_INCOME = "إيرادات أخرى"


async def other_income(db: AsyncSession) -> uuid.UUID:
    """The category of money someone said is income without naming a category, made at its first use."""
    params = {"t": bound_tenant_id(), "n": OTHER_INCOME}
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext('other_income:' || :t))"), {"t": str(params["t"])})
    found = await db.scalar(text("SELECT id FROM financial_categories WHERE tenant_id = :t AND type = 'income' AND name = :n "
                                 "ORDER BY created_at LIMIT 1"), params)
    return found or await db.scalar(text("INSERT INTO financial_categories (tenant_id, name, type, color) "
                                         "VALUES (:t, :n, 'income', '#16a34a') RETURNING id"), params)
