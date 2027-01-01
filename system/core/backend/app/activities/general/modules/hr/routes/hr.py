"""HR / Payroll router. What shows or changes pay (salaries, payroll, advances, shifts, settings) needs the
`payroll` permission; approving or reopening a month needs `payroll:approve`, paying it `payroll:pay`. The days people
attended have a right of their own, `attendance`, which follows the branches and shows no pay
(services/employee_branches.py). Reports open in a browser tab with a print token."""
import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Path, Query, UploadFile
from fastapi.responses import HTMLResponse, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import get_print_user, require_open_period, require_perm
from app.framework import idempotency
from app.framework.features import must_have, require_feature
from app.platform.auth.models.user import User
from app.platform.permissions.access import can
from app.platform.permissions.branches import every_branch
from app.platform.tenancy import clock
from app.activities.general.modules.finance.services.periods import is_closed
from app.activities.general.modules.hr.schemas import (
    MONTH_PATTERN,
    AccountsOut,
    AdvanceCancel,
    AdvanceCreate,
    AttendanceChoices,
    AttendanceCreate,
    AttendanceDays,
    AttendanceImported,
    EarlierRecord,
    EarlierRecordDecided,
    EmployeeCreate,
    EmployeeUpdate,
    HRSettingsUpdate,
    PayrollCalculate,
    PayrollPay,
    PayrollUpdate,
    ShiftCreate,
    ShiftUpdate,
    ShortageDecided,
    ShortageDecision,
    TurningOut,
)
from app.activities.general.modules.hr.services import advances as advances_service
from app.activities.general.modules.hr.services import attendance_feature
from app.activities.general.modules.hr.services import employees as employees_service
from app.activities.general.modules.hr.services import attendance_file, employee_branches, full_salary, leavers
from app.activities.general.modules.hr.services import attendance as hr_attendance_service
from app.activities.general.modules.hr.services import payroll as payroll_service
from app.activities.general.modules.hr.services import payroll_engine
from app.activities.general.modules.hr.services import earlier_records, payslips, recalculation, shortages
from app.platform.tenancy.context import bound_tenant_id

router = APIRouter(prefix="/hr", tags=["hr"])

PAYROLL = "payroll"
ATTENDANCE = "attendance"
APPROVE = "payroll:approve"
PAY = "payroll:pay"
Month = Annotated[str, Query(pattern=MONTH_PATTERN, description="YYYY-MM")]
RECORDS = Depends(require_feature(attendance_feature.ATTENDANCE))  # what was recorded is still read while it is off
OptionalMonth = Annotated[str | None, Query(pattern=MONTH_PATTERN, description="YYYY-MM")]


def _rows(result) -> list[dict]:
    return [dict(r) for r in result.mappings().all()]


Page = Annotated[int, Query(ge=1, le=100000)]
PageSize = Annotated[int, Query(ge=1, le=200)]


async def _paged(db: AsyncSession, select_sql: str, from_where: str, params: dict, order: str, page: int,
                 page_size: int) -> dict:
    """{items, total, page, page_size}: one page of a list, and how many rows it has in all."""
    total = (await db.execute(text(f"SELECT COUNT(*) {from_where}"), params)).scalar_one()
    items = _rows(await db.execute(text(f"SELECT {select_sql} {from_where} ORDER BY {order} LIMIT :lim OFFSET :off"),
                                   {**params, "lim": page_size, "off": (page - 1) * page_size}))
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/audit-log")
async def get_audit_log(entity_type: Annotated[str | None, Query(max_length=32)] = None, page: Page = 1,
                        page_size: PageSize = 50, db: AsyncSession = Depends(get_db), _=Depends(require_perm(PAYROLL))):
    """The HR audit trail, newest first, paged; `entity_type`: employee, attendance, advance,
    shortage, payroll_entry, payroll_period (services/audit.py lists what is logged)."""
    params = {"tid": bound_tenant_id(), "et": entity_type}
    out = await _paged(db, """a.id, a.action_type, a.entity_type, a.entity_id, a.reason, a.details, a.created_at,
               u.full_name as performed_by_name, e.name AS employee_name""",
                       """FROM hr_audit_log a LEFT JOIN users u ON a.performed_by=u.id
                           LEFT JOIN hr_employees e ON e.tenant_id = a.tenant_id AND e.id::text = CASE
                               WHEN a.entity_type IN ('employee', 'advance', 'attendance', 'shortage') THEN a.entity_id
                               ELSE a.details->>'employee_id' END
                           WHERE a.tenant_id = :tid AND (CAST(:et AS text) IS NULL OR a.entity_type = :et)""", params, "a.created_at DESC, a.id", page, page_size)
    for d in out["items"]:
        d['created_at'] = d['created_at'].isoformat() if d['created_at'] else None
    return out


