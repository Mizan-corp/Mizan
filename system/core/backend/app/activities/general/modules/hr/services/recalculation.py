"""What changed since a month was calculated. Each entry keeps what it was calculated from: the salary, the
advances, deductions and bonuses, a digest of the month's attendance or, without it, the last day worked, the shift, and the shop's payroll rules. Submitting and approving compare
them with what is there now and refuse on any difference (`refuse_if_changed`), so an advance given after the
calculation can't leave the safe and be missing from the net. An approved month is paid as approved, whatever
changed since: the page only says what (`changed`), and the next month counts it. Whoever the calculation would put in
the month and has no pay in it is a change too, by the calculation's own choice of people; no later month pays them for
it, so that is said of a paid month as well."""
import hashlib
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError
from app.activities.general.modules.hr.services.payroll_engine import effective_settings, employee_shift
from app.platform.tenancy import clock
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
# A leave or an errand recorded with no time used to be counted as an absence. A month not yet approved that has one is
# calculated again, and says why; one recorded after the calculation is only a change of the attendance.
AWAY_COUNTED = "days_away_counted"
# The rules a salary is worked out by, as the settings screen names them. The default shift is in each one's shift.
RULES = {"records_attendance": "تسجيل الحضور", "days_in_month": "أيام العمل في الشهر", "paid_leave_days": "أيام الإجازة المدفوعة",
         "grace_period_minutes": "سماح التأخير", "late_penalty_multiplier": "خصم التأخير",
         "missing_checkout_penalty_hours": "خصم نسيان البصمة", "apply_missing_checkout_penalty": "خصم نسيان البصمة",
         "overtime_enabled": "العمل الإضافي", "weekend_paid": "العطلة الأسبوعية مدفوعة", "weekend_day": "يوم العطلة الأسبوعية",
         "day_start_hour": "بداية يوم الحضور"}
# After the approval only these are said: the next month counts them, but for a last day, which no month does unless
# this one is opened again. A new shift or rule is the next month's anyway.
AFTER_APPROVAL = ("salary", "advances", "advance", "deduction", "bonus", "left")


def _digest(days: list[dict] | None) -> str:
    return hashlib.md5("|".join(str(d[k]) for d in days or [] for k in DAY).encode(), usedforsecurity=False).hexdigest()


def _shift(emp: dict, days: list[dict] | None, shifts_map: dict, cfg: dict) -> str | None:
    """The hours an employee's days are counted by, as written: their shift, else the default one, and the shift of
    any day given another."""
    default = (cfg["default_shift_start_hour"], cfg["default_shift_end_hour"])
    own = employee_shift(emp, shifts_map) or ("-".join(default) if None not in default else None)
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


def last_day(left_on, month: str) -> str | None:
    """The last day worked, when `month` isn't paid to its end because of it."""
    from app.activities.general.modules.hr.services.payroll import month_range

    return left_on.isoformat() if left_on and left_on < month_range(month)[1] - timedelta(days=1) else None


def calculated_from(emp: dict, records: list[dict], days: list[dict] | None, settings: dict, shifts_map: dict, basis: str,
                    month: str) -> dict:
    """What an entry is calculated from, as it is kept on it (JSON)."""
    by_attendance = basis == "attendance"
    return {"salary": str(Decimal(str(emp["monthly_salary"] or 0))), "attendance": _digest(days) if by_attendance else None,
            "shift": _shift(emp, days, shifts_map, effective_settings(settings)) if by_attendance else None,
            "lateness": [bool(emp["ignore_lateness"]), emp["max_lateness_before_overtime_cancellation"]] if by_attendance else None,
            "hired": emp["hire_date"].isoformat() if emp["hire_date"] else None,
            "left": last_day(emp["left_on"], month) if basis == "full" else None, "rules": _rules(settings, basis),
            "records": [{"id": str(r["id"]), "kind": r["kind"], "amount": str(r["amount"]), "date": r["date"].isoformat(),
                         "note": r["note"], **({"shift": r["shift"]} if r.get("shift") else {})} for r in records]}


