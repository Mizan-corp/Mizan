"""Employees and attendance: create, update, stop, manual attendance, each audited (HR-14).
Callers commit."""
import uuid
from datetime import UTC, date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.hr.services import employee_branches
from app.activities.general.modules.hr.services.audit import audit, changes
from app.activities.general.modules.hr.services.payroll import ensure_month_open, month_of, month_range
from app.core.exceptions import Refusal
from app.platform.tenancy import clock
from app.platform.tenancy.context import bound_tenant_id

EMPLOYEE_FIELDS = ("name", "user_id", "position", "monthly_salary", "shift_schedule", "shift_id", "hire_date",
                   "left_on", "is_active", "ignore_lateness", "max_lateness_before_overtime_cancellation")
DUPLICATE_CODE = "كود الموظف مستخدم لموظف آخر"


async def _require_employee(db: AsyncSession, employee_id) -> dict:
    row = (await db.execute(text("SELECT * FROM hr_employees WHERE id = :id FOR UPDATE"), {"id": employee_id})).mappings().first()
    if not row:
        raise HTTPException(404, employee_branches.NOT_FOUND)
    return dict(row)


async def _code_taken(db: AsyncSession, code: str | None, except_id=None) -> bool:
    if not code:
        return False
    return (await db.execute(text("SELECT 1 FROM hr_employees WHERE tenant_id = :tid AND emp_code = :c AND id IS DISTINCT FROM :id"),
                             {"tid": bound_tenant_id(), "c": code, "id": except_id})).first() is not None


async def _check_shift(db: AsyncSession, shift_id: str | None) -> None:
    """A shift chosen for an employee is one of the workspace's (404 otherwise)."""
    if shift_id and not await db.scalar(text("SELECT 1 FROM hr_shifts WHERE id = :id"), {"id": shift_id}):
        raise HTTPException(404, "الوردية غير موجودة")


async def _check_account(db: AsyncSession, user_id, except_id=None) -> None:
    """The Mizan account linked to an employee is one of the workspace's, and no other working employee's."""
    if not user_id:
        return
    if not await db.scalar(text("SELECT 1 FROM users WHERE tenant_id = :t AND id = :u"), {"t": bound_tenant_id(), "u": user_id}):
        raise Refusal(404, "الحساب ده مابقاش موجود", "This account is no longer there", field="user_id")
    other = await db.scalar(text("SELECT name FROM hr_employees WHERE tenant_id = :t AND user_id = :u AND is_active AND id IS DISTINCT FROM :id"),
                            {"t": bound_tenant_id(), "u": user_id, "id": except_id})
    if other:
        raise Refusal(409, f"الحساب ده متسجّل للموظف «{other}»", f"This account is already linked to “{other}”", field="user_id")


async def counts_from(db: AsyncSession) -> date:
    """From which day the shifts of an account linked today count (shortages.py): the first of last month, or of this one
    when last month's payroll is approved."""
    this = clock.today().replace(day=1)
    last = (this - timedelta(days=1)).replace(day=1)
    approved = await db.scalar(text("SELECT 1 FROM hr_payroll_periods WHERE tenant_id = :t AND month = :m AND status IN ('approved', 'paid')"),
                               {"t": bound_tenant_id(), "m": f"{last:%Y-%m}"})
    return this if approved else last


async def accounts(db: AsyncSession) -> dict:
    """The shop's Mizan accounts that can sign in or are linked to an employee, each with the working one it is linked to."""
    rows = (await db.execute(text("""
        SELECT u.id, u.full_name AS name, u.username, u.is_active AS active, e.id AS employee_id FROM users u
          LEFT JOIN hr_employees e ON e.tenant_id = :t AND e.user_id = u.id AND e.is_active
         WHERE u.tenant_id = :t AND (u.is_active OR EXISTS (SELECT 1 FROM hr_employees x WHERE x.tenant_id = :t AND x.user_id = u.id))
         ORDER BY u.full_name, u.id"""), {"t": bound_tenant_id()})).mappings().all()
    return {"items": rows, "counts_from": await counts_from(db), "branches": await employee_branches.choices(db)}


