"""Payroll: the month's period (draft → review → approved → paid), its entries and the rules that
keep money consistent with the ledger.

- Every change to a month takes its period row FOR UPDATE first (calculate, entry edits, approve,
  pay, reopen), so a calculation or an edit can't race an approval.
- A month that is approved or paid is closed: its entries, attendance and HR records can't change
  until it is reopened (an approved month only; a paid one never).
- Paying pays exactly the approved total and leaves the approved expense as it was.
- Advances are deducted up to what the month pays (HR-9): what the net can't cover is carried to
  the next month as an open advance (`hr_advances.carried_from_period_id`), made when the month is
  approved and cancelled when it is reopened; the ledger recovers only what was deducted, so the
  employee's advance balance stays open for the rest.
- An advance, a deduction or a bonus counts once, in the first month approved that ends after its date
  (`hr_advances.collected_in_period_id`). A deduction or a bonus of a month nobody ran stays that month's: only one
  recorded after its month was approved (a till shortage, say) goes to the next.
- A month whose inputs changed after it was calculated isn't submitted or approved (recalculation.py). Once
  approved its figures are frozen: what changes after is the next month's, and it is paid as approved.
- Records from earlier months are shown before the approval; each can be left out or settled (earlier_records.py).
- A shop that doesn't record attendance pays whole salaries (pay_basis, full_salary.py).
"""
import asyncio
import json
import uuid
from datetime import date
from decimal import Decimal
from functools import partial

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BusinessError, ConflictError, NotFoundError, Refusal
from app.framework.events import notify
from app.framework.features import of_workspace, turn
from app.activities.general.modules.finance.services.periods import is_closed
from app.activities.general.modules.hr.services import full_salary, recalculation
from app.activities.general.modules.hr.services.attendance_feature import ATTENDANCE, COUNTS_FROM
from app.activities.general.modules.hr.services.audit import audit, changes
from app.activities.general.modules.hr.services.payroll_engine import ANSWERS, MAY_BE_EMPTY, effective_settings
from app.activities.general.modules.hr.services.payroll_engine import calculate_payroll as calc_engine
from app.platform.tenancy import clock
from app.platform.tenancy.context import bound_tenant_id

LOCKED_STATUSES = ("approved", "paid")
EDITABLE_STATUSES = ("draft", "review")
CENT = Decimal("0.01")


def month_range(month: str) -> tuple[date, date]:
    """The first day of `month` ("YYYY-MM") and of the month after it."""
    year, mon = int(month[:4]), int(month[5:7])
    start = date(year, mon, 1)
    return start, (date(year + 1, 1, 1) if mon == 12 else date(year, mon + 1, 1))


def month_of(day: date) -> str:
    return day.strftime("%Y-%m")


def next_month(month: str) -> str:
    return month_of(month_range(month)[1])


async def get_or_create_period(db: AsyncSession, month: str) -> str:
    """The workspace's payroll period for `month` (created as a draft if missing)."""
    find = text("SELECT id FROM hr_payroll_periods WHERE tenant_id = :tid AND month=:m")
    period_id = (await db.execute(find, {"tid": bound_tenant_id(), "m": month})).scalar_one_or_none()
    if period_id is None:
        # tenant_id comes from the session (app.tenant_id); (tenant_id, month) is unique.
        await db.execute(
            text("INSERT INTO hr_payroll_periods (month, status) VALUES (:m, 'draft') ON CONFLICT DO NOTHING"),
            {"m": month},
        )
        period_id = (await db.execute(find, {"tid": bound_tenant_id(), "m": month})).scalar_one()
    return period_id


async def get_period(db: AsyncSession, month: str) -> dict:
    """The month's period, read only: a month nobody has touched is a draft without an id."""
    row = (await db.execute(text("SELECT * FROM hr_payroll_periods WHERE tenant_id = :tid AND month=:m"),
                                 {"tid": bound_tenant_id(), "m": month})).mappings().first()
    return dict(row) if row else {"id": None, "month": month, "status": "draft"}


async def get_period_status(db: AsyncSession, month: str) -> str | None:
    """Get status of a payroll period."""
    return (await db.execute(
        text("SELECT status FROM hr_payroll_periods WHERE tenant_id = :tid AND month=:m"), {"tid": bound_tenant_id(), "m": month}
    )).scalar_one_or_none()


async def _lock_period(db: AsyncSession, month: str, *, create: bool = False) -> dict | None:
    if create:
        await get_or_create_period(db, month)
    row = (await db.execute(text("SELECT * FROM hr_payroll_periods WHERE tenant_id = :tid AND month=:m FOR UPDATE"),
                                 {"tid": bound_tenant_id(), "m": month})).mappings().first()
    return dict(row) if row else None


async def ensure_month_open(db: AsyncSession, month: str, what: str = "سجلاته") -> None:
    """Refuse a change to a month whose payroll is approved or paid. The period row is locked FOR
    SHARE until the caller commits, so the month can't be approved in between."""
    status = (await db.execute(
        text("SELECT status FROM hr_payroll_periods WHERE tenant_id = :tid AND month=:m FOR SHARE"),
        {"tid": bound_tenant_id(), "m": month}
    )).scalar_one_or_none()
    if status == "paid":
        raise ConflictError(f"تم صرف رواتب شهر {month} — لا يمكن تعديل {what}")
    if status == "approved":
        raise ConflictError(f"رواتب شهر {month} معتمدة — أعد فتح الشهر قبل تعديل {what}")


async def load_hr_settings(db: AsyncSession) -> dict:
    """The stored settings rows (key → text); the engine reads them through effective_settings. `records_attendance` is the
    feature's own answer (attendance_feature.py), whatever its old row says."""
    rows = await db.execute(text("SELECT key, value FROM hr_settings WHERE tenant_id = :tid"), {"tid": bound_tenant_id()})
    stored = {r[0]: r[1] for r in rows.fetchall() if r[0] != "records_attendance"}
    said = (await of_workspace(db)).answered(ATTENDANCE)
    return stored if said is None else {**stored, "records_attendance": str(said)}


async def hr_settings(db: AsyncSession) -> dict:
    """Every HR setting, typed, the defaults filled in (HR-12)."""
    return effective_settings(await load_hr_settings(db))