SHIFT_NOT_FOUND = "الوردية غير موجودة"


@router.get("/shifts")
async def list_shifts(db: AsyncSession = Depends(get_db), _=Depends(require_perm(PAYROLL))):
    """Every shift, the stopped ones too (they still name some employees' and days' shifts), with
    how many active employees work it."""
    return _rows(await db.execute(text("""
        SELECT s.*, (SELECT COUNT(*) FROM hr_employees e WHERE e.shift_id = s.id AND e.is_active) AS employees
        FROM hr_shifts s WHERE s.tenant_id = :tid ORDER BY s.is_active DESC, s.start_time, s.name
    """), {"tid": bound_tenant_id()}))


@router.post("/shifts", dependencies=[RECORDS])
async def create_shift(data: ShiftCreate, db: AsyncSession = Depends(get_db), _=Depends(require_perm(PAYROLL))):
    sid = str(int(uuid.uuid4().int % 10**10))
    await db.execute(text("INSERT INTO hr_shifts (id, name, start_time, end_time, description) VALUES (:id,:name,:st,:et,:desc)"),
                     {'id': sid, 'name': data.name, 'st': data.start_time, 'et': data.end_time, 'desc': data.description})
    await db.commit()
    return {'id': sid, 'name': data.name}


@router.put("/shifts/{shift_id}", dependencies=[RECORDS])
async def update_shift(shift_id: Annotated[str, Path(max_length=32)], data: ShiftUpdate, db: AsyncSession = Depends(get_db),
                       _=Depends(require_perm(PAYROLL))):
    """Change only the fields sent. The new hours count from the next calculation; an approved
    month keeps what it was approved with."""
    changes = {k: v for k, v in data.model_dump(exclude_unset=True).items() if v is not None}
    row = (await db.execute(text("SELECT * FROM hr_shifts WHERE id = :id FOR UPDATE"), {"id": shift_id})).mappings().first()
    if row is None:
        raise HTTPException(404, SHIFT_NOT_FOUND)
    if not changes:
        return dict(row)
    sets = ", ".join(f"{k} = :{k}" for k in changes)
    row = (await db.execute(text(f"UPDATE hr_shifts SET {sets}, updated_at = now() WHERE id = :id RETURNING *"),
                            {**changes, "id": shift_id})).mappings().one()
    await db.commit()
    return dict(row)


@router.delete("/shifts/{shift_id}", status_code=204, dependencies=[RECORDS])
async def delete_shift(shift_id: Annotated[str, Path(max_length=32)], db: AsyncSession = Depends(get_db),
                       _=Depends(require_perm(PAYROLL))):
    """An unused shift is deleted; one that employees or attendance days name is stopped instead."""
    if not await db.scalar(text("SELECT 1 FROM hr_shifts WHERE id = :id FOR UPDATE"), {"id": shift_id}):
        raise HTTPException(404, SHIFT_NOT_FOUND)
    used = await db.scalar(text("""
        SELECT EXISTS (SELECT 1 FROM hr_employees WHERE tenant_id = :tid AND shift_id = :id)
            OR EXISTS (SELECT 1 FROM hr_attendance WHERE tenant_id = :tid AND shift_override = :id)
    """), {"tid": bound_tenant_id(), "id": shift_id})
    if used:
        await db.execute(text("UPDATE hr_shifts SET is_active = false, updated_at = now() WHERE id = :id"), {"id": shift_id})
    else:
        await db.execute(text("DELETE FROM hr_shifts WHERE id = :id"), {"id": shift_id})
    await db.commit()