def taken(record: dict) -> Decimal:
    """How much of a kept record the pay takes: all of it, but for a shift's shortage it doesn't cover (`leave_out`)."""
    return Decimal(record.get("taken", record["amount"]))


def total(source: dict | None, kind: str) -> Decimal:
    return sum((taken(r) for r in (source or {}).get("records", ()) if r["kind"] == kind), Decimal("0"))


def of_shifts(source: dict | None, kind: str) -> Decimal:
    """What of that total is about shifts' shortages (shortages.py): it changes with their decision, never by hand."""
    return total({"records": [r for r in (source or {}).get("records", ()) if r.get("shift")]}, kind)


def leave_out(source: dict | None, over: Decimal) -> Decimal:
    """The deductions are this much more than the pay: its shifts' shortages give way, the last of them first, and each keeps
    how much of it is `taken`. How much gave way."""
    left = over
    for r in reversed([r for r in (source or {}).get("records", ()) if r.get("shift") and r["kind"] == "deduction"]):
        r.pop("taken", None)
        if cut := min(left, Decimal(r["amount"])):
            r["taken"], left = str(Decimal(r["amount"]) - cut), left - cut
    return over - left


def left_out(source: dict | None) -> Decimal:
    return sum((Decimal(r["amount"]) - taken(r) for r in (source or {}).get("records", ())), Decimal("0"))


def counted(source: dict) -> list[dict]:
    """The records as the pay took them, for its papers: the shifts' shortages come after the other deductions."""
    return sorted(({**r, "amount": str(taken(r))} for r in source["records"] if taken(r)), key=lambda r: bool(r.get("shift")))


def _compare(entry: dict, now: dict) -> list[dict]:
    before, out = entry["calculated_from"], []
    salary = Decimal(before["salary"]) if before else entry["base_salary"]
    if salary != Decimal(now["salary"]):
        out.append({"what": "salary", "from": str(salary), "to": now["salary"]})
    if (before or {}).get("left") != now["left"]:
        out.append({"what": "left", "to": now["left"]})
    if before is None:  # calculated before entries kept this: the advances' total is what can be compared
        if (entry["advances"] or 0) != total(now, "advance"):
            out.append({"what": "advances", "from": str(entry["advances"] or 0), "to": str(total(now, "advance"))})
        return out
    # One of nothing: a shortage the month's pay covered nothing of, when it was approved.
    was, is_ = ({(r["id"], Decimal(r["amount"])): r for r in side["records"] if Decimal(r["amount"])} for side in (before, now))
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


def _same_days(before: dict | None, now: dict) -> bool:
    """The attendance is what the entry was calculated from, as far as is known: the old ones didn't keep it."""
    return not (before or {}).get("attendance") or before["attendance"] == now["attendance"]


def _rules_changed(before: dict | None, now: dict) -> set[str]:
    was, is_ = (before or {}).get("rules"), now["rules"]
    if was is None:
        return set()
    if was["records_attendance"] != is_["records_attendance"]:
        return {"records_attendance"}
    return {k for k in was.keys() & is_.keys() if was[k] != is_[k]}


async def changed(db: AsyncSession, period: dict | None, month: str) -> dict:
    """`changed`: each employee something changed for after the calculation, and what, those with no pay in the month
    among them; `changed_rules`: the shop's rules changed since, until the month is approved."""
    people, rules, _ = await _changed(db, period, month)
    return {"changed": people, "changed_rules": rules}