async def save_rules(db: AsyncSession, sent: dict, user, *, logged: bool = False) -> dict:
    """Keep the rules in `sent` and answer with all of them; it doesn't commit. A null takes a deduction rule or the
    default shift away, and changes nothing else. `records_attendance` turns the feature on or off (`logged`: see features.turn)."""
    records, sent = sent.get("records_attendance"), {k: v for k, v in sent.items() if k != "records_attendance"}
    if records is not None:
        await turn(db, ATTENDANCE, records, user, logged=logged)
    before = await hr_settings(db)
    dropped = [k for k, v in sent.items() if v is None and k in MAY_BE_EMPTY]
    if dropped:
        await db.execute(text("DELETE FROM hr_settings WHERE tenant_id = :t AND key = ANY(:keys)"), {"t": bound_tenant_id(), "keys": dropped})
    for k, v in ((k, v) for k, v in sent.items() if v is not None):
        # Flags are stored as the engine reads them ("True"/"False").
        await db.execute(text("INSERT INTO hr_settings (key, value) VALUES (:k,:v) ON CONFLICT (tenant_id, key) DO UPDATE SET value=EXCLUDED.value"),
                         {"k": k, "v": str(v)})
    after = await hr_settings(db)
    if changed := changes(before, after):  # they change everyone's pay
        await audit(db, "update", "payroll_settings", None, user.id, "تعديل إعدادات الرواتب", changed)
    return after


ASK_FIRST = "قول الأول: المحل بيسجّل حضور الموظفين ولا لأ؟ المرتبات بتتحسب على أساسها."
ASK_DAYS = "قول الأول: المرتب بيتقسم على كام يوم في الشهر، وكام يوم إجازة بأجر؟ المرتبات بتتحسب على أساسها."
NOT_STARTED = "الشهر ده لسه مابدأش"


async def records_attendance(db: AsyncSession, stored: dict) -> bool | None:
    """Whether the shop records attendance: as it said, else yes for one that has any. None: it was never asked."""
    said = effective_settings(stored)["records_attendance"]
    if said is not None:
        return said
    any_day = await db.scalar(text("SELECT EXISTS (SELECT 1 FROM hr_attendance WHERE tenant_id = :tid)"),
                              {"tid": bound_tenant_id()})
    return True if any_day else None


async def pay_basis(db: AsyncSession, stored: dict, month: str) -> str:
    """What `month` is calculated from: `attendance`, or `full` (the shop doesn't record any, or only from a later month
    on, so salaries are paid whole). One that never said and never had any is asked (`ask`): zero for everyone, or a full
    month, would each be a guess."""
    records = await records_attendance(db, stored)
    if records is None:
        return "ask"
    return "attendance" if records and month >= stored.get(COUNTS_FROM, "") else "full"


def unanswered(basis: str, stored: dict) -> list[str]:
    """The questions the shop is asked before a month is calculated on `basis`. A whole salary (`full`) takes
    none of them: it is divided by the calendar's days, and only for who joined during the month."""
    settings = effective_settings(stored)
    return [] if basis == "full" else [k for k in ANSWERS if settings[k] is None and (k != "records_attendance" or basis == "ask")]


async def month_basis(db: AsyncSession, stored: dict, month: str) -> str:
    """The basis to calculate `month` with; refused while the shop hasn't said, and a whole salary isn't
    calculated for a month that hasn't started."""
    basis = await pay_basis(db, stored, month)
    if basis == "ask":
        raise BusinessError(ASK_FIRST)
    if unanswered(basis, stored):
        raise BusinessError(ASK_DAYS)
    if basis == "full" and month > month_of(clock.now().date()):
        raise BusinessError(NOT_STARTED)
    return basis


async def load_shifts_map(db: AsyncSession) -> dict:
    shifts_rows = await db.execute(
        text("SELECT id, name, start_time, end_time FROM hr_shifts WHERE tenant_id = :tid"), {"tid": bound_tenant_id()}
    )
    return {
        r[0]: {"id": r[0], "name": r[1], "start_time": r[2], "end_time": r[3]}
        for r in shifts_rows.fetchall()
    }


EMPLOYEE_COLUMNS = (
    "id", "emp_code", "name", "position", "monthly_salary", "shift_schedule", "shift_id",
    "hire_date", "left_on", "ignore_lateness", "max_lateness_before_overtime_cancellation",
)


async def load_month_employees(db: AsyncSession, month: str, basis: str, employee_id=None, period_id=None) -> list[dict]:
    """Who is paid for `month`: the active employees but those hired after it, and whoever has a pay in it already
    (`period_id`) and was stopped since. With whole salaries, also those whose last day was in it or later, and not
    those who left before it. This is the one choice of people: whoever of them has no pay in a month already
    calculated is said to be missing from it (recalculation.py)."""
    start, end = month_range(month)
    params = {"tid": bound_tenant_id(), "pid": period_id, "end": end}
    has_pay = "id IN (SELECT employee_id FROM hr_payroll_entries WHERE tenant_id = :tid AND period_id = CAST(:pid AS uuid))"
    if basis == "full":  # `left_on` is a stopped employee's only
        params["start"] = start
        who = (f"(is_active OR left_on >= :start OR {has_pay}) AND (left_on IS NULL OR left_on >= :start) "
               "AND (hire_date IS NULL OR hire_date < :end)")
    else:
        who = f"{has_pay} OR is_active AND (hire_date IS NULL OR hire_date < :end)"
    emp_q = f"SELECT {', '.join(EMPLOYEE_COLUMNS)} FROM hr_employees WHERE tenant_id = :tid AND ({who})"
    if employee_id:
        emp_q += " AND id=:eid"
        params["eid"] = employee_id
    rows = await db.execute(text(emp_q + " ORDER BY name"), params)
    return [dict(r) for r in rows.mappings().all()]


ATTENDANCE_COLUMNS = (
    "work_date", "check_in", "check_out", "status", "edited", "edited_by", "edit_reason",
    "excuse_no_late", "excuse_no_early", "excuse_allow_overtime", "shift_override",
)


async def load_attendance_by_employee(db: AsyncSession, month: str, employee_id=None) -> dict:
    """The month's attendance of every employee (or one) in one query (HR-13): employee id → its
    days, in date order. The date filter is a range on the indexed work_date."""
    start, end = month_range(month)
    rows = (await db.execute(
        text(f"""
            SELECT employee_id, {', '.join(ATTENDANCE_COLUMNS)}
            FROM hr_attendance
            WHERE tenant_id = :tid AND work_date >= :start AND work_date < :end AND (CAST(:eid AS uuid) IS NULL OR employee_id = :eid)
            ORDER BY employee_id, work_date
        """),
        {"tid": bound_tenant_id(), "eid": employee_id, "start": start, "end": end},
    )).mappings().all()
    out: dict = {}
    for r in rows:
        day = dict(r)
        out.setdefault(day.pop("employee_id"), []).append(day)
    return out