@router.get("/settings")
async def get_hr_settings(db: AsyncSession = Depends(get_db), _=Depends(require_perm(PAYROLL))):
    """Every payroll setting, typed, with its default when never saved. A deduction rule has no default: null is no rule."""
    return await payroll_service.hr_settings(db)


@router.put("/settings")
async def update_hr_settings(data: HRSettingsUpdate, db: AsyncSession = Depends(get_db),
                             current_user: User = Depends(require_perm(PAYROLL))):
    after = await payroll_service.save_rules(db, data.settings.model_dump(exclude_unset=True), current_user)
    await db.commit()
    return after


# ── Employees ─────────────────────────────────────────────────────────────
PUBLIC_EMPLOYEE_FIELDS = ("id", "emp_code", "name", "position", "is_active")


@router.get("/employees/accounts", response_model=AccountsOut)
async def list_accounts(db: AsyncSession = Depends(get_db), _=Depends(require_perm(PAYROLL))):
    """The Mizan accounts for «حساب دخوله على البرنامج» on an employee's form: names only, for whoever can't open the staff page."""
    return await employees_service.accounts(db)


@router.get("/employees")
async def list_employees(include_inactive: bool = False, q: Annotated[str | None, Query(max_length=100)] = None,
                         no_branch: Annotated[bool, Query(description="Only the working ones in no branch")] = False,
                         page: Page = 1, page_size: PageSize = 50, db: AsyncSession = Depends(get_db),
                         current_user: User = Depends(require_perm(PAYROLL, "accounting:view", "accounting:journal"))):
    """The active employees, by name, paged (HR-13): {items, total, page, page_size}; `q` searches
    the name and code; `include_inactive`: the stopped ones too, after the active (for `payroll`). For it each has the branch they
    work in, from which day, and the one before it; `without_branch` is how many are in none (services/employee_branches.py).
    Accountants without `payroll` (who pick an employee as a journal line's party) get names only,
    without pay."""
    full = can(current_user, PAYROLL)
    where = f"""FROM hr_employees e LEFT JOIN hr_shifts s ON s.id = e.shift_id
               WHERE e.tenant_id = :tid AND (:all OR e.is_active)
                 AND (CAST(:q AS text) IS NULL OR e.name ILIKE :like OR e.emp_code ILIKE :like)
                 AND (NOT :no_branch OR e.is_active AND {employee_branches.on_day("e.id", ":today")} IS NULL)"""
    term = (q or "").strip()
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    out = await _paged(db, "e.*, s.name AS shift_name", where,
                       {"tid": bound_tenant_id(), "all": include_inactive and full, "q": term or None, "like": f"%{escaped}%",
                        "no_branch": no_branch and full, "today": clock.today()},
                       "e.is_active DESC, e.name, e.id", page, page_size)
    if not full:
        out["items"] = [{k: r.get(k) for k in PUBLIC_EMPLOYEE_FIELDS} for r in out["items"]]
        return out
    where_now = await employee_branches.now(db, [r["id"] for r in out["items"]])
    return {**out, "items": [{**r, **where_now[r["id"]]} for r in out["items"]], "without_branch": await employee_branches.without(db)}


@router.post("/employees")
async def create_employee(data: EmployeeCreate, db: AsyncSession = Depends(get_db),
                          current_user: User = Depends(require_perm(PAYROLL))):
    row = await employees_service.create_employee(db, data.model_dump(), current_user)
    await db.commit()
    return row


@router.put("/employees/{emp_id}")
async def update_employee(emp_id: uuid.UUID, data: EmployeeUpdate, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm(PAYROLL))):
    if not await employees_service.update_employee(db, emp_id, data.model_dump(exclude_unset=True), current_user):
        return {"detail": "no changes"}
    await db.commit()
    return {"detail": "updated"}


@router.delete("/employees/{emp_id}", status_code=204)
async def delete_employee(emp_id: uuid.UUID, last_day: date | None = None, db: AsyncSession = Depends(get_db),
                          current_user: User = Depends(require_perm(PAYROLL))):
    """Stop the employee (kept with their history; audited), whose last day worked was `last_day` (today when not sent)."""
    await employees_service.stop_employee(db, emp_id, current_user, last_day)
    await db.commit()


