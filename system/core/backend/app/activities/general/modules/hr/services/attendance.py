"""HR Attendance domain services.

The attendance file (attendance_file.py reads it): whose each day is, and which days are written.
"""
from __future__ import annotations

import asyncio
import hashlib
from collections import defaultdict
from datetime import UTC
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.hr.services import attendance_file, employee_branches
from app.activities.general.modules.hr.services.audit import audit
from app.activities.general.modules.hr.services.day_notes import status_word
from app.activities.general.modules.hr.services.payroll import LOCKED_STATUSES, hr_settings, load_shifts_map, month_of
from app.activities.general.modules.hr.services.payroll_engine import default_shift_of, employee_shift, parse_shift
from app.activities.general.modules.hr.services.shift_words import shift_of
from app.activities.general.modules.hr.services.slip import days_of
from app.framework import idempotency
from app.platform.imports.reader import MAX_BYTES, FileProblem
from app.platform.imports.spec import Msg
from app.platform.imports.values import normalize_name
from app.platform.tenancy.context import bound_tenant_id

SHOWN = 20  # what is wrong with a file, up to this many lines; the rest are counted
BATCH = 1000  # a device gives every punch it ever kept, each time


class _People:
    """The shop's employees, by the code or the name a file gives them."""

    def __init__(self, rows):
        self.codes = {r["emp_code"]: r["id"] for r in rows if r["emp_code"]}
        self.numbers, self.names = defaultdict(set), defaultdict(set)
        for r in rows:
            if r["emp_code"]:
                self.numbers[r["emp_code"].lstrip("0")].add(r["id"])
            if r["is_active"]:
                self.names[self._plain(r["name"])].add(r["id"])

    @staticmethod
    def _plain(name: str) -> str:
        return normalize_name(name).replace(" ", "")

    def find(self, code: str, name: str):
        """The employee, or what to say. A device writes 12 as 00000012; a name two of them have names neither."""
        same = self.numbers.get(code.lstrip("0"), ()) if code else ()
        named = self.names.get(self._plain(name), ()) if name else ()
        if code in self.codes:
            return self.codes[code], None
        if len(same) == 1:
            return next(iter(same)), None
        if len(named) == 1:
            return next(iter(named)), None
        who = " ".join(x for x in (name, code) if x)
        if len(named) > 1:
            return None, Msg(f"أكتر من موظف اسمه «{name}»: اكتب كوده في الملف.", f"More than one employee is called “{name}”: write their code in the file.")
        return None, Msg(f"مفيش موظف هنا باسم أو كود «{who}».", f"No employee here has the name or code “{who}”.")


def _day_words(first, last, status: str, lang: str) -> str:
    """What a day has: «حضور 09:10 من غير انصراف», «إجازة»."""
    came, went = (t and f"{t:%H:%M}" for t in (first, last))
    if lang == "en":
        times = f"{came} to {went}" if came and went else f"{came} with no check-out" if came else f"{went} with no check-in" if went else ""
    else:
        times = f"حضور {came} وانصراف {went}" if came and went else f"حضور {came} من غير انصراف" if came else f"انصراف {went} من غير حضور" if went else ""
    word = "" if times and status == "present" else status_word(status, lang)
    return (", " if lang == "en" else "، ").join(x for x in (word, times) if x)


def _kept(name: str, on, day: tuple, given: tuple, lang: str) -> str:
    when, now, says = f"{shift_of(on, None, None, lang)} {on.year}", _day_words(*day, lang), _day_words(*given, lang)
    return f"{name}, {when}: recorded {now}; the file says {says}." if lang == "en" else f"{name}، {when}: المسجّل {now}، وفي الملف {says}."


def _shown(lines: list[str], lang: str, ar: str, en: str) -> list[str]:
    more = len(lines) - SHOWN
    return lines if more <= 0 else [*lines[:SHOWN], en.format(more) if lang == "en" else ar.format(more)]