def _uuid(value) -> uuid.UUID | None:
    return value if value is None or isinstance(value, uuid.UUID) else uuid.UUID(str(value))


async def load_attendance_for_month(db: AsyncSession, employee_id, month: str) -> list[dict]:
    employee_id = _uuid(employee_id)
    return (await load_attendance_by_employee(db, month, employee_id)).get(employee_id, [])


BONUS_TYPES = ("مكافأة", "bonus")
DEDUCTION_TYPES = ("خصم", "deduction")


def record_kind(record_type: str | None) -> str:
    """An HR money record is a bonus (مكافأة), a deduction (خصم) or, otherwise, an advance (سلفة)."""
    record_type = getattr(record_type, "value", record_type)
    if record_type in BONUS_TYPES:
        return "bonus"
    if record_type in DEDUCTION_TYPES:
        return "deduction"
    return "advance"


def _no_records() -> dict[str, Decimal]:
    return {"advance": Decimal("0"), "deduction": Decimal("0"), "bonus": Decimal("0")}


async def load_records(db: AsyncSession, month: str, employee_id=None) -> dict:
    """What the month's pay takes in, of every employee (or one) in one query (HR-13): employee id → its
    records, by date. Every advance dated up to its end, its own deductions and bonuses, and those recorded in an
    earlier month after it was approved: what no other month has counted, less those left out of it or settled
    (earlier_records.py). Cancelled ones are out."""
    start, end = month_range(month)
    rows = (await db.execute(
        text("""
            SELECT a.id, a.employee_id, a.record_type, a.amount, a.date, a.note, a.collected_in_period_id,
                   sh.shift_on, sh.shift_at, sh.branch, abs(sh.shortage) + sh.uncovered AS shortage
            FROM hr_advances a LEFT JOIN hr_payroll_periods p ON p.tenant_id = :tid AND p.month = :month
            LEFT JOIN hr_shift_shortages sh ON sh.tenant_id = :tid AND sh.advance_id = a.id
            WHERE a.tenant_id = :tid AND a.date < :end AND a.status <> 'cancelled'
              AND (CAST(:eid AS uuid) IS NULL OR a.employee_id = :eid)
              AND (a.collected_in_period_id IS NULL OR a.collected_in_period_id = p.id) AND a.settled_in_period_id IS NULL
              AND NOT COALESCE(jsonb_exists(p.left_out, CAST(a.id AS text)), FALSE)
              AND (a.date >= :start OR (a.record_type = ANY(:monthly)) IS NOT TRUE OR EXISTS (
                  SELECT 1 FROM hr_payroll_periods own WHERE own.tenant_id = :tid
                  AND own.status IN ('approved', 'paid')
                  AND a.date >= to_date(own.month, 'YYYY-MM') AND a.date < to_date(own.month, 'YYYY-MM') + INTERVAL '1 month'))
            ORDER BY a.date, a.created_at, a.id
        """),
        {"tid": bound_tenant_id(), "month": month, "eid": employee_id, "start": start, "end": end,
         "monthly": [*BONUS_TYPES, *DEDUCTION_TYPES]},
    )).all()
    out: dict = {}
    for r in rows:
        out.setdefault(r.employee_id, []).append({
            "id": r.id, "kind": record_kind(r.record_type), "amount": Decimal(str(r.amount or 0)), "date": r.date,
            "note": r.note or "", "collected": r.collected_in_period_id is not None,
            # Of a shift's shortage (shortages.py): which, and the whole of it.
            "shift": {"on": r.shift_on.isoformat(), "at": r.shift_at, "branch": r.branch, "of": str(r.shortage)} if r.shift_on else None})
    return out


def _sums(records: list[dict]) -> dict[str, Decimal]:
    """The three sums the engine takes: advances and deductions lower the salary, bonuses raise it."""
    out = _no_records()
    for r in records:
        out[r["kind"]] += r["amount"]
    return out


async def due_months(db: AsyncSession, days) -> dict[date, str]:
    """The month whose pay takes in a deduction or a bonus of each of these days, none having counted it yet: its own, or
    the first after it that isn't approved (load_records)."""
    done = set((await db.execute(text("SELECT month FROM hr_payroll_periods WHERE tenant_id = :t AND status IN ('approved', 'paid')"),
                                 {"t": bound_tenant_id()})).scalars()) if days else set()
    out = {}
    for day in days:
        month = month_of(day)
        while month in done:
            month = next_month(month)
        out[day] = month
    return out


async def load_hr_records_by_employee(db: AsyncSession, month: str, employee_id=None) -> dict:
    """Employee id → the sums of what the month's pay takes in (load_records)."""
    return {eid: _sums(records) for eid, records in (await load_records(db, month, employee_id)).items()}


async def load_hr_records_for_month(db: AsyncSession, employee_id, month: str) -> dict[str, Decimal]:
    employee_id = _uuid(employee_id)
    return (await load_hr_records_by_employee(db, month, employee_id)).get(employee_id) or _no_records()


def _d(value) -> Decimal:
    return Decimal(str(value or 0))


def before_advances(*, base_pay, lateness_deduction, deductions, overtime_pay, bonus_payment, bonus, drawer_variance=0) -> Decimal:
    """The month's pay before any advance is taken off it. Below zero: by how much the deductions are more than it."""
    return (_d(base_pay) - _d(lateness_deduction) - _d(deductions) + _d(overtime_pay) + _d(bonus_payment)
            + _d(bonus) + _d(drawer_variance))


def settle(*, base_pay, lateness_deduction, deductions, advances, overtime_pay, bonus_payment, bonus,
           drawer_variance=0) -> tuple[Decimal, Decimal]:
    """(net, carried): the month's pay is the prorated base, less lateness and deductions, plus
    overtime, extra days and bonuses (and a drawer variance); the advances are deducted from it as
    far as it goes. The net never goes below zero, and the part of the advances it couldn't cover is
    carried to the next month (HR-9) instead of being dropped."""
    pay = before_advances(base_pay=base_pay, lateness_deduction=lateness_deduction, deductions=deductions, overtime_pay=overtime_pay,
                          bonus_payment=bonus_payment, bonus=bonus, drawer_variance=drawer_variance)
    advances = _d(advances)
    recovered = min(advances, max(Decimal("0"), pay))
    return max(Decimal("0"), (pay - advances).quantize(CENT)), (advances - recovered).quantize(CENT)


