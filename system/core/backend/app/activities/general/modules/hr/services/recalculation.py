"""What changed since a month was calculated. Each entry keeps what it was calculated from: the salary, the
advances, deductions and bonuses, a digest of the month's attendance, the shift, and the shop's payroll rules. Submitting and approving compare
them with what is there now and refuse on any difference (`refuse_if_changed`), so an advance given after the
calculation can't leave the safe and be missing from the net. An approved month is paid as approved, whatever
changed since: the page only says what (`changed`), and the next month counts it."""
import hashlib
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError
from app.activities.general.modules.hr.services.payroll_engine import effective_settings, employee_shift
from app.platform.tenancy.context import bound_tenant_id

MONTHS = ("يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر")
KINDS = {"advance": "سلفة", "deduction": "خصم", "bonus": "مكافأة"}
# What the engine reads of a day; who edited it and why doesn't change the pay.
DAY = ("work_date", "check_in", "check_out", "status", "edited", "excuse_no_late", "excuse_no_early",
       "excuse_allow_overtime", "shift_override")
NAMED = 3
# What a day's note said when a missed check-out took the shop's hours twice: off the day and off the pay. A month not yet
# approved that has one is calculated again, and is told so by COUNTED_ONCE among its changed rules: the shop's own setting is
# as it was.
TAKEN_TWICE = "افتراض خروج مبكر"
COUNTED_ONCE = "missed_punch_counted_once"
# The rules a salary is worked out by, as the settings screen names them. The default shift is in each one's shift.
RULES = {"records_attendance": "تسجيل الحضور", "days_in_month": "أيام العمل في الشهر", "paid_leave_days": "أيام الإجازة المدفوعة",
         "grace_period_minutes": "سماح التأخير", "late_penalty_multiplier": "خصم التأخير",
         "missing_checkout_penalty_hours": "خصم نسيان البصمة", "apply_missing_checkout_penalty": "خصم نسيان البصمة",
         "overtime_enabled": "العمل الإضافي", "weekend_paid": "العطلة الأسبوعية مدفوعة", "weekend_day": "يوم العطلة الأسبوعية",
         "day_start_hour": "بداية يوم الحضور"}
# After the approval only these are said: the next month counts them. A new shift or rule is the next month's anyway.
NEXT_MONTHS = ("salary", "advances", "advance", "deduction", "bonus")


def _digest(days: list[dict] | None) -> str:
    return hashlib.md5("|".join(str(d[k]) for d in days or [] for k in DAY).encode(), usedforsecurity=False).hexdigest()


def _shift(emp: dict, days: list[dict] | None, shifts_map: dict, cfg: dict) -> str | None:
    """The hours an employee's days are counted by, as written: their shift, else the default one, and the shift of
    any day given another."""
    default = (cfg["default_shift_start_hour"], cfg["default_shift_end_hour"])
    own = employee_shift(emp, shifts_map) or ("-".join(f"{h:02d}:00" for h in default) if None not in default else None)
    others = {employee_shift({"shift_id": o, "shift_schedule": o}, shifts_map) for d in days or [] if (o := d["shift_override"])}
    return "، ".join([*([own] if own else []), *sorted(others - {own})]) or None


def _plain(value):
    return format(value.normalize(), "f") if isinstance(value, Decimal) else value


def _rules(settings: dict, basis: str) -> dict:
    """Whole salaries go by none of the rules: only that they are whole."""
    if basis == "full":
        return {"records_attendance": False}
    cfg = effective_settings(settings)
    return {"records_attendance": True, **{k: _plain(cfg[k]) for k in RULES if k != "records_attendance"}}


def calculated_from(emp: dict, records: list[dict], days: list[dict] | None, settings: dict, shifts_map: dict, basis: str) -> dict:
    """What an entry is calculated from, as it is kept on it (JSON)."""
    by_attendance = basis == "attendance"
    return {"salary": str(Decimal(str(emp["monthly_salary"] or 0))), "attendance": _digest(days) if by_attendance else None,
            "shift": _shift(emp, days, shifts_map, effective_settings(settings)) if by_attendance else None,
            "lateness": [bool(emp["ignore_lateness"]), emp["max_lateness_before_overtime_cancellation"]] if by_attendance else None,
            "hired": emp["hire_date"].isoformat() if emp["hire_date"] else None, "rules": _rules(settings, basis),
            "records": [{"id": str(r["id"]), "kind": r["kind"], "amount": str(r["amount"]), "date": r["date"].isoformat(),
                         "note": r["note"]} for r in records]}


def total(source: dict | None, kind: str) -> Decimal:
    return sum((Decimal(r["amount"]) for r in (source or {}).get("records", ()) if r["kind"] == kind), Decimal("0"))