# ── Attendance ─────────────────────────────────────────────────────────────
@router.get("/attendance", response_model=AttendanceDays)
async def list_attendance(employee_id: uuid.UUID | None = None, month: OptionalMonth = None, branch: uuid.UUID | None = None,
                          page: Page = 1, page_size: PageSize = 50,
                          db: AsyncSession = Depends(get_db), user: User = Depends(require_perm(ATTENDANCE, PAYROLL))):
    """Attendance days, newest first, paged, of the branches the user reads or of `branch`: each day where the employee was then."""
    params, then = {"tid": bound_tenant_id(), "me": user.id, "limited": not every_branch(user)}, employee_branches.on_day("a.employee_id", "a.work_date")
    q = (f"FROM hr_attendance a JOIN hr_employees e ON a.employee_id=e.id LEFT JOIN warehouses w ON w.id = {then} "
         f"WHERE a.tenant_id = :tid{(await employee_branches.limits(db, user, branch)).sql(then, params)}")
    if employee_id:
        q += " AND a.employee_id=:eid"
        params['eid'] = employee_id
    if month:
        q += " AND a.work_date >= :start AND a.work_date < :end"
        params['start'], params['end'] = payroll_service.month_range(month)
    out = await _paged(db, "a.*, e.name as emp_name, w.name AS branch, (:limited AND e.user_id = :me) IS TRUE AS own", q, params, "a.work_date DESC, e.name, a.id", page, page_size)
    return {**out, "closed": bool(month) and await payroll_service.get_period_status(db, month) in payroll_service.LOCKED_STATUSES}


@router.get("/attendance/choices", response_model=AttendanceChoices)
async def attendance_choices(month: Month, branch: uuid.UUID | None = None, db: AsyncSession = Depends(get_db),
                             user: User = Depends(require_perm(ATTENDANCE))):
    """What the attendance page chooses from: who worked in the user's branches in the month, with their shift and nothing of their
    pay, and the shop's shifts for a day worked in another."""
    shifts = _rows(await db.execute(text("SELECT id, name, start_time, end_time FROM hr_shifts WHERE tenant_id = :tid AND is_active ORDER BY start_time, name"),
                                    {"tid": bound_tenant_id()}))
    return {"people": await employee_branches.people(db, user, *payroll_service.month_range(month), branch), "shifts": shifts}


@router.post("/attendance", dependencies=[RECORDS])
async def add_attendance(data: AttendanceCreate, db: AsyncSession = Depends(get_db),
                         current_user: User = Depends(require_perm(ATTENDANCE))):
    att_id = await employees_service.save_attendance(
        db, data.employee_id, data.work_date, data.check_in, data.check_out, data.status, data.notes, current_user,
        edit_reason=data.edit_reason, excuse_no_late=data.excuse_no_late, excuse_no_early=data.excuse_no_early,
        excuse_allow_overtime=data.excuse_allow_overtime, shift_override=data.shift_override)
    await db.commit()
    return {"detail": "saved", "id": str(att_id)}


@router.get("/attendance/turning", response_model=TurningOut)
async def turning_attendance(db: AsyncSession = Depends(get_db), _=Depends(require_perm(PAYROLL))):
    """What answering the other way to «المحل بيسجّل حضور؟» would do, for the page to say before it is saved."""
    records = await payroll_service.records_attendance(db, await payroll_service.load_hr_settings(db))
    then = await attendance_feature.turning(db, records)
    return {"records": records, "then": then and {"ar": then[0], "en": then[1]}}


