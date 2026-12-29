"""A month's pay in a shop that doesn't record attendance: the monthly salary, whole.

Whoever joined inside the month is paid for the calendar days from there (20 of November's 30).
Advances, deductions and bonuses are the month's records, as in every shop. Which shops are paid this
way is a setting (`records_attendance`), never an empty month: see payroll.pay_basis.

An entry paid this way keeps its days as `unrecorded` (and `pre-hire`) in its daily breakdown,
and has no count of days, hours or absence: none was taken. Slips and screens read how it was paid from
there, so an approved month keeps saying what it said."""
from calendar import monthrange
from datetime import date
from decimal import Decimal

from app.activities.general.modules.hr.services.payroll_engine import _cents, _money

UNRECORDED = "unrecorded"
NOTES = {"pre-hire": "قبل تاريخ التعيين", UNRECORDED: ""}
MONTHS = ("يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر")


def calculate(employee: dict, month: str, *, bonus=0, deduction=0, advance=0) -> dict:
    """The month's pay of one employee, in the shape of payroll_engine.calculate_payroll."""
    year, mon = int(month[:4]), int(month[5:7])
    hired = employee.get("hire_date")

    def status(day: date) -> str:
        return "pre-hire" if hired and day < hired else UNRECORDED

    days = [date(year, mon, d) for d in range(1, monthrange(year, mon)[1] + 1)]
    daily = [{"date": day.isoformat(), "status": status(day), "note": NOTES[status(day)],
              "work_hours": 0, "late_minutes": 0, "overtime_hours": 0} for day in days]
    paid = sum(d["status"] == UNRECORDED for d in daily)
    salary = _money(employee.get("monthly_salary"))
    base_pay = _cents(salary if paid == len(days) else salary * paid / len(days))
    bonus, deduction, advance = _money(bonus), _money(deduction), _money(advance)
    zero = Decimal("0")
    return {
        "base_salary": salary, "base_pay": base_pay, "hourly_rate": None,
        "working_days": None, "actual_working_days": None, "vacation_days": None, "absent_days": None,
        "total_hours": None, "lateness_minutes": 0, "early_leave_minutes": 0, "missing_scan_minutes": 0,
        "lateness_deduction": zero, "overtime_hours": 0, "overtime_pay": zero, "bonus_days": 0, "bonus_payment": zero,
        "bonus": bonus, "deductions": deduction, "advances": advance,
        "net_salary": max(zero, base_pay - deduction - advance + bonus), "daily_breakdown": daily,
    }


def worked(daily: list[dict] | None) -> dict | None:
    """Of an entry paid without attendance: the days paid out of the month's, the first of them when it isn't
    the month's own, and the same in words. None for an entry counted from attendance."""
    paid = [d["date"] for d in daily or [] if d.get("status") == UNRECORDED]
    if not paid:
        return None
    out = {"days": len(paid), "of": len(daily), "from": paid[0] if paid[0] != daily[0]["date"] else None}
    return {**out, "words": _words(out)}


def _days(n: int) -> str:
    return "يوم واحد" if n == 1 else "يومين" if n == 2 else f"{n} أيام" if n <= 10 else f"{n} يوم"


def _words(paid: dict) -> str:
    """A sentence for a slip and the payroll page: «من 11 نوفمبر لآخر الشهر: 20 يوم من 30»."""
    if not paid["from"]:
        return "الشهر كامل"
    day, month = int(paid["from"][8:10]), MONTHS[int(paid["from"][5:7]) - 1]
    return f"من {day} {month} لآخر الشهر: {_days(paid['days'])} من {paid['of']}"