def _last_day(before: dict, values: dict) -> date | None:
    """The last day worked once `values` are saved: none for whoever is active; for whoever is being stopped,
    the day sent, or today. Not before the job started, nor after this month (a mistyped year would keep
    paying someone who left)."""
    sent, today = values.get("left_on"), clock.now().date()
    if values.get("is_active", before["is_active"]):
        if sent:
            raise HTTPException(422, "آخر يوم شغل بيتكتب للموظف الموقوف بس")
        return None
    if not before["is_active"] and "left_on" not in values:
        return before["left_on"]
    if not before["is_active"] and not sent:
        raise HTTPException(422, "اكتب آخر يوم شغل")
    last = sent or today
    hired = values.get("hire_date", before["hire_date"])
    if hired and last < hired:
        raise HTTPException(422, "آخر يوم شغل قبل تاريخ التعيين")
    if last >= month_range(month_of(today))[1]:
        raise HTTPException(422, "آخر يوم شغل مايزيدش عن آخر الشهر ده")
    return last


async def create_employee(db: AsyncSession, values: dict, user=None) -> dict:
    """A new employee; a code another employee of the workspace has is a 409. Audited."""
    await _check_shift(db, values.get("shift_id"))
    await _check_account(db, values.get("user_id"))
    code = (values.get("emp_code") or "").strip() or None
    if await _code_taken(db, code):
        raise HTTPException(409, DUPLICATE_CODE)
    row = (await db.execute(text("""
        INSERT INTO hr_employees (emp_code, user_id, drawer_from, name, position, monthly_salary, shift_schedule, shift_id, hire_date,
                                  ignore_lateness, max_lateness_before_overtime_cancellation)
        VALUES (:code, :uid, :from, :name, :pos, :sal, :shift, :shift_id, :hire, :ignore, :max_late) RETURNING *
    """), {"code": code, "uid": values.get("user_id"), "from": await counts_from(db) if values.get("user_id") else None, "name": values["name"], "pos": values.get("position") or "",
           "sal": values.get("monthly_salary") or 0, "shift": values.get("shift_schedule") or "",
           "shift_id": values.get("shift_id"), "hire": values.get("hire_date"),
           "ignore": bool(values.get("ignore_lateness")),
           "max_late": values.get("max_lateness_before_overtime_cancellation")})).mappings().one()
    row = dict(row)
    moved = await employee_branches.move(db, row["id"], values.get("branch_id"), None, user)
    await audit(db, "create", "employee", row["id"], getattr(user, "id", None), "إضافة موظف",
                {**{k: row.get(k) for k in ("emp_code", "name", "position", "monthly_salary", "shift_id", "hire_date")},
                 **({"branch": moved["branch"]["to"]} if moved else {})})
    return row


async def update_employee(db: AsyncSession, employee_id: uuid.UUID, values: dict, user) -> bool:
    """Apply the sent fields. The fields that changed are recorded in the HR audit log (before →
    after); stopping or bringing back the employee is logged as stop / start. False if nothing
    was sent."""
    sent, values = values, {k: v for k, v in values.items() if k in EMPLOYEE_FIELDS}
    if not values and "branch_id" not in sent:
        return False
    before = await _require_employee(db, employee_id)
    await _check_shift(db, values.get("shift_id"))
    if values.get("is_active", before["is_active"]) and {"user_id", "is_active"} & set(values):
        await _check_account(db, values.get("user_id", before["user_id"]), employee_id)
    if "user_id" in values and values["user_id"] != before["user_id"]:
        values["drawer_from"] = await counts_from(db) if values["user_id"] else None
    if "name" in values and not values["name"]:
        values.pop("name")
    if {"is_active", "left_on", "hire_date"} & set(values):
        values["left_on"] = _last_day(before, values)
    if values:
        sets = ", ".join(f"{k} = :p_{k}" for k in values)
        await db.execute(text(f"UPDATE hr_employees SET {sets} WHERE id = :id"), {"id": employee_id, **{f"p_{k}": v for k, v in values.items()}})
    changed = changes(before, values)
    if "branch_id" in sent:
        changed |= await employee_branches.move(db, employee_id, sent["branch_id"], sent.get("branch_from"), user) or {}
    if changed:
        if "is_active" in changed:
            action, reason = ("start", "إعادة تشغيل الموظف") if values["is_active"] else ("stop", "إيقاف الموظف")
        else:
            action, reason = "update", "تعديل الراتب" if "monthly_salary" in changed else "تعديل بيانات الموظف"
        await audit(db, action, "employee", employee_id, getattr(user, "id", None), reason, changed)
    return True