@router.get("/attendance/sample-file", response_class=Response, dependencies=[RECORDS])
async def attendance_sample_file(_: User = Depends(require_perm(ATTENDANCE))):
    """An example of the attendance file, with every column it reads explained (attendance_file.py)."""
    return Response(attendance_file.sample(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": "attachment; filename=attendance-sample.xlsx"})


@router.post("/attendance/import-csv", response_model=AttendanceImported, dependencies=[RECORDS])
async def import_attendance_csv(
    file: UploadFile = File(...),
    lang: Annotated[str, Query(pattern="^(ar|en)$")] = "ar",
    check: Annotated[bool, Query(description="Say what the file would do, and save nothing")] = False,
    client_id: Annotated[uuid.UUID | None, Form(description="The attempt: sent again, it gets the first one's answer")] = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_perm(ATTENDANCE)),
):
    content = await file.read(hr_attendance_service.MAX_BYTES + 1)
    return await hr_attendance_service.import_attendance_csv_stream(db, content, current_user, file.filename or "", lang, check=check, attempt=client_id)


# ── Payroll ────────────────────────────────────────────────────────────────
@router.get("/payroll")
async def list_payroll(month: OptionalMonth = None, db: AsyncSession = Depends(get_db), _=Depends(require_perm(PAYROLL))):
    q = """
        SELECT pe.*, e.name as emp_name, e.position, e.ignore_lateness, p.month as period_month, p.status as period_status
        FROM hr_payroll_entries pe
        JOIN hr_payroll_periods p ON pe.period_id = p.id
        JOIN hr_employees e ON pe.employee_id = e.id
        WHERE pe.tenant_id = :tid
    """
    params = {"tid": bound_tenant_id()}
    if month:
        q += " AND p.month=:month"
        params['month'] = month
    q += " ORDER BY e.name"
    rows = _rows(await db.execute(text(q), params))
    settings = await payroll_service.load_hr_settings(db)
    return [{**r, "without_attendance": full_salary.worked(r["daily_breakdown"]),
             # Attended with no shift: what the shop's rules can't count for them. The run says so before approval.
             "not_counted": payroll_engine.not_counted(r["daily_breakdown"], settings, r["ignore_lateness"])} for r in rows]


@router.post("/payroll/calculate")
async def calculate_payroll(
    data: PayrollCalculate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_perm(PAYROLL)),
):
    """Calculate payroll for all (or one) employee using the full engine."""
    return await payroll_service.calculate_payroll_month(
        db,
        month=data.month,
        current_user_id=str(current_user.id),
        employee_id=data.employee_id,
    )


@router.get("/payroll/period")
async def get_payroll_period(month: Month, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm(PAYROLL))):
    """The month's period (read only: a month nobody calculated yet is a draft without an id); `basis`: what
    calculating it now would go by (payroll.pay_basis); `attendance_from`: the later month attendance counts from;
    `asks`: the settings to answer first (payroll.unanswered);
    `attendance_days`: the days recorded in it; `changed` and `changed_rules`: the employees something changed for
    since it was calculated, and what, and the shop's rules (recalculation.py); `earlier_records`: the advances,
    deductions and bonuses from earlier months it would count, until it is approved (earlier_records.py); `leavers`:
    who stopped working and isn't paid right in it, which calculating doesn't mend (leavers.py); `shortages`: its
    cashiers' shift shortages, until it is approved (shortages.py); `paid_nothing`: who gets nothing because of them; `month_closed`: its
    books are closed, so approving it is an expense of today, titled `expense_title`."""
    start, end = payroll_service.month_range(month)
    recorded = await db.scalar(text("SELECT count(*) FROM hr_attendance WHERE tenant_id = :tid AND work_date >= :s AND work_date < :e"),
                               {"tid": bound_tenant_id(), "s": start, "e": end})
    period = await payroll_service.get_period(db, month)
    stored = await payroll_service.load_hr_settings(db)
    basis = await payroll_service.pay_basis(db, stored, month)
    return {**period, "attendance_days": recorded, "basis": basis,
            "attendance_from": stored.get(attendance_feature.COUNTS_FROM) if basis == "full" else None, **await recalculation.changed(db, period, month),
            "earlier_records": await earlier_records.listed(db, period, month),
            "leavers": await leavers.to_look_at(db, month, period, basis),
            "shortages": await shortages.listed(db, period, month, current_user), "paid_nothing": await shortages.paid_nothing(db, period),
            "month_closed": await is_closed(db, bound_tenant_id(), start), "expense_title": payroll_service.expense_title(month),
            "asks": payroll_service.unanswered(basis, stored)}


