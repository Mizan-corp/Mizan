"""The payroll reports (the month's payroll, an employee's detailed report and payslip).

They show what the month's payroll holds: the stored hr_payroll_entries and their daily breakdown.
An approved or paid month is shown only from them (what was approved and paid, whatever attendance
or salaries say today). A month not calculated yet is previewed with the engine."""
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.hr.services import full_salary, slip
from app.activities.general.modules.hr.services import payroll as payroll_service
from app.activities.general.modules.hr.services.payroll_engine import default_shift_of, effective_settings, employee_shift, in_hours, parse_shift, shift_minutes
from app.activities.general.modules.hr.services.reports import Employee, ReportGenerator
from app.platform.printing.roll import roll_width
from app.platform.printing.routes import get_paper_size
from app.platform.printing.sheet import shop_on_paper
from app.platform.tenancy.context import bound_tenant_id

KIND_LABEL = {"advance": "سلفة", "deduction": "خصم", "bonus": "مكافأة"}


def _f(value) -> float:
    return float(value or 0)


async def _stored_entries(db: AsyncSession, month: str, employee_id=None) -> list[dict]:
    cols = ", ".join(f"e.{c} AS emp_{c}" for c in payroll_service.EMPLOYEE_COLUMNS)
    q = f"""
        SELECT pe.*, {cols}
        FROM hr_payroll_entries pe
        JOIN hr_payroll_periods p ON pe.period_id = p.id
        JOIN hr_employees e ON pe.employee_id = e.id
        WHERE pe.tenant_id = :tid AND p.month = :m
    """
    params = {"tid": bound_tenant_id(), "m": month}
    if employee_id is not None:
        q += " AND pe.employee_id = :eid"
        params["eid"] = employee_id
    rows = (await db.execute(text(q + " ORDER BY e.name"), params)).mappings().all()
    out = []
    for r in rows:
        r = dict(r)
        emp = {c: r.pop(f"emp_{c}") for c in payroll_service.EMPLOYEE_COLUMNS}
        out.append({"emp": emp, "entry": r})
    return out


def _from_entry(entry: dict) -> dict:
    """A stored entry in the engine's result shape."""
    base_pay = entry.get("base_pay")
    if base_pay is None:  # calculated before v97: what the stored net was composed from
        base_pay = (_f(entry["net_salary"]) - _f(entry.get("drawer_variance")) + _f(entry["lateness_deduction"])
                    + _f(entry["deductions"]) + _f(entry["advances"]) - _f(entry["overtime_pay"])
                    - _f(entry["bonus_payment"]) - _f(entry["bonus"]))
    return {
        "base_salary": _f(entry["base_salary"]), "base_pay": _f(base_pay), "hourly_rate": _f(entry["hourly_rate"]),
        "working_days": int(entry["working_days"] or 0), "actual_working_days": int(entry["actual_working_days"] or 0),
        "vacation_days": int(entry["vacation_days"] or 0), "absent_days": int(entry["absent_days"] or 0),
        "total_hours": _f(entry["total_hours"]), "lateness_minutes": int(entry["lateness_minutes"] or 0),
        "early_leave_minutes": int(entry["early_leave_minutes"] or 0),
        "missing_scan_minutes": int(entry["missing_scan_minutes"] or 0),
        "lateness_deduction": _f(entry["lateness_deduction"]), "overtime_hours": _f(entry["overtime_hours"]),
        "overtime_pay": _f(entry["overtime_pay"]), "bonus_days": int(entry["bonus_days"] or 0),
        "bonus_payment": _f(entry["bonus_payment"]), "bonus": _f(entry["bonus"]),
        "deductions": _f(entry["deductions"]), "advances": _f(entry["advances"]),
        "advances_carried": _f(entry.get("advances_carried")),
        "drawer_variance": _f(entry.get("drawer_variance")), "net_salary": _f(entry["net_salary"]),
        "daily_breakdown": entry.get("daily_breakdown") or [],
    }


CURRENCY_NAMES = {"EGP": "ج.م", "SAR": "ر.س", "AED": "د.إ", "KWD": "د.ك", "QAR": "ر.ق", "BHD": "د.ب", "OMR": "ر.ع",
                  "JOD": "د.أ", "USD": "$", "EUR": "€"}