def compose_net(**parts) -> Decimal:
    """The net salary as the engine composes it (see settle), never below zero."""
    return settle(**parts)[0]


UPSERT_ENTRY = text("""
            INSERT INTO hr_payroll_entries (
                period_id, employee_id, base_salary, base_pay, working_days, actual_working_days,
                absent_days, vacation_days, total_hours, lateness_minutes, early_leave_minutes,
                missing_scan_minutes, lateness_deduction, overtime_hours, overtime_pay,
                bonus_days, bonus_payment, bonuses, bonus, deductions, advances, advances_carried, drawer_variance,
                net_salary, hourly_rate, daily_breakdown, calculated_from, created_by, status
            ) VALUES (
                :pid, :eid, :base, :bpay, :wd, :awd, :abd, :vd, :th, :lm, :elm, :msm, :ld, :oth, :otp,
                :bd, :bp, :bonus, :bonus, :ded, :adv, :carried, 0, :net, :hr, CAST(:db AS jsonb), CAST(:src AS jsonb), :by, 'draft'
            )
            ON CONFLICT (period_id, employee_id) DO UPDATE SET
                base_salary=EXCLUDED.base_salary, base_pay=EXCLUDED.base_pay,
                working_days=EXCLUDED.working_days, actual_working_days=EXCLUDED.actual_working_days,
                absent_days=EXCLUDED.absent_days, vacation_days=EXCLUDED.vacation_days,
                total_hours=EXCLUDED.total_hours, lateness_minutes=EXCLUDED.lateness_minutes,
                early_leave_minutes=EXCLUDED.early_leave_minutes, missing_scan_minutes=EXCLUDED.missing_scan_minutes,
                lateness_deduction=EXCLUDED.lateness_deduction,
                overtime_hours=EXCLUDED.overtime_hours, overtime_pay=EXCLUDED.overtime_pay,
                bonus_days=EXCLUDED.bonus_days, bonus_payment=EXCLUDED.bonus_payment,
                bonuses=EXCLUDED.bonuses, bonus=EXCLUDED.bonus, deductions=EXCLUDED.deductions,
                advances=EXCLUDED.advances, advances_carried=EXCLUDED.advances_carried, net_salary=EXCLUDED.net_salary,
                hourly_rate=EXCLUDED.hourly_rate, daily_breakdown=EXCLUDED.daily_breakdown,
                calculated_from=EXCLUDED.calculated_from, status=EXCLUDED.status
""")


def _typed(entry: dict | None, column: str, kind: str) -> Decimal:
    """What a manager typed on an entry over (or under) its records."""
    source = (entry or {}).get("calculated_from")
    return _d(entry[column]) - recalculation.total(source, kind) if source else Decimal("0")


def _covered(source: dict | None, deductions: Decimal, **pay) -> Decimal:
    """The deductions as far as the pay goes: what it doesn't cover of its shifts' shortages is left out of them, and kept on
    their records (recalculation.leave_out). Lateness and the other deductions come first, and advances after."""
    return deductions - recalculation.leave_out(source, max(-before_advances(deductions=deductions, **pay), Decimal("0")).quantize(CENT))


def _entry_params(period_id, employee_id, result: dict, current_user_id, before: dict | None, source: dict | None) -> tuple[dict, Decimal]:
    """The upsert's values of one employee's entry from the engine's result, and its net. A
    recalculation keeps what was typed on the entry (`before`): the drawer variance, the bonus and the
    deductions over the month's records, and the notes. Neither goes below what is about shifts' shortages."""
    bonus = max(recalculation.of_shifts(source, "bonus"), _d(result["bonus"]) + _typed(before, "bonus", "bonus"))
    deductions = max(recalculation.of_shifts(source, "deduction"), _d(result["deductions"]) + _typed(before, "deductions", "deduction"))
    pay = {**{k: result[k] for k in ("base_pay", "lateness_deduction", "overtime_pay", "bonus_payment")},
           "bonus": bonus, "drawer_variance": (before or {}).get("drawer_variance")}
    deductions = _covered(source, deductions, **pay)
    net, carried = settle(deductions=deductions, advances=result["advances"], **pay)
    return {
            "pid": period_id, "eid": employee_id, "base": result["base_salary"], "bpay": result["base_pay"],
            "wd": result["working_days"], "awd": result["actual_working_days"],
            "abd": result["absent_days"], "vd": result["vacation_days"],
            "th": result["total_hours"], "lm": result["lateness_minutes"],
            "elm": result["early_leave_minutes"], "msm": result["missing_scan_minutes"],
            "ld": result["lateness_deduction"], "oth": result["overtime_hours"],
            "otp": result["overtime_pay"], "bd": result["bonus_days"],
            "bp": result["bonus_payment"], "bonus": bonus,
            "ded": deductions, "adv": result["advances"],
            "carried": carried, "net": net, "hr": result["hourly_rate"],
            "db": json.dumps(result["daily_breakdown"], ensure_ascii=False),
            "src": json.dumps(source, ensure_ascii=False) if source else None,
            "by": current_user_id,
    }, net


def _run_engine(employees: list[dict], attendance: dict | None, records: dict, settings: dict, shifts_map: dict,
                month: str) -> list[dict]:
    """Each employee's result; `attendance` is None in a shop that doesn't record it."""
    out = []
    for emp in employees:
        rec = records.get(emp["id"]) or _no_records()
        if attendance is None:
            out.append(full_salary.calculate(emp, month, **rec))
            continue
        out.append(calc_engine(emp, attendance.get(emp["id"], []), settings, shifts_map, bonus=rec["bonus"],
                               deduction=rec["deduction"], advance=rec["advance"], month=month))
    return out