@router.post("/payroll/period/earlier-records/{advance_id}", response_model=EarlierRecordDecided)
async def decide_earlier_record(
    advance_id: uuid.UUID,
    data: EarlierRecord,
    month: Month,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_perm(PAYROLL)),
):
    """Count a record from an earlier month in this one, leave it out of it, or mark it as settled; its
    employee's pay is calculated again."""
    await earlier_records.decide(db, month, advance_id, data.state, data.reason or None, str(current_user.id))
    return {"id": advance_id, "state": data.state}


@router.put("/payroll/period/shortages/{shift_id}", response_model=ShortageDecided)
async def decide_shortage(shift_id: uuid.UUID, month: Month, data: ShortageDecision, db: AsyncSession = Depends(get_db),
                          current_user: User = Depends(require_perm(PAYROLL))):
    """Deduct a shift's shortage from its cashier's pay of the month, part of it or none; their pay is calculated again."""
    await shortages.decide(db, month, shift_id, data.amount, data.shortage, current_user)
    return {"shift_id": shift_id, "deducted": data.amount}


@router.post("/payroll/period/submit")
async def submit_payroll_period(
    month: Month,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_perm(PAYROLL)),
):
    await payroll_service.submit_payroll_period(db, month, str(current_user.id))
    return {"detail": "submitted"}


@router.post("/payroll/period/approve")
async def approve_payroll_period(
    month: Month,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_perm(APPROVE)),
    _=Depends(require_open_period),
):
    total = await payroll_service.approve_payroll_period(db, month, str(current_user.id))
    return {"detail": "approved", "total": float(total)}


@router.post("/payroll/period/pay")
async def pay_payroll_period(
    month: Month,
    data: PayrollPay | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_perm(PAY)),
):
    """Pay the approved month from a safe (or bank account) or wallet."""
    from app.activities.general.modules.finance.services import accounts

    data = data or PayrollPay()
    await accounts.must_run(db, current_user, data.safe_id, data.wallet_id)
    total = await payroll_service.pay_payroll_period(db, month, str(current_user.id),
                                                     safe_id=data.safe_id, wallet_id=data.wallet_id)
    return {"detail": "paid", "total": total}


@router.post("/payroll/period/reopen")
async def reopen_payroll_period(
    month: Month,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_perm(APPROVE)),
    _=Depends(require_open_period),
):
    await payroll_service.reopen_payroll_period(db, month, str(current_user.id))
    return {"detail": "reopened"}


@router.get("/payroll/{payroll_id}/breakdown")
async def get_daily_breakdown(payroll_id: uuid.UUID, db: AsyncSession = Depends(get_db), _=Depends(require_perm(PAYROLL))):
    """Get daily attendance breakdown for a payroll record."""
    return await payroll_service.get_daily_breakdown(db, payroll_id)


@router.put("/payroll/{payroll_id}")
async def update_payroll(
    payroll_id: uuid.UUID,
    data: PayrollUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_perm(PAYROLL)),
):
    """Manual adjustments on a payroll entry, while its month is a draft or in review."""
    net_salary = await payroll_service.update_payroll_entry(
        db,
        payroll_id=payroll_id,
        bonus=data.bonus,
        deductions=data.deductions,
        drawer_variance=data.drawer_variance,
        notes=data.notes,
        notes_on_slip=data.notes_on_slip,
        current_user_id=current_user.id,
    )
    return {"detail": "updated", "net_salary": net_salary}


# ── Advances ───────────────────────────────────────────────────────────────
@router.get("/advances")
async def list_advances(employee_id: uuid.UUID | None = None, month: OptionalMonth = None,
                        page: Page = 1, page_size: PageSize = 50,
                        db: AsyncSession = Depends(get_db), _=Depends(require_perm(PAYROLL))):
    """Advances, deductions and bonuses, newest first, paged: {items, total, page, page_size}. One of a shift's shortage
    has that shift's day, and its time and branch where they are said, for a screen in English: the note is in Arabic. Until
    a month counted it, `due_month` is the one whose salary will."""
    q = ("FROM hr_advances a JOIN hr_employees e ON a.employee_id=e.id "
         "LEFT JOIN hr_payroll_periods p ON p.id = a.collected_in_period_id "
         "LEFT JOIN LATERAL (SELECT shift_on, shift_at, branch AS shift_branch FROM hr_shift_shortages s "
         "WHERE s.tenant_id = :tid AND s.shift_id = a.shift_id ORDER BY s.decided_at DESC LIMIT 1) sh ON true WHERE a.tenant_id = :tid")
    params = {"tid": bound_tenant_id()}
    if employee_id:
        q += " AND a.employee_id=:eid"
        params['eid'] = employee_id
    if month:
        q += " AND a.date >= :start AND a.date < :end"
        params['start'], params['end'] = payroll_service.month_range(month)
    out = await _paged(db, "a.*, e.name as emp_name, p.month AS collected_month, sh.*", q, params, "a.date DESC, a.created_at DESC, a.id", page, page_size)
    waiting = [a for a in out["items"] if a["shift_id"] and a["status"] == "active" and not a["collected_month"]]
    due = await payroll_service.due_months(db, {a["date"] for a in waiting})
    for a in waiting:
        a["due_month"] = due[a["date"]]
    return out