def _not_yours(elsewhere: dict, own: int, branches: int, lang: str) -> list[str]:
    """What a branch's manager doesn't bring in: other branches' people, counted and never named, and their own days."""
    said, days, people = [], days_of(sum(elsewhere.values()), lang), len(elsewhere)
    if people and lang == "en":
        said.append(f"{days} of {people} {'employee' if people == 1 else 'employees'} who {'isn' if people == 1 else 'aren'}'t in your {'branch' if branches == 1 else 'branches'}.")
    elif people:
        who = "لموظف واحد" if people == 1 else "لموظفين اتنين" if people == 2 else f"لـ{people} {'موظفين' if people <= 10 else 'موظف'}"
        said.append(f"{days} {who} مش في {'فرعك' if branches == 1 else 'فروعك'}.")
    if own and lang == "en":
        said.append(f"{days_of(own, lang)} of your own: have someone else import the file to bring {'it' if own == 1 else 'them'} in.")
    elif own:
        said.append(f"{days_of(own, lang)} ليك إنت: خلّي حد تاني يستورد الملف عشان {'يدخل' if own == 1 else 'يدخلوا' if own == 2 else 'تدخل'}.")
    return said


async def import_attendance_csv_stream(db: AsyncSession, content: bytes, user=None, filename: str = "", lang: str = "ar",
                                       *, check: bool = False, attempt: UUID | None = None) -> dict[str, Any]:
    """Writes the days of an attendance file (CSV or Excel). Days saved by hand (edited) are kept, and days in
    a month whose payroll is approved or paid are refused (listed in the errors). A file adds to a recorded day and never takes
    from it (`joined`): the days it says otherwise of are in `kept`, for a person to decide. Whoever works in some branches only
    brings in those branches' people, by the branch each was in on the day, and not themself (`not_yours`). The import is
    one row of the HR audit log (how many days were added, updated and skipped). `check`: the same answer, and nothing is saved.
    `attempt`: the same one sent again (a double click) waits for the first and gets its answer."""
    if len(content) > MAX_BYTES:
        raise HTTPException(400, "الملف أكبر من 5 ميجابايت" if lang == "ar" else "The file is larger than 5 MB")
    sent = None if check else idempotency.key_of(None, attempt)
    before = await idempotency.claim(db, "hr.attendance.import", sent, {"file": hashlib.sha256(content).hexdigest()}, getattr(user, "id", None))
    if before is not None:
        return before
    cfg = await hr_settings(db)
    try:
        days, problems, skipped = await asyncio.to_thread(attendance_file.read, content, filename, cfg["day_start_hour"])
    except FileProblem as e:
        raise HTTPException(400, e.message if lang == "ar" else e.message_en) from None
    theirs = await employee_branches.limits(db, user)
    moves = {} if theirs.everything else await employee_branches.moves(db)
    employees = (await db.execute(text("SELECT id, emp_code, name, is_active, shift_id, shift_schedule, user_id FROM hr_employees WHERE tenant_id = :tid"),
                                  {"tid": bound_tenant_id()})).mappings().all()
    people, listed = _People(employees), await load_shifts_map(db)
    shifts = {e["id"]: parse_shift(employee_shift(e, listed), listed, default_shift_of(cfg)) for e in employees}

    found: list[tuple] = []
    month_locked: dict[str, bool] = {}
    said: dict[str, Msg] = {}  # one line for an employee or a month, however many days it left out
    me = None if theirs.everything else {e["id"] for e in employees if e["user_id"] == user.id}
    elsewhere, own = defaultdict(int), 0
    for day in days:
        employee, problem = people.find(day.code, day.name)
        if problem:
            said[problem.ar] = problem
            continue
        if not theirs.cover(employee_branches.branch_on(moves.get(employee, []), day.on)):
            elsewhere[employee] += 1
            continue
        if me and employee in me:
            own += 1
            continue
        month = month_of(day.on)
        if month not in month_locked:
            # FOR SHARE: the month can't be approved while this import is writing into it.
            status = (await db.execute(text("SELECT status FROM hr_payroll_periods WHERE tenant_id = :tid AND month=:m FOR SHARE"),
                                       {"tid": bound_tenant_id(), "m": month})).scalar_one_or_none()
            month_locked[month] = status in LOCKED_STATUSES
        if month_locked[month]:
            said[month] = Msg(f"رواتب شهر {month} معتمدة أو مصروفة — لم تُستورد أيامه", f"The salaries of {month} are approved or paid: its days weren't imported")
            continue

        # Wall-clock times marked UTC, as the payroll engine reads them (it drops the zone).
        first, last = (t and t.replace(tzinfo=UTC) for t in day.times(shifts[employee]))
        found.append(((employee, day.on), (first, last, day.status)))

    # One file at a time: two together would each add to the day as it was before the other.
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"hr-attendance:{bound_tenant_id()}"})
    recorded: dict[tuple, tuple] = {}
    by_hand: set[tuple] = set()
    for at in range(0, len(found), BATCH):
        some = [key for key, _ in found[at:at + BATCH]]
        for r in (await db.execute(text("""
            SELECT employee_id, work_date, check_in, check_out, status, edited FROM hr_attendance
            WHERE tenant_id = :tid AND (employee_id, work_date) IN (SELECT * FROM unnest(CAST(:e AS uuid[]), CAST(:d AS date[]))) FOR UPDATE
        """), {"tid": bound_tenant_id(), "e": [e for e, _ in some], "d": [d for _, d in some]})).mappings():
            key = r["employee_id"], r["work_date"]
            recorded[key] = r["check_in"], r["check_out"], r["status"]
            if r["edited"]:
                by_hand.add(key)

    write: dict[tuple, tuple] = {}
    kept: dict[tuple, str] = {}
    names = {e["id"]: e["name"] for e in employees}
    for key, given in found:
        was = write.get(key) or recorded.get(key)
        if key in by_hand:
            continue
        *day, otherwise = attendance_file.joined(was, given) if was else (*given, False)
        if tuple(day) != was:
            write[key] = tuple(day)
        if otherwise:
            kept[key] = _kept(names[key[0]], key[1], day, given, lang)

    added = updated = 0
    rows = [{"e": e, "d": d, "ci": ci, "co": co, "st": st} for (e, d), (ci, co, st) in write.items()]
    for at in range(0, len(rows), BATCH):
        some = rows[at:at + BATCH]
        # A day saved by hand meanwhile stays.
        new = (await db.execute(text("""
            INSERT INTO hr_attendance (employee_id, work_date, check_in, check_out, status)
            SELECT * FROM unnest(CAST(:e AS uuid[]), CAST(:d AS date[]), CAST(:ci AS timestamptz[]), CAST(:co AS timestamptz[]), CAST(:st AS text[]))
            ON CONFLICT (employee_id, work_date) DO UPDATE SET check_in = EXCLUDED.check_in, check_out = EXCLUDED.check_out, status = EXCLUDED.status
            WHERE hr_attendance.edited IS NOT TRUE
              AND (hr_attendance.check_in, hr_attendance.check_out, hr_attendance.status) IS DISTINCT FROM (EXCLUDED.check_in, EXCLUDED.check_out, EXCLUDED.status)
            RETURNING xmax = 0
        """), {k: [r[k] for r in some] for k in ("e", "d", "ci", "co", "st")})).scalars().all()
        added += sum(new)
        updated += len(new) - sum(new)
    skipped += len(days) - added - updated

    if (added or updated) and not check:
        await audit(db, "import", "attendance", None, getattr(user, "id", None), "استيراد حضور من ملف",
                    {"added": added, "updated": updated, "skipped": skipped, "months": sorted(month_locked)})
    answer = {
        "saved": not check,
        "added": added,
        "updated": updated,
        "skipped": skipped,
        "errors": _shown([getattr(m, lang) for m in (*said.values(), *problems)], lang, "و{} سطر كمان", "and {} more"),
        "kept": _shown([kept[key] for key in sorted(kept, key=lambda k: k[1], reverse=True)], lang, "و{} يوم كمان", "and {} more"),
        "not_yours": [] if theirs.everything else _not_yours(elsewhere, own, len(theirs.warehouses), lang),
        "total": added + updated + skipped,
    }
    await idempotency.remember(db, "hr.attendance.import", sent, answer)
    await (db.rollback() if check else db.commit())
    return answer