async def currency(db: AsyncSession) -> str:
    """The workspace's currency as its settings name it (العملة; an ISO code gets its Arabic short
    name, as on the screens: system/erp/frontend/src/lib/currency.ts), else the Egyptian pound."""
    value = ((await db.execute(text("SELECT value FROM store_settings WHERE tenant_id = :tid AND key = 'currency'"),
                               {"tid": bound_tenant_id()})).scalar() or "").strip()
    return CURRENCY_NAMES.get(value.upper(), value) if value else "ج.م"


def _by_the_day(days: list[dict] | None, shift) -> bool:
    """Whether the month was calculated by days, not hours: the employee had no shift of their own. (A day's
    temporary shift doesn't change that; a month calculated before days said it was by hours.)"""
    said = [d["no_shift"] for d in days or [] if "no_shift" in d]
    return any(said) or bool(said and not shift)


def _report_fields(result: dict, emp: dict, settings: dict, shifts_map: dict, month: str) -> dict:
    """The fields the report templates read, from an engine result or a stored entry."""
    cfg = effective_settings(settings)
    # The days the month was divided by, whatever the setting says now. None were in a whole salary.
    days = (result["working_days"] or 0) + (result["absent_days"] or 0) - (result["bonus_days"] or 0)
    shift = parse_shift(employee_shift(emp, shifts_map), shifts_map, default_shift_of(cfg))
    rate = float(result.get("hourly_rate") or 0)
    salary, minutes = float(result["base_salary"]), shift_minutes(*shift) if shift else 0
    if rate and not (minutes and abs(salary * 60 / (days * minutes) - rate) < 0.006):  # stored to two decimals
        # The month was priced by another length (a temporary shift, one changed since, or before minutes counted).
        minutes = round(salary / rate / days * 60)
    # The templates do float arithmetic: the engine's Decimals are shown, never added to again.
    out = {k: float(v) if isinstance(v, Decimal) else v for k, v in result.items()}
    paid = full_salary.worked(result.get("daily_breakdown"))
    if paid:  # nothing was counted: the templates' sums take zeros, and what they show is `without_attendance`
        out.update({k: v or 0 for k, v in out.items() if v is None})
    result = out
    out.update({
        "emp_id": emp.get("emp_code") or "", "emp_name": emp["name"], "position": emp.get("position") or "",
        "month": month, "final_salary": result["net_salary"], "overtime_payment": result["overtime_pay"],
        "deduction": result.get("deductions", 0), "advance": result.get("advances", 0),
        "hourly_rate": rate, "scheduled_month_hours": days * minutes / 60, "effective_days_in_month": days, "days_in_month": days,
        "shift_length": in_hours(minutes),
        "normal_hours_worked": max(0.0, result.get("total_hours", 0) - result.get("overtime_hours", 0)),
        "late_penalty_multiplier": float(cfg["late_penalty_multiplier"] or 0), "penalty_hours": 0,
        "base_pay_prorated": result.get("base_pay", 0), "ignore_lateness": bool(emp.get("ignore_lateness")),
        "daily": result.get("daily_breakdown") or [],
        "without_attendance": paid,
        # Time missing from the shifts that was paid, as no rule says to deduct it.
        "no_shift": _by_the_day(result.get("daily_breakdown"), shift),
        "credited_hours": sum(float(d.get("credited_hours") or 0) for d in result.get("daily_breakdown") or []),
    })
    return out


async def _live(db: AsyncSession, employees: list[dict], settings: dict, shifts_map: dict, month: str,
                employee_id=None) -> list[dict]:
    """A month not calculated yet, as calculating it now would."""
    basis = await payroll_service.month_basis(db, settings, month)
    results = await payroll_service.calculate_month(db, month, employees, settings, shifts_map, employee_id, basis=basis)
    return [_report_fields(r, emp, settings, shifts_map, month) for emp, r in zip(employees, results, strict=True)]


async def monthly_report(db: AsyncSession, month: str) -> str:
    status = await payroll_service.get_period_status(db, month)
    settings = await payroll_service.load_hr_settings(db)
    shifts_map = await payroll_service.load_shifts_map(db)
    stored = await _stored_entries(db, month)
    if stored or status in payroll_service.LOCKED_STATUSES:
        payrolls = [_report_fields(_from_entry(s["entry"]), s["emp"], settings, shifts_map, month) for s in stored]
    else:
        basis = await payroll_service.pay_basis(db, settings)
        payrolls = await _live(db, await payroll_service.load_month_employees(db, month, basis), settings, shifts_map, month)
    cur = await currency(db)
    for p in payrolls:
        p["currency"] = cur
    return ReportGenerator.generate_payroll_report(payrolls, month)