async def calculate_month(db: AsyncSession, month: str, employees: list[dict], settings: dict, shifts_map: dict,
                          employee_id=None, *, basis: str) -> list[dict]:
    """The result for each employee, from the month's attendance (unless salaries are paid whole) and HR
    records loaded in bulk (two queries for the whole workspace, HR-13), run off the event loop in one go. Each
    result carries what it was calculated from (`calculated_from`)."""
    attendance = await load_attendance_by_employee(db, month, employee_id) if basis == "attendance" else None
    records = await load_records(db, month, employee_id)
    results = await asyncio.get_running_loop().run_in_executor(
        None, partial(_run_engine, employees, attendance, {e: _sums(r) for e, r in records.items()}, settings, shifts_map, month))
    for emp, result in zip(employees, results, strict=True):
        result["calculated_from"] = recalculation.calculated_from(
            emp, records.get(emp["id"], []), (attendance or {}).get(emp["id"]), settings, shifts_map, basis, month)
    return results


async def calculate_payroll_month(
    db: AsyncSession,
    month: str,
    current_user_id: str,
    employee_id=None,
) -> dict:
    """Calculate payroll for all (or one) employee(s) for a month, with the period locked. The
    number of queries doesn't grow with the employees: attendance, HR records and the entries'
    drawer variances are read in bulk and the entries written in one batch."""
    period = await _lock_period(db, month, create=True)
    period_status = period["status"]
    if period_status == "paid":
        raise BusinessError("تم صرف رواتب هذا الشهر بالفعل — لا يمكن إعادة الحساب")
    if period_status == "approved":
        raise BusinessError("تم اعتماد رواتب هذا الشهر — لا يمكن إعادة الحساب إلا بعد إعادة فتح الشهر")

    settings = await load_hr_settings(db)
    basis = await month_basis(db, settings, month)
    shifts_map = await load_shifts_map(db)
    employee_id = _uuid(employee_id)
    employees = await load_month_employees(db, month, basis, employee_id, period["id"])
    computed = await calculate_month(db, month, employees, settings, shifts_map, employee_id, basis=basis)
    if basis == "full":  # whoever turned out to join after this month, or leave before it, has no pay in it
        await db.execute(text("""
            DELETE FROM hr_payroll_entries pe USING hr_employees e
            WHERE pe.tenant_id = :tid AND pe.period_id = :p AND e.id = pe.employee_id
              AND (CAST(:eid AS uuid) IS NULL OR e.id = :eid) AND (e.hire_date >= :end OR (NOT e.is_active AND e.left_on < :start))
        """), {"tid": bound_tenant_id(), "p": period["id"], "eid": employee_id, "start": month_range(month)[0], "end": month_range(month)[1]})
    before = {r["employee_id"]: dict(r) for r in (await db.execute(
        text("SELECT employee_id, drawer_variance, bonus, deductions, calculated_from FROM hr_payroll_entries "
             "WHERE tenant_id = :tid AND period_id = :p"),
        {"tid": bound_tenant_id(), "p": period["id"]},
    )).mappings()}

    rows, results = [], []
    for emp, result in zip(employees, computed, strict=True):
        params, net = _entry_params(period["id"], emp["id"], result, current_user_id, before.get(emp["id"]),
                                    result["calculated_from"])
        rows.append(params)
        results.append({
            "name": emp["name"], "net": float(net),
            "working_days": result["working_days"], "lateness_min": result["lateness_minutes"],
            "overtime_h": result["overtime_hours"]
        })
    if rows:
        await db.execute(UPSERT_ENTRY, rows)
    await audit(db, "calculate", "payroll_period", month, current_user_id, "حساب الرواتب",
                {"month": month, "basis": basis, "employees": len(rows), "employee_id": str(employee_id) if employee_id else None,
                 "total": str(sum((p["net"] for p in rows), Decimal("0")))})

    await db.commit()
    total = sum((Decimal(str(r["net"])) for r in results), Decimal("0"))
    return {"month": month, "employees": len(results), "total": float(total), "detail": results}


async def update_period_status(
    db: AsyncSession, month: str, new_status: str, current_user_id: str
) -> None:
    """Update period status and all related payroll entries."""
    prefix = "submitted" if new_status == "review" else new_status
    by_col = f"{prefix}_by"
    at_col = f"{prefix}_at"
    await db.execute(
        text(f"""
            INSERT INTO hr_payroll_periods (month, status, {by_col}, {at_col})
            VALUES (:m, '{new_status}', :by, now())
            ON CONFLICT (tenant_id, month) DO UPDATE SET status='{new_status}', {by_col}=:by, {at_col}=now(), updated_at=now()
        """),
        {"m": month, "by": current_user_id},
    )
    await db.execute(
        text("""
            UPDATE hr_payroll_entries SET status=:st
            WHERE tenant_id = :tid AND period_id = (SELECT id FROM hr_payroll_periods WHERE tenant_id = :tid AND month=:m)
        """),
        {"tid": bound_tenant_id(), "st": new_status, "m": month},
    )
    await db.commit()


async def submit_payroll_period(db: AsyncSession, month: str, current_user_id: str) -> None:
    period = await _lock_period(db, month)
    status = (period or {}).get("status") or "draft"
    if status != "draft":
        raise BusinessError("لا يمكن إرسال الشهر للمراجعة إلا من حالة مسودة")
    await recalculation.refuse_if_changed(db, period or {}, month)
    await audit(db, "submit", "payroll_period", month, current_user_id, "إرسال الرواتب للمراجعة",
                {"month": month, "from": status, "to": "review", "total": str(await _payroll_total(db, month))})
    await update_period_status(db, month, "review", current_user_id)


async def _payroll_total(db: AsyncSession, month: str) -> Decimal:
    total = (await db.execute(
        text("""
            SELECT COALESCE(SUM(pe.net_salary),0)
            FROM hr_payroll_entries pe
            JOIN hr_payroll_periods p ON pe.period_id = p.id
            WHERE p.tenant_id = :tid AND pe.tenant_id = :tid AND p.month = :m
        """),
        {"tid": bound_tenant_id(), "m": month},
    )).scalar()
    return Decimal(str(total or 0))


def expense_title(month: str) -> str:
    return f"مرتبات {full_salary.MONTHS[int(month[5:]) - 1]} {month[:4]}"