def _compare(entry: dict, now: dict) -> list[dict]:
    before, out = entry["calculated_from"], []
    salary = Decimal(before["salary"]) if before else entry["base_salary"]
    if salary != Decimal(now["salary"]):
        out.append({"what": "salary", "from": str(salary), "to": now["salary"]})
    if before is None:  # calculated before entries kept this: the advances' total is what can be compared
        if (entry["advances"] or 0) != total(now, "advance"):
            out.append({"what": "advances", "from": str(entry["advances"] or 0), "to": str(total(now, "advance"))})
        return out
    was, is_ = ({(r["id"], Decimal(r["amount"])): r for r in side["records"]} for side in (before, now))
    for change, here, there in (("added", is_, was), ("removed", was, is_)):
        out += [{"what": r["kind"], "change": change, "amount": r["amount"], "date": r["date"]} for k, r in here.items() if k not in there]
    if before["attendance"] and now["attendance"]:
        if before["attendance"] != now["attendance"]:
            out.append({"what": "attendance"})
        if "rules" in before:  # entries calculated before they kept it
            if before["shift"] != now["shift"]:
                out.append({"what": "shift", "from": before["shift"], "to": now["shift"]})
            if before["lateness"] != now["lateness"]:
                out.append({"what": "lateness"})
    if "rules" in before and before["hired"] != now["hired"]:
        out.append({"what": "hired"})
    return out


def _rules_changed(before: dict | None, now: dict) -> set[str]:
    was, is_ = (before or {}).get("rules"), now["rules"]
    if was is None:
        return set()
    if was["records_attendance"] != is_["records_attendance"]:
        return {"records_attendance"}
    return {k for k in was.keys() & is_.keys() if was[k] != is_[k]}


async def changed(db: AsyncSession, period: dict | None, month: str) -> dict:
    """`changed`: of the month's entries, each employee something changed for after the calculation, and what;
    `changed_rules`: the shop's rules changed since, until the month is approved."""
    people, rules, _ = await _changed(db, period, month)
    return {"changed": people, "changed_rules": rules}


async def _changed(db: AsyncSession, period: dict | None, month: str) -> tuple[list[dict], list[str], dict]:
    """The people, the rules and the records compared (payroll.load_records)."""
    from app.activities.general.modules.hr.services import payroll

    if not period or not period.get("id") or period["status"] == "paid":
        return [], [], {}
    entries = (await db.execute(text("""
        SELECT pe.employee_id, pe.base_salary, pe.advances, pe.calculated_from, pe.daily_breakdown::text LIKE :twice AS taken_twice, e.name, e.monthly_salary, e.shift_schedule,
               e.shift_id, e.hire_date, e.ignore_lateness, e.max_lateness_before_overtime_cancellation
        FROM hr_payroll_entries pe JOIN hr_employees e ON e.id = pe.employee_id
        WHERE pe.tenant_id = :tid AND pe.period_id = :p ORDER BY e.name
    """), {"tid": bound_tenant_id(), "p": period["id"], "twice": f"%{TAKEN_TWICE}%"})).mappings().all()
    if not entries:
        return [], [], {}
    records = await payroll.load_records(db, month)
    settings, shifts_map = await payroll.load_hr_settings(db), await payroll.load_shifts_map(db)
    basis = await payroll.pay_basis(db, settings)
    attendance = await payroll.load_attendance_by_employee(db, month) if basis == "attendance" else {}
    approved = period["status"] in payroll.LOCKED_STATUSES
    out, rules = [], set()
    for e in entries:
        now = calculated_from(e, records.get(e["employee_id"], []), attendance.get(e["employee_id"]), settings, shifts_map, basis)
        if changes := [c for c in _compare(dict(e), now) if not approved or c["what"] in NEXT_MONTHS]:
            out.append({"employee_id": str(e["employee_id"]), "name": e["name"], "changes": changes})
        if not approved:
            rules |= _rules_changed(e["calculated_from"], now) | ({COUNTED_ONCE} if e["taken_twice"] else set())
    return out, [k for k in (*RULES, COUNTED_ONCE) if k in rules], records


OTHER = {"attendance": "الحضور", "lateness": "إعدادات التأخير بتاعته", "hired": "تاريخ التعيين"}


def _say(c: dict) -> str:
    if c["what"] == "salary":
        return f"المرتب كان {Decimal(c['from']):,.2f} وبقى {Decimal(c['to']):,.2f}"
    if c["what"] == "shift":
        return f"الوردية كانت {c['from'] or 'مش محددة'} وبقت {c['to'] or 'مش محددة'}"
    if c["what"] in OTHER:
        return OTHER[c["what"]]
    if c["what"] == "advances":
        return f"السلف كانت {Decimal(c['from']):,.2f} وبقت {Decimal(c['to']):,.2f}"
    day = f"{int(c['date'][8:10])} {MONTHS[int(c['date'][5:7]) - 1]}"
    return f"{KINDS[c['what']]} {Decimal(c['amount']):,.2f} بتاريخ {day}" + (" اتشالت" if c["change"] == "removed" else "")


async def refuse_if_changed(db: AsyncSession, period: dict, month: str) -> dict:
    """The records the month was compared by. An advance can be given while the caller decides, so it goes by these
    and doesn't read them again."""
    people, rules, records = await _changed(db, period, month)
    if people or rules:
        said = [f"إعداد «{name}»" for name in dict.fromkeys(RULES[k] for k in rules if k in RULES)]
        said += ["خصم نسيان البصمة بقى بيتحسب مرة واحدة"] if COUNTED_ONCE in rules else []
        said += [f"{p['name']} ({'، '.join(_say(c) for c in p['changes'])})" for p in people[:NAMED]]
        more = f" و{len(people) - NAMED} كمان" if len(people) > NAMED else ""
        raise ConflictError(f"في حاجة اتغيرت بعد الحساب: {'، '.join(said)}{more}. احسب تاني.")
    return records
