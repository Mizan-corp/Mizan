"""Who stopped working and isn't paid right in a month, where calculating it doesn't mend it, for the payroll
page to name: a wrong amount is never silent. Nothing is changed here. (A last day written after the
calculation is a change like any other: recalculation.py.)"""
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.hr.services.payroll import LOCKED_STATUSES, month_range
from app.platform.tenancy import clock
from app.platform.tenancy.context import bound_tenant_id


async def to_look_at(db: AsyncSession, month: str, period: dict, basis: str) -> list[dict]:
    """The employees stopped in `month` or after it that it needs a look at, each with why (`needs`):

    - `day`: nobody wrote their last day (stopped before it was kept), so they can't be paid by it;
    - `out`: attendance is what this shop pays by, and whoever is stopped before the month is calculated isn't in it."""
    if basis == "ask" or period["status"] in LOCKED_STATUSES:
        return []
    start, end = month_range(month)
    rows = (await db.execute(text("""
        SELECT s.id, s.name, s.left_on FROM (
            SELECT e.id, e.name, e.left_on, pe.id AS entry_id,
                   COALESCE(e.left_on, (SELECT max(a.created_at AT TIME ZONE CAST(:zone AS text))::date FROM hr_audit_log a
                                         WHERE a.tenant_id = :tid AND a.entity_type = 'employee' AND a.entity_id = e.id::text
                                           AND a.action_type = 'stop')) AS stopped
              FROM hr_employees e LEFT JOIN hr_payroll_entries pe ON pe.employee_id = e.id AND pe.period_id = :p
             WHERE e.tenant_id = :tid AND NOT e.is_active AND (e.hire_date IS NULL OR e.hire_date < :end)) s
         WHERE s.stopped >= :start
           AND CASE WHEN :whole THEN s.left_on IS NULL AND (s.entry_id IS NULL OR s.stopped < :end) ELSE s.entry_id IS NULL END
         ORDER BY s.name"""),
        {"tid": bound_tenant_id(), "p": period["id"], "start": start, "end": end, "zone": clock.TZ_NAME,
         "whole": basis == "full"})).mappings().all()
    return [{**row, "needs": "day" if basis == "full" else "out"} for row in rows]