async def _changed(db: AsyncSession, period: dict | None, month: str) -> tuple[list[dict], list[str], dict]:
    """The people, the rules and the records compared (payroll.load_records)."""
    from app.activities.general.modules.hr.services import payroll

    if not period or not period.get("id"):
        return [], [], {}
    entries = (await db.execute(text("""
        SELECT pe.employee_id, pe.base_salary, pe.advances, pe.calculated_from, pe.daily_breakdown::text LIKE :twice AS taken_twice, e.name, e.monthly_salary, e.shift_schedule,
               EXISTS (SELECT 1 FROM hr_attendance a WHERE a.tenant_id = :tid AND a.employee_id = pe.employee_id AND a.status IN ('leave', 'mission')
                         AND a.check_in IS NULL AND a.check_out IS NULL
                         AND (pe.daily_breakdown @> jsonb_build_array(jsonb_build_object('date', to_char(a.work_date, 'YYYY-MM-DD'), 'status', 'absent'))
                              OR a.status = 'mission' AND pe.daily_breakdown @> jsonb_build_array(jsonb_build_object('date', to_char(a.work_date, 'YYYY-MM-DD'), 'status', 'weekend')))
                      ) AS away_left_out,
               e.shift_id, e.hire_date, e.left_on, e.ignore_lateness, e.max_lateness_before_overtime_cancellation
        FROM hr_payroll_entries pe JOIN hr_employees e ON e.id = pe.employee_id
        WHERE pe.tenant_id = :tid AND pe.period_id = :p ORDER BY e.name
    """), {"tid": bound_tenant_id(), "p": period["id"], "twice": f"%{TAKEN_TWICE}%"})).mappings().all()
    paid, approved = {e["employee_id"] for e in entries}, period["status"] in payroll.LOCKED_STATUSES
    if approved:  # by what it was paid by, whatever the shop does today; a pay that doesn't say was of the hours recorded
        by = "full" if any(((e["calculated_from"] or {}).get("rules") or {}).get("records_attendance") is False for e in entries) else "attendance"
        missing = await _not_in_it(db, month, by, paid, approved)
    if period["status"] == "paid":
        return missing, [], {}
    records = await payroll.load_records(db, month)
    settings, shifts_map = await payroll.load_hr_settings(db), await payroll.load_shifts_map(db)
    basis = await payroll.pay_basis(db, settings, month)
    attendance = await payroll.load_attendance_by_employee(db, month) if basis == "attendance" else {}
    out, rules = [], set()
    for e in entries:
        now = calculated_from(e, records.get(e["employee_id"], []), attendance.get(e["employee_id"]), settings, shifts_map, basis, month)
        if changes := [c for c in _compare(dict(e), now) if not approved or c["what"] in AFTER_APPROVAL]:
            out.append({"employee_id": str(e["employee_id"]), "name": e["name"], "changes": changes})
        if not approved:
            rules |= _rules_changed(e["calculated_from"], now) | ({COUNTED_ONCE} if e["taken_twice"] else set()) | ({AWAY_COUNTED} if e["away_left_out"] and _same_days(e["calculated_from"], now) else set())
    out += missing if approved else await _not_in_it(db, month, basis, paid, approved)
    return out, [k for k in (*RULES, COUNTED_ONCE, AWAY_COUNTED) if k in rules], records


