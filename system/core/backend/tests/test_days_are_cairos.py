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
DAY = r"(?:\.date\(|\.strftime\(|\.year\b|\.month\b|\.day\b|\.isoformat\(\)\[|\.replace\((?:month|day|hour)=|:%)"
MACHINES = re.compile("|".join((
    r"\bdate\.today\(", r"\bdatetime\.today\(", r"\bdatetime\.now\(\)",
    rf"\bdatetime\.(?:utcnow\(\)|now\((?:tz=)?{UTC}\))\s*{DAY}",
    rf"\bctx\.now\s*{DAY}",  # when sample data is made
    r"\bdate_trunc\(\s*['\"](?:day|week|month|quarter|year)['\"],\s*[\w.]+_at\s*\)",
    rf"time\.min,\s*(?:tzinfo=)?{UTC}\b",
    r"\bcurrent_date\b", r"\bnow\(\)::date\b",
    r"_at\)?(?:\.date\(\)|\.strftime\(|\.isoformat\(\)\[|:%)",  # a stored moment, which the database gives in UTC
)), re.IGNORECASE)
# A name given the machine's moment earlier in the file, or handed one: `now = datetime.now(UTC)` … `now.date()`.
GIVEN = re.compile(rf"\b(\w+)(?:: *datetime)? *= *datetime\.(?:utcnow\(\)|now\((?:tz=)?{UTC}\))|\b(now): *datetime\b")


def _times(code: str) -> int:
    names = {a or b for a, b in GIVEN.findall(code)}
    later = [rf"\b{name}(?: *[-+] *timedelta\([^()]*\)\))? *{DAY}" for name in names]
    return len(MACHINES.findall(code)) + sum(len(re.findall(name, code)) for name in later)


# What is left, how many times and why. This list only shrinks.
LEFT = {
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
                n = _times(file.read_text(encoding="utf-8"))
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
                 "updated_at.date().isoformat()", "(price.decided_at or price.created_at).date()", "f'{shift.started_at:%Y-%m-%d}'",
                 "datetime.now(UTC).replace(day=1, hour=0)", "func.date_trunc('week', Tenant.created_at)", "date_trunc('day', s.created_at)",
                 "now = datetime.now(UTC)\nday = now.date()", "since = datetime.now(UTC)\nf'{since:%Y-%m}'", "def ref(now: datetime):\n    return f'{now:%Y%m}'",
                 "now = datetime.now(UTC)\nstart = (now - timedelta(weeks=3)).replace(hour=0)", "ctx.now.date()"):
        assert _times(line) == 1, line
    for line in ("clock.today()", "clock.now().date()", "datetime.now(UTC)", "datetime.now(TZ).date()", "clock.local_date(row.created_at)",
                 "row.created_at.astimezone(TZ).date()", "row.created_at.isoformat()", "created_at >= now() - interval '1 day'",
                 "now = clock.now()\nday = now.date()", "now = datetime.now(UTC)\nday = clock.local_date(now)", "now = datetime.now(UTC)\nlate = now - timedelta(days=1)",
                 "date_trunc('hour', created_at, 'UTC')", "date_trunc('week', timezone(:tz, created_at))"):
        assert _times(line) == 0, line
