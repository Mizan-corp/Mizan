"""The financial categories the system names itself."""
import uuid
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.tenancy.context import bound_tenant_id

OTHER_INCOME = "إيرادات أخرى"


@dataclass(frozen=True)
class Category:
    """An expense category a module declares. The key never changes; the shop may rename it, stop it and give it an
    account of its own (without one it posts to other expenses)."""
    key: str
    name: str


async def of_module(db: AsyncSession, category: Category) -> uuid.UUID:
    """The shop's category for a module's key, made at its first use, or its own category of that name."""
    params = {"tid": bound_tenant_id(), "key": category.key, "name": category.name}
    by_key = text("SELECT id FROM financial_categories WHERE tenant_id = :tid AND key = :key")
    return (await db.scalar(by_key, params)
            or await db.scalar(text("""
                UPDATE financial_categories SET key = :key WHERE tenant_id = :tid AND key IS NULL AND id = (
                    SELECT id FROM financial_categories WHERE tenant_id = :tid AND type = 'expense' AND name = :name AND key IS NULL
                    ORDER BY created_at, id LIMIT 1)
                RETURNING id"""), params)
            or await db.scalar(text("""
                INSERT INTO financial_categories (tenant_id, name, type, key) VALUES (:tid, :name, 'expense', :key)
                ON CONFLICT (tenant_id, key) WHERE key IS NOT NULL DO NOTHING RETURNING id"""), params)
            or await db.scalar(by_key, params))


async def other_income(db: AsyncSession) -> uuid.UUID:
    """The category of money someone said is income without naming a category, made at its first use."""
    params = {"t": bound_tenant_id(), "n": OTHER_INCOME}
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext('other_income:' || :t))"), {"t": str(params["t"])})
    found = await db.scalar(text("SELECT id FROM financial_categories WHERE tenant_id = :t AND type = 'income' AND name = :n "
                                 "ORDER BY created_at LIMIT 1"), params)
    return found or await db.scalar(text("INSERT INTO financial_categories (tenant_id, name, type, color) "
                                         "VALUES (:t, :n, 'income', '#16a34a') RETURNING id"), params)