async def _not_in_it(db: AsyncSession, month: str, basis: str, paid: set, approved: bool) -> list[dict]:
    """Whom calculating the month would take (payroll.load_month_employees), and has no pay in it (`paid`): added or
    back at work since, or their start date or last day was written after. Of an approved month, less those nothing says
    worked in it: added after it with no start date, or away all of it by what was recorded when they came back."""
    from app.activities.general.modules.hr.services.payroll import load_month_employees, month_range

    missing = {e["id"]: e for e in await load_month_employees(db, month, basis) if e["id"] not in paid}
    if not missing:
        return []
    start, end = month_range(month)
    known = {r["id"]: r for r in (await db.execute(text("""
        SELECT e.id, (e.created_at AT TIME ZONE CAST(:zone AS text))::date < :end AS by_then,
               COALESCE(bool_or(b.day >= :start), FALSE) AS back,
               COALESCE(bool_or(b.day >= :end AND COALESCE(b.last_day < :start, TRUE)), FALSE) AS away
        FROM hr_employees e LEFT JOIN LATERAL (
            SELECT (a.created_at AT TIME ZONE CAST(:zone AS text))::date AS day,
                   COALESCE(CAST(a.details->'left_on'->>'from' AS date),
                            (SELECT max(s.created_at AT TIME ZONE CAST(:zone AS text))::date FROM hr_audit_log s
                              WHERE s.tenant_id = :tid AND s.entity_type = 'employee' AND s.entity_id = a.entity_id
                                AND s.action_type = 'stop' AND s.created_at < a.created_at)) AS last_day
            FROM hr_audit_log a
            WHERE a.tenant_id = :tid AND a.entity_type = 'employee' AND a.entity_id = e.id::text AND a.action_type = 'start') b ON TRUE
        WHERE e.tenant_id = :tid AND e.id = ANY(:ids) GROUP BY e.id, e.created_at"""),
        {"tid": bound_tenant_id(), "ids": list(missing), "start": start, "end": end, "zone": clock.TZ_NAME})).mappings()}
    out = []
    for who, e in missing.items():
        if approved and (known[who]["away"] or not (e["hire_date"] or known[who]["by_then"])):
            continue
        if e["left_on"] and not approved:
            change = {"what": "left", "to": e["left_on"].isoformat()}
        else:
            change = {"what": "missing", "hired": e["hire_date"].isoformat() if e["hire_date"] else None, "back": known[who]["back"]}
        out.append({"employee_id": str(who), "name": e["name"], "changes": [change]})
    return out


OTHER = {"attendance": "الحضور", "lateness": "إعدادات التأخير بتاعته", "hired": "تاريخ التعيين"}


def _say(c: dict) -> str:
    if c["what"] == "salary":
        return f"المرتب كان {Decimal(c['from']):,.2f} وبقى {Decimal(c['to']):,.2f}"
    if c["what"] == "missing":
        return "رجع الشغل بعد الحساب" if c["back"] else "اتضاف بعد الحساب" + ("" if c["hired"] else "، ومن غير تاريخ تعيين")
    if c["what"] == "shift":
        return f"الوردية كانت {c['from'] or 'مش محددة'} وبقت {c['to'] or 'مش محددة'}"
    if c["what"] in OTHER:
        return OTHER[c["what"]]
    if c["what"] == "advances":
        return f"السلف كانت {Decimal(c['from']):,.2f} وبقت {Decimal(c['to']):,.2f}"
    if c["what"] == "left" and not c["to"]:
        return "رجع الشغل"
    iso = c["to"] if c["what"] == "left" else c["date"]
    day = f"{int(iso[8:10])} {MONTHS[int(iso[5:7]) - 1]}"
    if c["what"] == "left":
        return f"آخر يوم شغل {day}"
    return f"{KINDS[c['what']]} {Decimal(c['amount']):,.2f} بتاريخ {day}" + (" اتشالت" if c["change"] == "removed" else "")


async def refuse_if_changed(db: AsyncSession, period: dict, month: str) -> dict:
    """The records the month was compared by. An advance can be given while the caller decides, so it goes by these
    and doesn't read them again."""
    people, rules, records = await _changed(db, period, month)
    if people or rules:
        said = [f"إعداد «{name}»" for name in dict.fromkeys(RULES[k] for k in rules if k in RULES)]
        said += ["خصم نسيان البصمة بقى بيتحسب مرة واحدة"] if COUNTED_ONCE in rules else []
        said += ["الإجازة والمأمورية من غير وقت بقوا بيتحسبوا"] if AWAY_COUNTED in rules else []
        said += [f"{p['name']} ({'، '.join(_say(c) for c in p['changes'])})" for p in people[:NAMED]]
        more = f" و{len(people) - NAMED} كمان" if len(people) > NAMED else ""
        raise ConflictError(f"في حاجة اتغيرت بعد الحساب: {'، '.join(said)}{more}. احسب تاني.")
    return records