async def stop_employee(db: AsyncSession, employee_id: uuid.UUID, user, last_day: date | None = None) -> None:
    """Stop an employee (never deleted: their history stays), whose last day worked was `last_day`, today when not
    given; audited. For someone stopped already it corrects that day. 404 if not in the workspace."""
    await update_employee(db, employee_id, {"is_active": False, **({"left_on": last_day} if last_day else {})}, user)


def _at(value, work_date: date) -> datetime | None:
    """A time typed by hand ("08:30" or a datetime) on the given day: the wall-clock time marked
    UTC, as the payroll engine reads attendance (it drops the zone)."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=UTC)
    s = str(value).strip()
    for fmt in ("%H:%M:%S", "%H:%M"):
        try:
            return datetime.combine(work_date, datetime.strptime(s, fmt).time(), tzinfo=UTC)
        except ValueError:
            continue
    raise HTTPException(400, f"وقت غير صالح: {s[:16]}")


async def save_attendance(db: AsyncSession, employee_id, work_date: date, check_in, check_out, status: str,
                          notes: str | None, user=None, *, edit_reason: str | None = None,
                          excuse_no_late: bool = False, excuse_no_early: bool = False,
                          excuse_allow_overtime: bool = False, shift_override: str | None = None) -> uuid.UUID:
    """Manual attendance for one employee and day (replaces that day). Refused when the month's
    payroll is approved or paid, and to whoever may not write that day (employee_branches.must_record).
    The day is marked edited, by whom and why, so a later CSV import keeps it."""
    await ensure_month_open(db, month_of(work_date), "الحضور")
    await employee_branches.must_record(db, user, await _require_employee(db, employee_id), work_date)
    ci, co = _at(check_in, work_date), _at(check_out, work_date)
    if ci and co and co <= ci:
        co += timedelta(days=1)  # a night shift ends the next morning
    before = (await db.execute(text(
        "SELECT check_in, check_out, status, notes, shift_override FROM hr_attendance "
        "WHERE tenant_id = :tid AND employee_id = :eid AND work_date = :dt FOR UPDATE"),
        {"tid": bound_tenant_id(), "eid": employee_id, "dt": work_date})).mappings().first()
    after = {"check_in": ci, "check_out": co, "status": status, "notes": notes or "", "shift_override": shift_override}
    att_id = (await db.execute(text("""
        INSERT INTO hr_attendance (employee_id, work_date, check_in, check_out, status, notes, edited, edited_by,
                                   edit_reason, excuse_no_late, excuse_no_early, excuse_allow_overtime, shift_override)
        VALUES (:eid, :dt, :ci, :co, :st, :notes, TRUE, :by, :reason, :nl, :ne, :ot, :so)
        ON CONFLICT (employee_id, work_date) DO UPDATE
        SET check_in = EXCLUDED.check_in, check_out = EXCLUDED.check_out, status = EXCLUDED.status,
            notes = EXCLUDED.notes, edited = TRUE, edited_by = EXCLUDED.edited_by, edit_reason = EXCLUDED.edit_reason,
            excuse_no_late = EXCLUDED.excuse_no_late, excuse_no_early = EXCLUDED.excuse_no_early,
            excuse_allow_overtime = EXCLUDED.excuse_allow_overtime, shift_override = EXCLUDED.shift_override,
            updated_at = now()
        RETURNING id
    """), {"eid": employee_id, "dt": work_date, "ci": ci, "co": co, "st": status, "notes": notes or "",
           "by": str(user.id) if user is not None else None, "reason": edit_reason or "تعديل يدوي",
           "nl": excuse_no_late, "ne": excuse_no_early, "ot": excuse_allow_overtime,
           "so": shift_override})).scalar_one()
    await audit(db, "update" if before else "create", "attendance", employee_id, getattr(user, "id", None),
                edit_reason or "تعديل يدوي",
                {"date": work_date, **(changes(dict(before), after) if before else after)})
    return att_id
