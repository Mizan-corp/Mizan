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

from app.activities.general.modules.hr.services import attendance_file
from app.activities.general.modules.hr.services.audit import audit
from app.activities.general.modules.hr.services.payroll import LOCKED_STATUSES, hr_settings, load_shifts_map, month_of
from app.activities.general.modules.hr.services.payroll_engine import default_shift_of, employee_shift, parse_shift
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


async def import_attendance_csv_stream(db: AsyncSession, content: bytes, user=None, filename: str = "", lang: str = "ar",
                                       *, check: bool = False, attempt: UUID | None = None) -> dict[str, Any]:
    """Writes the days of an attendance file (CSV or Excel). Days saved by hand (edited) are kept, and days in
    a month whose payroll is approved or paid are refused (listed in the errors). The import is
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
    employees = (await db.execute(text("SELECT id, emp_code, name, is_active, shift_id, shift_schedule FROM hr_employees WHERE tenant_id = :tid"),
                                  {"tid": bound_tenant_id()})).mappings().all()
    people, listed = _People(employees), await load_shifts_map(db)
    shifts = {e["id"]: parse_shift(employee_shift(e, listed), listed, default_shift_of(cfg)) for e in employees}

    write: dict[tuple, dict] = {}
    month_locked: dict[str, bool] = {}
    said: dict[str, Msg] = {}  # one line for an employee or a month, however many days it left out
    for day in days:
        employee, problem = people.find(day.code, day.name)
        if problem:
            said[problem.ar] = problem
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
        write[employee, day.on] = {"e": employee, "d": day.on, "ci": first, "co": last, "st": day.status}

    added = updated = 0
    rows = list(write.values())
    for at in range(0, len(rows), BATCH):
        some = rows[at:at + BATCH]
        # A day saved by hand stays, and so does one the file says nothing new about.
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
    lines = [getattr(m, lang) for m in (*said.values(), *problems)]
    more = len(lines) - SHOWN
    if more > 0:
        lines = [*lines[:SHOWN], f"و{more} سطر كمان" if lang == "ar" else f"and {more} more"]
    answer = {
        "saved": not check,
        "added": added,
        "updated": updated,
        "skipped": skipped,
        "errors": lines,
        "total": added + updated + skipped,
    }
    await idempotency.remember(db, "hr.attendance.import", sent, answer)
    await (db.rollback() if check else db.commit())
    return answer
