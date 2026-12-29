"""A day, a month or a year on the servers is the workspace's (app/platform/tenancy/clock.py), never the machine's.

The servers run in UTC, so from midnight to 2 am in Cairo (3 am in summer) the machine still says yesterday, and on the 1st
last month: a medicine whose last day was yesterday was sold (30 December 2026). Say `clock.today()`,
`clock.current_month()`, `clock.day_start(day)`, and `clock.local_date(moment)` for the day of a stored moment. In SQL, bind
the day: `CAST(:today AS date)`. A moment kept as a moment stays `datetime.now(UTC)`. Reads the source, no database.
"""
import re
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
CODE = ("system/core/backend/app", "system/erp/backend", "website/backend", "owner/backend", "admin/backend")
UTC = r"(?:datetime\.)?(?:timezone\.)?(?:UTC|utc)"
DAY = r"(?:\.date\(|\.strftime\(|\.year\b|\.month\b|\.day\b|\.isoformat\(\)\[|:%)"
MACHINES = re.compile("|".join((
    r"\bdate\.today\(", r"\bdatetime\.today\(", r"\bdatetime\.now\(\)",
    rf"\bdatetime\.(?:utcnow\(\)|now\((?:tz=)?{UTC}\))\s*{DAY}",
    rf"time\.min,\s*(?:tzinfo=)?{UTC}\b",
    r"\bcurrent_date\b", r"\bnow\(\)::date\b",
    rf"_at\)?(?:\.date\(\)|\.strftime\(|\.isoformat\(\)\[|:%)",  # a stored moment, which the database gives in UTC
)), re.IGNORECASE)

# What is left, how many times and why. This list only shrinks.
LEFT = {
    # On top of #795, which renames the module: the beds' days, the summary's day, a prescription's
    # number and the sample appointments' day.
    r"healthcare/modules/(healthcare_)?clinic/router\.py": 4,
    r"healthcare/modules/(healthcare_)?clinic/seed\.py": 1,
    r"dental/seed\.py": 1,
    # A prototype's samples, which #801 deletes.
    r"healthcare/seeder\.py": 2,
    # A column's default in the database that nothing relies on: every insert names its day.
    r"finance/models/expense\.py": 1,
    r"hr/models/hr_advance\.py": 1,
}


def _found() -> Counter:
    out = Counter()
    for root in CODE:
        for file in (REPO / root).rglob("*.py"):
            if {"tests", "node_modules", ".venv"}.isdisjoint(file.parts) and file.name != "migrations.py":
                n = len(MACHINES.findall(file.read_text(encoding="utf-8")))
                if n:
                    out[file.relative_to(REPO).as_posix()] = n
    return out


def test_no_day_is_the_machines():
    wrong = {file: n for file, n in _found().items() if n > sum(k for path, k in LEFT.items() if re.search(path + "$", file))}
    assert wrong == {}, "take the day from app/platform/tenancy/clock.py: " + str(wrong)


def test_what_is_left_is_still_there():
    found = _found()
    done = [path for path, n in LEFT.items() if (REPO / CODE[0]).exists()
            and any(re.search(path + "$", f.relative_to(REPO).as_posix()) for f in (REPO / CODE[0]).rglob(path.rsplit("/", 1)[-1].replace("\\", "")))
            and sum(k for file, k in found.items() if re.search(path + "$", file)) < n]
    assert done == [], "mended: take it off the list"


def test_the_ways_it_is_written_are_caught():
    for line in ("date.today()", "dt.date.today()", "datetime.now().strftime('%Y%m%d')", "f'{datetime.now():%Y%m%d}'", "datetime.now(UTC).date()",
                 "datetime.now(timezone.utc).strftime('%Y-%m')", "datetime.now(UTC).year", "f'{datetime.now(UTC):%Y}'", "datetime.utcnow().date()",
                 "datetime.combine(day, time.min, tzinfo=UTC)", "expiry_date >= CURRENT_DATE", "func.current_date()", "now()::date",
                 "updated_at.date().isoformat()", "(price.decided_at or price.created_at).date()", "f'{shift.started_at:%Y-%m-%d}'"):
        assert MACHINES.search(line), line
    for line in ("clock.today()", "clock.now().date()", "datetime.now(UTC)", "datetime.now(TZ).date()", "clock.local_date(row.created_at)",
                 "row.created_at.astimezone(TZ).date()", "row.created_at.isoformat()", "created_at >= now() - interval '1 day'"):
        assert not MACHINES.search(line), line