@router.post("/advances")
async def add_advance(data: AdvanceCreate, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm(PAYROLL)),
                      idempotency_key: str | None = Header(None, alias="Idempotency-Key")):
    """An advance (سلفة) is cash paid to the employee now, from a safe or wallet, and deducted from
    the month's salary. A deduction (خصم) or bonus (مكافأة) only changes the salary: no cash moves."""
    key = idempotency.key_of(idempotency_key, data.client_id)
    if (first := await idempotency.claim(db, "hr.advance", key, data.model_dump(exclude={"client_id"}), current_user.id)) is not None:
        return first
    result = {"detail": "saved", "id": str(await advances_service.add_record(db, data, current_user))}
    await idempotency.remember(db, "hr.advance", key, result)
    await db.commit()
    return result


@router.post("/advances/{advance_id}/cancel")
async def cancel_advance(advance_id: uuid.UUID, data: AdvanceCancel | None = None, db: AsyncSession = Depends(get_db),
                         current_user: User = Depends(require_perm(PAYROLL))):
    """Cancel an advance, deduction or bonus of a month not yet approved. An advance's cash goes
    back to its safe or wallet and its ledger entry is reversed."""
    row = await advances_service.cancel_record(db, advance_id, (data or AdvanceCancel()).reason, current_user)
    await db.commit()
    return row


# ── Reports (print token) ──────────────────────────────────────────────────
def _report_for(permission: str):
    """Reports open in a browser tab with a print token: the workspace is bound from it, and the user needs `permission`."""
    async def check(user: User = Depends(get_print_user)) -> User:
        if not can(user, permission):
            raise HTTPException(403, "Insufficient permissions")
        return user
    return check


_report_auth, _attendance_report_auth = _report_for(PAYROLL), _report_for(ATTENDANCE)


@router.get("/payroll/report/monthly")
async def payroll_monthly_report(month: Month, lang: Literal["ar", "en"] = "ar", db: AsyncSession = Depends(get_db), _=Depends(_report_auth)):
    """The month's payroll: the stored entries (the only source once the month is approved)."""
    return HTMLResponse(content=await payslips.monthly_report(db, month, lang))


@router.get("/payroll/report/employee/{emp_id}")
async def employee_report(emp_id: uuid.UUID, month: Month, report_type: str = Query('detailed', pattern="^(detailed|ticket)$"),
                          lang: Literal["ar", "en"] = "ar", paper: Literal["A4", "80mm"] | None = None,
                          db: AsyncSession = Depends(get_db), _=Depends(_report_auth)):
    """An employee's detailed report, or their payslip (report_type=ticket) in `lang` on `paper` (the shop's own when not given)."""
    return HTMLResponse(content=await payslips.employee_report(db, emp_id, month, report_type, lang, paper))


@router.get("/attendance/report")
async def attendance_report(month: Month, lang: Literal["ar", "en"] = "ar", branch: uuid.UUID | None = None, db: AsyncSession = Depends(get_db),
                            user: User = Depends(_attendance_report_auth)):
    """The month's attendance, of the branches the user reads or of `branch`."""
    await must_have(db, attendance_feature.ATTENDANCE, None)
    return HTMLResponse(content=await payslips.attendance_report(db, month, lang, await employee_branches.limits(db, user, branch)))
