"""What HR's reports print (the month's payroll, an employee's detailed report and payslip, the month's attendance).

They show what the month's payroll holds: the stored hr_payroll_entries and their daily breakdown.
An approved or paid month is shown only from them (what was approved and paid, whatever attendance
or salaries say today). A month not calculated yet is previewed with the engine."""
from datetime import date
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.hr.services import employee_branches, full_salary, papers, recalculation, slip
from app.activities.general.modules.hr.services import payroll as payroll_service
from app.activities.general.modules.hr.services.payroll_engine import default_shift_of, effective_settings, employee_shift, leave_over_limit, parse_shift, shift_minutes
from app.platform.permissions.branches import Branches
from app.platform.printing.roll import roll_width
from app.platform.printing.routes import get_paper_size
from app.platform.printing.sheet import shop_on_paper
from app.platform.tenancy.context import bound_tenant_id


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


def _by_the_day(days: list[dict] | None, shift) -> bool:
    """Whether the month was calculated by days, not hours: the employee had no shift of their own. (A day's
    temporary shift doesn't change that; a month calculated before days said it was by hours.)"""
    said = [d["no_shift"] for d in days or [] if "no_shift" in d]
    return any(said) or bool(said and not shift)


def _basis(pay: dict, emp: dict, settings: dict, shifts_map: dict) -> papers.Basis:
    """What the month was priced by, for a stored entry or the engine's result: the rules and the shift kept with it, or
    today's for a month calculated before they were."""
    cfg, was = effective_settings(settings), pay.get("calculated_from") or {}
    if was.get("rules", {}).get("records_attendance"):
        cfg = {**cfg, **was["rules"]}
        shift, ignored = parse_shift((was["shift"] or "").split("، ")[0], shifts_map), was["lateness"][0]
    else:
        shift, ignored = parse_shift(employee_shift(emp, shifts_map), shifts_map, default_shift_of(cfg)), bool(emp.get("ignore_lateness"))
    # The days the month was divided by, whatever the setting says now. None were in a whole salary.
    days = (pay.get("working_days") or 0) + (pay.get("absent_days") or 0) - (pay.get("bonus_days") or 0)
    salary, rate, minutes = Decimal(str(pay["base_salary"] or 0)), Decimal(str(pay.get("hourly_rate") or 0)), shift_minutes(*shift) if shift else 0
    exact = salary * 60 / (days * minutes) if days and minutes else Decimal(0)
    if rate and abs(exact - rate) < Decimal("0.006"):  # stored to two decimals
        rate = exact
    elif rate and days:  # the month was priced by another length (a temporary shift, one changed since, or before minutes counted)
        minutes = round(salary / rate / days * 60)
    times = cfg["late_penalty_multiplier"]
    return papers.Basis(days=days, minutes=minutes, rate=rate, by_day=_by_the_day(pay.get("daily_breakdown"), shift),
                        lateness=None if times is None else Decimal(str(times)), ignored=ignored)


async def _live(db: AsyncSession, employees: list[dict], settings: dict, shifts_map: dict, month: str, employee_id=None) -> list[dict]:
    """A month not calculated yet, as calculating it now would."""
    basis = await payroll_service.month_basis(db, settings, month)
    return await payroll_service.calculate_month(db, month, employees, settings, shifts_map, employee_id, basis=basis)


async def _counted(db: AsyncSession, month: str, employees: set) -> dict:
    """What the salaries make of these employees' attendance: as it was approved, or as calculating the month now would.
    None where a salary isn't counted from attendance, or can't be yet."""
    if await payroll_service.get_period_status(db, month) in payroll_service.LOCKED_STATUSES:
        pays = {s["emp"]["id"]: s["entry"] for s in await _stored_entries(db, month)}
    else:
        settings = await payroll_service.load_hr_settings(db)
        basis = await payroll_service.pay_basis(db, settings, month)
        if not employees or basis != "attendance" or payroll_service.unanswered(basis, settings):
            return {}
        people = [dict(r) for r in (await db.execute(text(
            f"SELECT {', '.join(payroll_service.EMPLOYEE_COLUMNS)} FROM hr_employees WHERE tenant_id = :tid AND id = ANY(:ids)"),
            {"tid": bound_tenant_id(), "ids": list(employees)})).mappings()]
        pays = {e["id"]: pay for e, pay in zip(people, await _live(db, people, settings, await payroll_service.load_shifts_map(db), month), strict=True)}
    return {who: pay for who, pay in pays.items() if who in employees and pay.get("daily_breakdown") and not full_salary.worked(pay["daily_breakdown"])}


async def _locked_at(db: AsyncSession, month: str, status: str) -> dict:
    """When the month was approved and paid; nothing for one that isn't."""
    if status not in payroll_service.LOCKED_STATUSES:
        return {}
    when = (await db.execute(text("SELECT approved_at, paid_at FROM hr_payroll_periods WHERE tenant_id = :tid AND month = :m"),
                             {"tid": bound_tenant_id(), "m": month})).mappings().first()
    return {"approved": when["approved_at"], "paid": when["paid_at"]} if when else {}