async def approve_payroll_period(db: AsyncSession, month: str, current_user_id: str) -> float:
    """Approve the month's salaries: records them as an approved expense whose payment is still
    pending, and keeps the approved total on the period. No money moves here; paying the month
    (pay_payroll_period) moves exactly that total, once. The expense is dated the month's first day,
    or today when that month's books are closed; its title says which month it is either way."""
    period = await _lock_period(db, month)
    status = (period or {}).get("status") or "draft"
    if status != "review":
        raise BusinessError("لا يمكن اعتماد الشهر إلا بعد المراجعة")
    records = await recalculation.refuse_if_changed(db, period, month)

    total = await _payroll_total(db, month)

    # Ensure expense category exists
    cat_id = (await db.execute(
        text("SELECT id FROM financial_categories WHERE tenant_id = :tid AND name='رواتب' AND type='expense'"),
        {"tid": bound_tenant_id()},
    )).scalar_one_or_none()
    if not cat_id:
        cat_id = (await db.execute(
            text("INSERT INTO financial_categories (name, type, color) VALUES ('رواتب','expense','#dc2626') RETURNING id")
        )).scalar_one()

    # The month's salaries as one approved expense (payment_method 'payroll': paid from the payroll
    # screen, never through the expenses screen).
    marker = f"HR payroll month {month}"
    expense_id = (await db.execute(
        text("SELECT id FROM expenses WHERE tenant_id = :tid AND notes=:n AND status <> 'cancelled' LIMIT 1"),
        {"tid": bound_tenant_id(), "n": marker},
    )).scalar_one_or_none()
    # A month whose nets are all zero still has something for the ledger when salaries were earned
    # (an advance recovered from them, a deduction): its expense (of 0) keys that entry.
    earned = total > 0 or bool(await db.scalar(text("""
        SELECT EXISTS (SELECT 1 FROM hr_payroll_entries
                       WHERE tenant_id = :tid AND period_id = :p AND COALESCE(base_pay, base_salary, 0) + COALESCE(overtime_pay, 0)
                             + COALESCE(bonus_payment, 0) + COALESCE(bonus, 0) > 0)
    """), {"tid": bound_tenant_id(), "p": period["id"]}))
    if expense_id is None and earned:
        first_day = month_range(month)[0]
        expense_id = (await db.execute(
            text("""
                INSERT INTO expenses (category_id, amount, description, date, status, payment_method, created_by,
                                      approved_by, approved_at, notes)
                VALUES (:cid, :amt, :desc, :dt, 'approved', 'payroll', :by, :by, now(), :notes)
                RETURNING id
            """),
            {
                "cid": cat_id,
                "amt": total,
                "desc": expense_title(month),
                "dt": clock.today() if await is_closed(db, bound_tenant_id(), first_day) else first_day,
                "by": current_user_id,
                "notes": marker,
            },
        )).scalar_one()
    await db.execute(text("UPDATE hr_payroll_periods SET expense_id=:e, approved_amount=:t WHERE id=:p"),
                     {"e": expense_id, "t": total, "p": period["id"]})
    await _collect(db, period["id"], records)
    await _carry_advances(db, period["id"], month, current_user_id)
    from app.activities.general.modules.hr.services import shortages

    await shortages.approved(db, period["id"], month, current_user_id)

    # The ledger posts the month's salaries in this transaction, keyed by the expense of this approval
    # (a reopened month makes a new one, so each approval has its own entry; ADR-014 D3).
    if expense_id is not None:
        await notify("payroll.approved", db, period_id=period["id"], month=month, expense_id=expense_id,
                     user_id=current_user_id)
    await audit(db, "approve", "payroll_period", month, current_user_id, "اعتماد الرواتب",
                {"month": month, "from": status, "to": "approved", "total": str(total),
                 "expense_id": str(expense_id) if expense_id else None})
    await update_period_status(db, month, "approved", current_user_id)
    return float(total)


async def _collect(db: AsyncSession, period_id, records: dict) -> None:
    """What the month counted (`records`, as the approval compared them) is its own from now on: no
    other month counts it. One that another month took, or that was cancelled or settled, while this one was
    being approved stops the approval; one given meanwhile waits for the next month."""
    paid = set((await db.execute(text("SELECT employee_id FROM hr_payroll_entries WHERE tenant_id = :tid AND period_id = :p"),
                                 {"tid": bound_tenant_id(), "p": period_id})).scalars())
    ids = [r["id"] for eid, of_one in records.items() if eid in paid for r in of_one]
    if not ids:
        return
    taken = await db.execute(text("""
        UPDATE hr_advances SET collected_in_period_id = :p, updated_at = now()
        WHERE tenant_id = :tid AND id = ANY(:ids) AND collected_in_period_id IS NULL AND settled_in_period_id IS NULL
          AND status <> 'cancelled'
    """), {"tid": bound_tenant_id(), "p": period_id, "ids": ids})
    if taken.rowcount != len(ids):
        raise ConflictError("في سلفة أو خصم أو مكافأة اتغيرت بعد الحساب. احسب تاني.")


CARRIED_NOTE = "سلفة مرحّلة من رواتب شهر {month} (لم يغطها صافي الراتب)"


async def _carry_advances(db: AsyncSession, period_id, month: str, user_id) -> None:
    """The advances a month couldn't deduct become open advances of the next month (HR-9), dated its
    first day, linked to this period. No cash moves and nothing is posted: the ledger kept them in
    the employee's advances when this month recovered only the rest. The next month must be open."""
    rows = (await db.execute(text("""
        SELECT employee_id, advances_carried FROM hr_payroll_entries
        WHERE tenant_id = :tid AND period_id = :p AND advances_carried > 0 ORDER BY employee_id
    """), {"tid": bound_tenant_id(), "p": period_id})).all()
    if not rows:
        return
    nxt = next_month(month)
    await ensure_month_open(db, nxt, "السلف المرحّلة إليه من الشهر السابق")
    for employee_id, amount in rows:
        advance_id = (await db.execute(text("""
            INSERT INTO hr_advances (employee_id, amount, date, note, created_by, record_type, status, carried_from_period_id)
            VALUES (:e, :a, :d, :note, :by, 'سلفة', 'active', :p) RETURNING id
        """), {"e": employee_id, "a": amount, "d": month_range(nxt)[0], "note": CARRIED_NOTE.format(month=month),
               "by": user_id, "p": period_id})).scalar_one()
        await audit(db, "carry", "advance", employee_id, user_id, CARRIED_NOTE.format(month=month),
                    {"id": str(advance_id), "amount": str(amount), "from": month, "to": nxt})


