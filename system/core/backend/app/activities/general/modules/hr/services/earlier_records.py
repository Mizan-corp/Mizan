"""Records from earlier months that the month being prepared would count: advances given after their month was
approved, or in a month the shop never ran, and deductions and bonuses recorded after their month was approved (a till
shortage, say). They are listed before the approval, and each can be left out of this month (the next one asks
again) or marked as settled outside the payroll, with a reason. Neither moves cash or posts anything; an advance
paid back in cash is cancelled instead (advances.py)."""
import json

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError
from app.activities.general.modules.hr.services import payroll
from app.activities.general.modules.hr.services.audit import audit
from app.platform.tenancy.context import bound_tenant_id

ACTIONS = {"collect": "collect", "left_out": "leave_out", "settled": "settle"}


async def listed(db: AsyncSession, period: dict | None, month: str) -> list[dict]:
    """The earlier records of whoever has a pay in the month, by name and date, each with its `kind` (advance,
    deduction, bonus) and `state`: `collect`, `left_out` or `settled`. Empty once the month is approved: its slips say
    what it counted."""
    if not period or not period.get("id") or period["status"] not in payroll.EDITABLE_STATUSES:
        return []
    left_out = period.get("left_out") or {}
    rows = (await db.execute(text("""
        SELECT a.id, a.employee_id, e.name, a.record_type, a.amount, a.date, a.note, a.settled_in_period_id, a.settled_reason
        FROM hr_advances a JOIN hr_employees e ON e.id = a.employee_id
        JOIN hr_payroll_entries pe ON pe.employee_id = a.employee_id AND pe.period_id = :p
        WHERE a.tenant_id = :tid AND pe.tenant_id = :tid AND a.shift_id IS NULL AND a.date < :start AND a.status <> 'cancelled'
          AND a.collected_in_period_id IS NULL AND ((a.record_type = ANY(:monthly)) IS NOT TRUE OR EXISTS (
              SELECT 1 FROM hr_payroll_periods own WHERE own.tenant_id = :tid
              AND own.status IN ('approved', 'paid')
              AND a.date >= to_date(own.month, 'YYYY-MM') AND a.date < to_date(own.month, 'YYYY-MM') + INTERVAL '1 month'))
          AND (a.settled_in_period_id IS NULL OR a.settled_in_period_id = :p)
        ORDER BY e.name, a.date, a.created_at, a.id
    """), {"tid": bound_tenant_id(), "p": period["id"], "start": payroll.month_range(month)[0],
           "monthly": [*payroll.BONUS_TYPES, *payroll.DEDUCTION_TYPES]})).mappings().all()
    out = []
    for r in rows:
        state = "settled" if r["settled_in_period_id"] else "left_out" if str(r["id"]) in left_out else "collect"
        out.append({"id": str(r["id"]), "employee_id": str(r["employee_id"]), "name": r["name"],
                    "kind": payroll.record_kind(r["record_type"]), "amount": str(r["amount"]),
                    "date": r["date"].isoformat(), "note": r["note"] or "", "state": state,
                    "reason": r["settled_reason"] if state == "settled" else left_out.get(str(r["id"]))})
    return out


async def decide(db: AsyncSession, month: str, advance_id, state: str, reason: str | None, user_id: str) -> None:
    """Collect, leave out or settle one of them, and calculate its employee's pay again, in one transaction."""
    period = await payroll._lock_period(db, month)
    if not period or period["status"] not in payroll.EDITABLE_STATUSES:
        raise ConflictError("الشهر ده معتمد أو اتصرف. ده بيتغير قبل الاعتماد بس.")
    row = (await db.execute(text("SELECT * FROM hr_advances WHERE tenant_id = :tid AND id = :id FOR UPDATE"),
                            {"tid": bound_tenant_id(), "id": advance_id})).mappings().first()
    if row is None:
        raise NotFoundError("السجل غير موجود")
    if str(row["id"]) not in {r["id"] for r in await listed(db, period, month)}:
        raise ConflictError("السجل ده مش من اللي مستنيين الشهر ده.")
    left_out = {k: v for k, v in (period.get("left_out") or {}).items() if k != str(row["id"])}
    if state == "left_out":
        left_out[str(row["id"])] = reason
    await db.execute(text("UPDATE hr_payroll_periods SET left_out = CAST(:l AS jsonb), updated_at = now() "
                          "WHERE tenant_id = :tid AND id = :p"),
                     {"tid": bound_tenant_id(), "l": json.dumps(left_out, ensure_ascii=False) if left_out else None, "p": period["id"]})
    settled = state == "settled"
    await db.execute(text("UPDATE hr_advances SET settled_in_period_id = :p, settled_reason = :r, updated_at = now() "
                          "WHERE tenant_id = :tid AND id = :id"),
                     {"tid": bound_tenant_id(), "p": period["id"] if settled else None, "r": reason if settled else None, "id": row["id"]})
    await audit(db, ACTIONS[state], "advance", row["employee_id"], user_id, reason or "",
                {"id": str(row["id"]), "amount": str(row["amount"]), "date": row["date"].isoformat(), "month": month})
    await payroll.calculate_payroll_month(db, month, user_id, row["employee_id"])
