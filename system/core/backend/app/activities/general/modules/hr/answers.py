"""What this module answers when another one asks (app/framework/questions.py)."""
import uuid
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


ANSWERS = {"person.file": file_of, "shift.shortage_changing": always(would)}