async def _cancel_carried(db: AsyncSession, period_id, month: str, user_id) -> None:
    """Reopening a month takes back the advances it carried to the next one (refused when the month that
    collected them is approved or paid)."""
    collected = (await db.execute(text("""
        SELECT p.month FROM hr_advances a LEFT JOIN hr_payroll_periods p ON p.id = a.collected_in_period_id
        WHERE a.tenant_id = :tid AND a.carried_from_period_id = :p AND a.status <> 'cancelled'
        ORDER BY p.month LIMIT 1 FOR UPDATE OF a
    """), {"tid": bound_tenant_id(), "p": period_id})).first()
    if collected is None:
        return
    await ensure_month_open(db, collected.month or next_month(month), "السلف المرحّلة إليه من الشهر السابق")
    await db.execute(text("""
        UPDATE hr_advances SET status='cancelled', cancelled_at=now(), cancelled_by=:by, cancel_reason=:reason, updated_at=now()
        WHERE tenant_id = :tid AND carried_from_period_id = :p AND status <> 'cancelled'
    """), {"tid": bound_tenant_id(), "p": period_id, "by": user_id or None, "reason": f"إعادة فتح رواتب شهر {month}"})


async def pay_payroll_period(db: AsyncSession, month: str, current_user_id: str, *,
                             safe_id=None, wallet_id=None) -> float:
    """Pay an approved month: exactly the approved total leaves the chosen safe or wallet, once,
    recorded against the payroll period (ADR-014 D4). The approved expense keeps its amount."""
    from app.activities.general.modules.finance.services import payments

    period = await _lock_period(db, month)
    status = (period or {}).get("status") or "draft"
    if status == "paid":
        raise BusinessError("تم صرف رواتب هذا الشهر بالفعل")
    if status != "approved":
        raise BusinessError("لا يمكن صرف الشهر إلا بعد الاعتماد")
    approved = period.get("approved_amount")
    if approved is None and period.get("expense_id"):  # approved before v97
        approved = (await db.execute(text("SELECT amount FROM expenses WHERE id=:id"),
                                     {"id": period["expense_id"]})).scalar()
    entries_total = await _payroll_total(db, month)
    total = Decimal(str(approved)) if approved is not None else entries_total
    if entries_total != total:
        # The ledger pays each employee's approved net: entries that no longer add up to the
        # approved total were changed behind the approval.
        raise ConflictError("رواتب الشهر لا تطابق المبلغ المعتمد — أعد فتح الشهر واعتمده من جديد")
    if total > 0:
        payments.check_source(safe_id, wallet_id, "حدد الخزنة أو المحفظة التي تُصرف منها الرواتب")
        await payments.money_out(db, total, safe_id=safe_id, wallet_id=wallet_id, ref_type="payroll",
                                 ref_id=period["id"], note=f"صرف رواتب شهر {month}", user_id=current_user_id)
    else:
        safe_id = wallet_id = None
    await db.execute(text("""
        UPDATE hr_payroll_periods SET safe_id=:sid, wallet_id=:wid, paid_amount=:amt WHERE id=:p
    """), {"sid": safe_id, "wid": wallet_id, "amt": total, "p": period["id"]})
    if period.get("expense_id"):
        await db.execute(text("UPDATE expenses SET safe_id=:sid, wallet_id=:wid WHERE id=:id"),
                         {"sid": safe_id, "wid": wallet_id, "id": period["expense_id"]})
    if total > 0:
        await notify("payroll.paid", db, period_id=period["id"], month=month, safe_id=safe_id, wallet_id=wallet_id,
                     user_id=current_user_id)
    await audit(db, "pay", "payroll_period", month, current_user_id, "صرف الرواتب",
                {"month": month, "from": status, "to": "paid", "total": str(total),
                 "safe_id": str(safe_id) if safe_id else None, "wallet_id": str(wallet_id) if wallet_id else None})
    await update_period_status(db, month, "paid", current_user_id)
    return float(total)


async def reopen_payroll_period(db: AsyncSession, month: str, current_user_id: str | None = None) -> None:
    """Reopen a month for recalculation. A paid month can't be reopened (its money has left);
    reopening an approved month cancels its pending salaries expense, so not when that expense is in
    a closed month."""
    period = await _lock_period(db, month)
    status = (period or {}).get("status")
    if status == "paid":
        raise BusinessError("لا يمكن إعادة فتح شهر تم صرفه")
    if period is None:
        return
    # The month's pending salaries expense (expenses approved before v81 are found by their marker).
    pending = "status='approved' AND (id = :id OR (CAST(:id AS uuid) IS NULL AND notes = :marker))"
    which = {"tid": bound_tenant_id(), "id": period.get("expense_id"), "marker": f"HR payroll month {month}"}
    booked = await db.scalar(text(f"SELECT min(date) FROM expenses WHERE tenant_id = :tid AND {pending}"), which)
    if booked and await is_closed(db, bound_tenant_id(), booked):
        raise BusinessError(f"{expense_title(month)} متسجلة في شهر {booked:%Y-%m}، وهو مغلق، فمش هتتفتح تاني. "
                            "صحّح الفرق في مرتبات الشهر الجاي: مكافأة للي ناقص له، وخصم للي زاد له.")
    if status == "approved":
        await _cancel_carried(db, period["id"], month, current_user_id)
        await db.execute(text("UPDATE hr_advances SET collected_in_period_id = NULL, updated_at = now() "
                              "WHERE tenant_id = :tid AND collected_in_period_id = :p"),
                         {"tid": bound_tenant_id(), "p": period["id"]})
    # An approved (never paid) month's salaries entry in the ledger is reversed; the expense below
    # was never posted on its own (payroll is posted with payroll), so nothing is reversed twice.
    if status == "approved" and period.get("expense_id"):
        await notify("payroll.reopened", db, period_id=period["id"], month=month, expense_id=period["expense_id"],
                     user_id=current_user_id)
    await db.execute(text(f"""
        UPDATE expenses SET status='cancelled', cancelled_at=now(), cancelled_by=:by,
            cancel_reason='إعادة فتح شهر الرواتب'
        WHERE tenant_id = :tid AND {pending}
    """), {"by": current_user_id or None, **which})
    await db.execute(text("""
        UPDATE hr_payroll_periods SET status='draft', expense_id=NULL, approved_amount=NULL, approved_by=NULL,
            approved_at=NULL, updated_at=now()
        WHERE id=:p
    """), {"p": period["id"]})
    await db.execute(text("UPDATE hr_payroll_entries SET status='draft' WHERE tenant_id = :tid AND period_id=:p"),
                     {"tid": bound_tenant_id(), "p": period["id"]})
    if status == "approved":
        from app.activities.general.modules.hr.services import shortages

        await shortages.reopened(db, period["id"], current_user_id)
    await audit(db, "reopen", "payroll_period", month, current_user_id, "إعادة فتح شهر الرواتب",
                {"month": month, "from": status, "to": "draft",
                 "approved_amount": str(period["approved_amount"]) if period.get("approved_amount") is not None else None})
    await db.commit()