async def employee_report(db: AsyncSession, emp_id, month: str, report_type: str = "detailed", lang: str = "ar", paper: str | None = None) -> str:
    """The month of one employee: the detailed report, or the payslip (`ticket`) in `lang`, on the paper the shop's
    documents have (Settings) or `paper`."""
    status = await payroll_service.get_period_status(db, month)
    settings = await payroll_service.load_hr_settings(db)
    shifts_map = await payroll_service.load_shifts_map(db)
    stored = await _stored_entries(db, month, emp_id)
    if stored:
        emp = stored[0]["emp"]
        payroll = _report_fields(_from_entry(stored[0]["entry"]), emp, settings, shifts_map, month)
    else:
        emp = (await db.execute(text(
            f"SELECT {', '.join(payroll_service.EMPLOYEE_COLUMNS)} FROM hr_employees WHERE id=:id"),
            {"id": emp_id})).mappings().first()
        if not emp:
            raise HTTPException(404, "الموظف غير موجود")
        if status in payroll_service.LOCKED_STATUSES:
            raise HTTPException(404, f"لا يوجد راتب لهذا الموظف في شهر {month}")
        emp = dict(emp)
        payroll = (await _live(db, [emp], settings, shifts_map, month, emp["id"]))[0]
    payroll["currency"] = await currency(db)

    # The records the pay was calculated from: one added since isn't in it, and isn't on its slip.
    kept = stored[0]["entry"]["calculated_from"] if stored else None
    records = kept["records"] if kept else (await payroll_service.load_records(db, month, emp["id"])).get(emp["id"], [])
    if stored and not kept and status in payroll_service.LOCKED_STATUSES:  # approved before entries kept them
        records = [r for r in records if r["collected"]]
    if report_type == "ticket":
        when = (await db.execute(text("SELECT approved_at, paid_at FROM hr_payroll_periods WHERE tenant_id = :tid AND month = :m"),
                                 {"tid": bound_tenant_id(), "m": month})).mappings().first() if status in payroll_service.LOCKED_STATUSES else None
        width = None if (paper or await get_paper_size(db)).upper() == "A4" else await roll_width(db)
        entry = stored[0]["entry"] if stored else payroll  # what was stored, as it is
        return slip.slip(await shop_on_paper(db, lang, black=width is not None), emp, month, entry, records,
                         kept=bool(kept) or not stored, note=entry["notes"] if entry.get("notes_on_slip") else "", width=width,
                         approved=when and when["approved_at"], paid=when and when["paid_at"])
    finances = [{"type": KIND_LABEL[r["kind"]], "amount": float(r["amount"]), "date": str(r["date"]), "note": r["note"]}
                for r in records]

    employee_obj = Employee(
        emp_id=emp["emp_code"] or "", name=emp["name"], position=emp.get("position") or "",
        monthly_salary=float(payroll["base_salary"]), shift=emp.get("shift_schedule") or "",
        hire_date=str(emp["hire_date"]) if emp.get("hire_date") else None,
        ignore_lateness=bool(emp.get("ignore_lateness")),
    )
    # The days come from the payroll's daily breakdown (payroll["daily"]).
    return ReportGenerator.generate_employee_report(employee_obj, [], payroll, finances=finances)


async def attendance_report(db: AsyncSession, month: str) -> str:
    start, end = payroll_service.month_range(month)
    rows = (await db.execute(text("""
        SELECT e.name, e.emp_code, a.work_date, a.check_in, a.check_out, a.status, a.edited, a.edit_reason
        FROM hr_attendance a JOIN hr_employees e ON a.employee_id=e.id
        WHERE a.tenant_id = :tid AND a.work_date >= :start AND a.work_date < :end
        ORDER BY e.name, a.work_date
    """), {"tid": bound_tenant_id(), "start": start, "end": end})).fetchall()

    report_rows = []
    for r in rows:
        ci = r[3].replace(tzinfo=None) if r[3] else None
        co = r[4].replace(tzinfo=None) if r[4] else None
        report_rows.append({
            "name": r[0], "uid": r[1] or "", "date": str(r[2]),
            "checkin": ci.isoformat() if ci else None, "checkout": co.isoformat() if co else None,
            "status": r[5] or "present", "edited": bool(r[6]), "edit_reason": r[7] or "",
        })
    weekend = (await payroll_service.hr_settings(db))["weekend_day"]
    return ReportGenerator.generate_attendance_report(report_rows, month, weekend_days=(weekend,))