async def monthly_report(db: AsyncSession, month: str, lang: str = "ar") -> str:
    status = await payroll_service.get_period_status(db, month)
    settings = await payroll_service.load_hr_settings(db)
    shifts_map = await payroll_service.load_shifts_map(db)
    stored = await _stored_entries(db, month)
    if stored or status in payroll_service.LOCKED_STATUSES:
        rows = [(s["emp"], s["entry"]) for s in stored]
    else:
        basis = await payroll_service.pay_basis(db, settings, month)
        employees = await payroll_service.load_month_employees(db, month, basis)
        rows = list(zip(employees, await _live(db, employees, settings, shifts_map, month), strict=True))
    return papers.payroll(await shop_on_paper(db, lang), month, rows, **await _locked_at(db, month, status))


async def employee_report(db: AsyncSession, emp_id, month: str, report_type: str = "detailed", lang: str = "ar", paper: str | None = None) -> str:
    """The month of one employee: the detailed report, or the payslip (`ticket`) in `lang`, on the paper the shop's
    documents have (Settings) or `paper`."""
    status = await payroll_service.get_period_status(db, month)
    settings = await payroll_service.load_hr_settings(db)
    shifts_map = await payroll_service.load_shifts_map(db)
    stored = await _stored_entries(db, month, emp_id)
    if stored:
        emp, pay = stored[0]["emp"], stored[0]["entry"]
    else:
        emp = (await db.execute(text(
            f"SELECT {', '.join(payroll_service.EMPLOYEE_COLUMNS)} FROM hr_employees WHERE id=:id"),
            {"id": emp_id})).mappings().first()
        if not emp:
            raise HTTPException(404, "الموظف غير موجود")
        if status in payroll_service.LOCKED_STATUSES:
            raise HTTPException(404, f"لا يوجد راتب لهذا الموظف في شهر {month}")
        emp = dict(emp)
        pay = (await _live(db, [emp], settings, shifts_map, month, emp["id"]))[0]

    # The records the pay was calculated from: one added since isn't in it, and isn't on its slip.
    kept = stored[0]["entry"]["calculated_from"] if stored else None
    records = recalculation.counted(kept) if kept else (await payroll_service.load_records(db, month, emp["id"])).get(emp["id"], [])
    if stored and not kept and status in payroll_service.LOCKED_STATUSES:  # approved before entries kept them
        records = [r for r in records if r["collected"]]
    said = {"kept": bool(kept) or not stored, "note": pay["notes"] if pay.get("notes_on_slip") else "", **await _locked_at(db, month, status)}
    if report_type == "ticket":
        width = None if (paper or await get_paper_size(db)).upper() == "A4" else await roll_width(db)
        return slip.slip(await shop_on_paper(db, lang, black=width is not None), emp, month, pay, records, width=width, **said)
    return papers.detailed(await shop_on_paper(db, lang), emp, month, pay, records, _basis(pay, emp, settings, shifts_map), **said)


def _part(pay: dict, days: list[dict]) -> dict:
    """What some of a month's days came to in it, for somebody who was in these branches on them only."""
    if len(days) == sum(1 for d in pay["daily_breakdown"] if d.get("date")):
        return pay
    # As the engine counts them: a day of somebody with no shift has no hours to be known by.
    came = [d for d in days if d["status"] != "leave" and (d.get("work_hours") or d.get("credited_hours") or d.get("no_shift") and (
        d["status"] == "mission" or d.get("check_out") or d.get("check_in") and "قيد العمل" not in (d.get("note") or "")))]
    leave = sum(1 for d in days if d["status"] == "leave") - leave_over_limit(days)
    return {**pay, "daily_breakdown": days, "actual_working_days": len(came), "vacation_days": leave,
            "total_hours": sum((Decimal(str(d.get("work_hours") or 0)) for d in days), Decimal(0))}


async def attendance_report(db: AsyncSession, month: str, lang: str = "ar", scope: Branches = Branches(None)) -> str:
    """`scope`: the branches it is of. Each day is in the report of the branch the employee was in then."""
    start, end = payroll_service.month_range(month)
    params = {"tid": bound_tenant_id(), "start": start, "end": end}
    where = scope.sql(employee_branches.on_day("a.employee_id", "a.work_date"), params)
    rows = (await db.execute(text(f"""
        SELECT a.employee_id, e.name, e.emp_code, e.position, a.work_date, a.check_in, a.check_out, a.status, a.edited, a.edit_reason, a.notes
        FROM hr_attendance a JOIN hr_employees e ON a.employee_id = e.id
        WHERE a.tenant_id = :tid AND a.work_date >= :start AND a.work_date < :end{where}
        ORDER BY e.name, a.employee_id, a.work_date
    """), params)).mappings().all()
    rows = [dict(r) for r in rows]
    counted = await _counted(db, month, {r["employee_id"] for r in rows})
    if not scope.everything:
        moves = await employee_branches.moves(db, counted)
        counted = {who: _part(pay, [d for d in pay["daily_breakdown"]
                                    if d.get("date") and scope.cover(employee_branches.branch_on(moves.get(who, []), date.fromisoformat(d["date"])))]) for who, pay in counted.items()}
    return papers.attendance(await shop_on_paper(db, lang), month, rows, (await payroll_service.hr_settings(db))["weekend_day"],
                             counted, await employee_branches.said(db, scope, lang))