async def update_payroll_entry(
    db: AsyncSession,
    payroll_id,
    bonus,
    deductions,
    drawer_variance,
    notes: str | None,
    current_user_id=None,
    notes_on_slip: bool = False,
) -> float:
    """Set an entry's manual adjustments while its month is a draft or in review (the period
    locked). The net is composed again from the engine's prorated base, as calculate does.
    `notes_on_slip`: the note was written knowing it is printed; one left as it was keeps what it had."""
    period_id = (await db.execute(text("SELECT period_id FROM hr_payroll_entries WHERE id=:id"),
                                  {"id": payroll_id})).scalar_one_or_none()
    if period_id is None:
        raise NotFoundError("سجل الراتب غير موجود")
    period = (await db.execute(text("SELECT month, status FROM hr_payroll_periods WHERE id=:p FOR UPDATE"),
                               {"p": period_id})).mappings().one()
    if period["status"] not in EDITABLE_STATUSES:
        raise ConflictError(f"رواتب شهر {period['month']} معتمدة أو مصروفة — لا يمكن تعديلها إلا بعد إعادة فتح الشهر")
    row = (await db.execute(text("SELECT * FROM hr_payroll_entries WHERE id=:id FOR UPDATE"),
                            {"id": payroll_id})).mappings().one()
    if _d(deductions) < (theirs := recalculation.of_shifts(row["calculated_from"], "deduction")):
        raise Refusal(422, f"من الخصومات {theirs:,.2f} عجز ورديات، وده بيتغيّر من «عجز الورديات» في صفحة المرتبات.",
                      f"{theirs:,.2f} of the deductions is for shift shortages. Change that under “Shift shortages” on the payroll page.", "deductions")
    if _d(bonus) < (theirs := recalculation.of_shifts(row["calculated_from"], "bonus")):
        raise Refusal(422, f"من المكافآت {theirs:,.2f} راجعة له من عجز ورديات، ومابتتشالش من هنا.",
                      f"{theirs:,.2f} of the bonuses goes back to them for shift shortages, and can't be taken off here.", "bonus")

    base_pay = row["base_pay"]
    if base_pay is None:
        # Calculated before v97: the prorated base the stored net was composed from.
        base_pay = (_d(row["net_salary"]) - _d(row["drawer_variance"]) + _d(row["lateness_deduction"])
                    + _d(row["deductions"]) + _d(row["advances"]) - _d(row["overtime_pay"])
                    - _d(row["bonus_payment"]) - _d(row["bonus"]))
        base_pay = min(max(Decimal("0"), base_pay), _d(row["base_salary"]))
    pay = {"base_pay": base_pay, **{k: row[k] for k in ("lateness_deduction", "overtime_pay", "bonus_payment")}, "bonus": bonus, "drawer_variance": drawer_variance}
    source = row["calculated_from"]  # a bigger bonus may cover more of a shift's shortage, another deduction less
    deductions = _covered(source, _d(deductions) + recalculation.left_out(source), **pay)
    net_salary, carried = settle(deductions=deductions, advances=row["advances"], **pay)

    await db.execute(
        text("""
            UPDATE hr_payroll_entries
            SET bonus=:bonus, bonuses=:bonus, deductions=:ded, drawer_variance=:var, net_salary=:net,
                advances_carried=:carried, notes=:notes, notes_on_slip=:on_slip, calculated_from=CAST(:src AS jsonb)
            WHERE id=:id
        """),
        {"id": payroll_id, "bonus": bonus, "ded": deductions, "var": drawer_variance, "net": net_salary,
         "carried": carried, "notes": notes or "", "src": json.dumps(source, ensure_ascii=False) if source else None,
         "on_slip": bool(notes) and (notes_on_slip or (row["notes_on_slip"] and notes == row["notes"]))},
    )
    await audit(db, "update", "payroll_entry", payroll_id, current_user_id, "تعديل راتب", {
        "month": period["month"], "employee_id": str(row["employee_id"]),
        "bonus": {"from": str(row["bonus"]), "to": str(bonus)},
        "deductions": {"from": str(row["deductions"]), "to": str(deductions)},
        "drawer_variance": {"from": str(row["drawer_variance"]), "to": str(drawer_variance)},
        "net_salary": {"from": str(row["net_salary"]), "to": str(net_salary)},
        "notes": {"from": row["notes"] or "", "to": notes or ""}})
    await db.commit()
    return float(net_salary)


async def get_daily_breakdown(db: AsyncSession, payroll_id) -> dict:
    """A payroll entry's days (the engine's daily breakdown) and how its net was composed."""
    row = (await db.execute(text("""
        SELECT pe.*, e.name AS employee, p.month, p.status AS period_status
        FROM hr_payroll_entries pe JOIN hr_employees e ON pe.employee_id = e.id
        JOIN hr_payroll_periods p ON p.id = pe.period_id
        WHERE pe.id = :id
    """), {"id": payroll_id})).mappings().first()
    if not row:
        raise NotFoundError("سجل الراتب غير موجود")
    money_keys = ("base_salary", "base_pay", "lateness_deduction", "overtime_pay", "bonus_payment", "bonus", "deductions",
                  "advances", "advances_carried", "drawer_variance", "net_salary", "hourly_rate")
    return {"employee": row["employee"], "month": row["month"], "period_status": row["period_status"],
            "breakdown": row["daily_breakdown"], "without_attendance": full_salary.worked(row["daily_breakdown"]),
            "entry": {**{k: str(row[k]) if row[k] is not None else None for k in money_keys},
                      **{k: row[k] for k in ("working_days", "absent_days", "vacation_days", "lateness_minutes",
                                             "early_leave_minutes", "missing_scan_minutes", "bonus_days", "notes")},
                      "total_hours": str(row["total_hours"]) if row["total_hours"] is not None else None,
                      "overtime_hours": str(row["overtime_hours"]) if row["overtime_hours"] is not None else None}}
