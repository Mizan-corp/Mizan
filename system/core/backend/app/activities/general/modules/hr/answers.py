"""What this module answers when another one asks (app/framework/questions.py)."""
import uuid
from datetime import date
from urllib.parse import urlencode

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.hr.services.shortages import would
from app.framework.events import always
from app.platform.tenancy.context import bound_tenant_id


async def file_of(db: AsyncSession, *, user_id: uuid.UUID) -> dict:
    """The employee whose account this is, for the account's page: what it says, and its link, which opens for whoever has
    `permission`. Nobody's opens the employee of the same name, to link them there."""
    row = (await db.execute(text("""
        SELECT e.id, e.name, NULLIF(e.position, '') AS position, e.user_id IS NOT NULL AS linked
          FROM hr_employees e JOIN users u ON u.id = :u AND u.tenant_id = :t
         WHERE e.tenant_id = :t AND e.is_active AND (e.user_id = u.id OR e.user_id IS NULL AND trim(e.name) = trim(u.full_name))
         ORDER BY e.user_id NULLS LAST, e.created_at LIMIT 1"""), {"t": bound_tenant_id(), "u": user_id})).first()
    linked = row is not None and row.linked
    return {"title": "ملفه في المرتبات", "title_en": "Payroll file",
            "name": row.name if linked else None, "about": row.position if linked else None,
            "none": "مش مربوط بموظف.", "none_en": "Not linked to an employee.",
            "action": "افتح الملف" if linked else "اربطه", "action_en": "Open it" if linked else "Link it",
            "to": "/hr?" + urlencode({"tab": "employees", **({"q": row.name, "employee": str(row.id), "at": "account"} if row else {})}),
            "permission": "payroll"}


async def is_salaried(db: AsyncSession, *, user_id: uuid.UUID, day: date) -> bool:
    """Whether this user was an employee with a monthly salary on `day`; never how much. Of the salary only today's is
    kept, so for a past day it is that he worked here then, and has one now."""
    return bool(await db.scalar(text("""
        SELECT EXISTS (SELECT 1 FROM hr_employees WHERE tenant_id = :t AND user_id = :u AND monthly_salary > 0
                          AND (hire_date IS NULL OR hire_date <= :d) AND (is_active OR left_on >= :d))"""),
        {"t": bound_tenant_id(), "u": user_id, "d": day}))


ANSWERS = {"person.file": file_of, "person.salaried": is_salaried, "shift.shortage_changing": always(would)}
