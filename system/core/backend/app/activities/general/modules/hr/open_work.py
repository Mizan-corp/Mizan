"""What isn't finished in HR, for whoever turns it off (framework/shape.py): advances nobody has paid back, and a month whose
salaries are calculated and not approved."""
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.hr.services.full_salary import MONTHS
from app.activities.general.modules.hr.services.attendance_feature import MONTHS_EN
from app.activities.general.modules.hr.services.payroll import BONUS_TYPES, DEDUCTION_TYPES, EDITABLE_STATUSES
from app.framework.settings import counted
from app.platform.tenancy import clock
from app.platform.tenancy.context import bound_tenant_id


async def open_work(db: AsyncSession) -> list[dict]:
    owed = await db.scalar(text("""
        SELECT count(*) FROM hr_advances WHERE tenant_id = :t AND status <> 'cancelled' AND (record_type = ANY(:monthly)) IS NOT TRUE
           AND collected_in_period_id IS NULL AND settled_in_period_id IS NULL"""), {"t": bound_tenant_id(), "monthly": [*BONUS_TYPES, *DEDUCTION_TYPES]})
    months = (await db.execute(text("""
        SELECT p.month FROM hr_payroll_periods p WHERE p.tenant_id = :t AND p.status = ANY(:open)
           AND EXISTS (SELECT 1 FROM hr_payroll_entries e WHERE e.tenant_id = :t AND e.period_id = p.id) ORDER BY p.month"""),
                               {"t": bound_tenant_id(), "open": list(EDITABLE_STATUSES)})).scalars().all()
    year = {m: "" if m[:4] == str(clock.today().year) else f" {m[:4]}" for m in months}
    out = [{"text": f"مرتبات {MONTHS[int(m[5:]) - 1]}{year[m]} اتحسبت ولسه ما اتعتمدتش",
            "text_en": f"The salaries of {MONTHS_EN[int(m[5:]) - 1]}{year[m]} are calculated and not approved",
            "to": "/hr/payroll", "open": "افتح المرتبات", "open_en": "Open payroll"} for m in months]
    if owed:
        out.append({"text": f"{counted(owed, 'سلفة واحدة', 'سلفتين', 'سلف', 'سلفة')} لسه ما رجعتش",
                    "text_en": "One advance isn't paid back" if owed == 1 else f"{owed} advances aren't paid back",
                    "to": "/hr?tab=advances", "open": "افتح السلف", "open_en": "Open advances"})
    return out
