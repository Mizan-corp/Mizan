"""The attendance file: a day per row with its two times, as a shop writes it by hand, or a row per punch, as
fingerprint devices write it. Its titles are read in Arabic and in English, in the words the common devices use
(ZKTeco, Hikvision, Jibble); the file ZKTeco devices give by USB (`1_attlog.dat`) has none, and is known by its shape.
Nothing is written here: `read` says what each day is, and what couldn't be read."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from app.activities.general.modules.hr.services.payroll_engine import attendance_day
from app.platform.imports.reader import FileProblem, Table, read_table
from app.platform.imports.spec import Column, Msg
from app.platform.imports.values import clean_text, header_parts, normalize_header, to_ascii_digits
from app.platform.imports.workbook import template_xlsx

MAX_ROWS = 100_000  # a month of punches, not of customers
SAME_PRESS = timedelta(minutes=5)  # a finger pressed again on the way in isn't a check-out

# When a file has two titles of one column, the name written first here is the one read, if it has anything in it.
COLUMNS = [
    Column("emp_code", "كود الموظف", "Employee code", example="1001",
           help="الكود المكتوب قدام الموظف في صفحة الموظفين، ويكون هو رقمه على جهاز البصمة.",
           help_en="The code on the employee's page here, the same as their number on the fingerprint device.",
           aliases=("employee id", "emp code", "emp id", "emp no", "employee no", "employee number", "ac no", "account no", "user id", "uid",
                    "person id", "enroll no", "enroll number", "badge number", "staff id", "staff no", "pin", "code", "employee", "id", "user no",
                    "رقم الموظف", "الرقم الوظيفي", "رقم البصمة", "كود البصمة", "رقم المستخدم", "الكود", "كود", "no", "الرقم", "رقم")),
    Column("emp_name", "اسم الموظف", "Employee name", example="أحمد سمير",
           help="يكفي لو الموظف ملوش كود، ويتكتب زي ما هو مكتوب هنا.",
           help_en="Enough for an employee with no code, written as it is here.",
           aliases=("full name", "name", "fullname", "member", "person", "person name", "user name", "الاسم", "اسم", "الموظف", "الاسم بالكامل")),
    Column("date", "التاريخ", "Date", example="2026-12-01", required=True,
           help="اليوم الأول وبعده الشهر: 1/12/2026 أو 2026-12-01.", help_en="The day, then the month: 1/12/2026 or 2026-12-01.",
           aliases=("work date", "attendance date", "workday", "clock in date", "start date", "clock out date", "end date", "day",
                    "تاريخ", "تاريخ الحضور", "تاريخ اليوم", "يوم العمل", "اليوم")),
    Column("check_in", "الحضور", "Check in", example="09:00", help="أول بصمة في اليوم.", help_en="The first punch of the day.",
           aliases=("clock in", "time in", "first in", "first punch", "first check in", "c in", "in time", "arrival", "in", "start time", "start", "begin",
                    "وقت الحضور", "وقت الدخول", "بصمة الدخول", "بصمة الحضور", "الدخول", "دخول", "حضور", "اول بصمة")),
    Column("check_out", "الانصراف", "Check out", example="17:00",
           help="آخر بصمة. لو قبل الحضور تبقى بعد نص الليل. فاضي = نسي يبصم.",
           help_en="The last punch. Earlier than the check-in means after midnight. Empty = not punched.",
           aliases=("clock out", "time out", "last out", "last punch", "last check out", "c out", "out time", "departure", "out", "end time", "end", "finish",
                    "وقت الانصراف", "وقت الخروج", "بصمة الخروج", "بصمة الانصراف", "الخروج", "خروج", "انصراف", "اخر بصمة")),
    Column("status", "الحالة", "Status", example="حاضر", help="حاضر، غائب، إجازة، مأمورية أو عذر. فاضي = حاضر.",
           help_en="Present, absent, leave, mission or excuse. Empty = present.",
           aliases=("attendance status", "state", "punch state", "حالة", "حالة الحضور", "نوع البصمة")),
]
# In a file with a row per punch.
PUNCH = Column("punch", "وقت البصمة", "Punch time",
               aliases=("date time", "datetime", "punch date time", "check time", "clock time", "att time", "log time", "event time", "transaction time",
                        "timestamp", "time", "التاريخ والوقت", "تاريخ ووقت البصمة", "وقت الحركة", "الوقت", "وقت", "البصمة"))
NOTES = (
    ("املأ صفحة «البيانات»: كل سطر يوم لموظف واحد. سطر المثال امسحه أو اكتب عليه.",
     "Fill in the «البيانات» sheet: each row is one employee's day. Delete or overwrite the example row."),
    ("ملف جهاز البصمة ارفعه زي ما هو، حتى لو فيه سطر لكل بصمة: عمود الوقت فيه التاريخ والساعة.",
     "Upload the fingerprint device's own file as it is, even with a row for each punch: its time column holds the date and the time."),
    ("كود الموظف أو اسمه، واحد منهم يكفي. اليوم المكتوب بإيدك هنا بيفضل زي ما هو.",
     "The employee's code or their name: one is enough. A day entered by hand here stays as it is."),
    ("الملف بيزوّد على المسجّل ومابيمسحش منه. لو يوم مسجّل غلط، عدّله من صفحة الحضور.",
     "A file adds to what is recorded and never removes any of it. If a day is recorded wrong, change it on the attendance page."),
)
_STATUS = {"present": ("present", "regular", "حاضر", "حضور"), "absent": ("absent", "absence", "غائب", "غياب"), "leave": ("leave", "vacation", "اجازه"),
           "mission": ("mission", "errand", "ماموريه"), "excuse": ("excuse", "excused", "عذر", "اذن")}
STATUS = {normalize_header(word): status for status, words in _STATUS.items() for word in words}
# What a file writes where there was no punch, beside a dash, an empty cell and a status.
NO_TIME = {normalize_header(word) for word in ("none", "null", "nan", "n/a", "na", "no", "x", "off", "rest", "holiday", "weekend", "missed", "missing",
                                               "لا يوجد", "لا", "مفيش", "بدون", "راحة", "عطلة", "إجازة رسمية")}
OUT = {"c out", "check out", "clock out", "out", "exit", "خروج", "انصراف"}
# attlog.dat: the employee's number on the device, the time, the device, the state, how they were known, a work code. The states
# that leave are check-out, break-out and overtime-out. 0 is check-in, and also what a device writes when nobody chose one.
ATTLOG = re.compile(r"\s*(\d+)\s+(\d{4}-\d{1,2}-\d{1,2}\s+\d{1,2}:\d{2}(?::\d{2})?)((?:\s+\S+)*)\s*")
ATTLOG_OUT = {"1", "2", "5"}
BESIDE = ("mission", "excuse")  # what a day with punches may be too; a leave or an absence says it has none

_CLOCK = re.compile(r"(\d{1,2}):(\d{2})(?::(\d{2}))?(?:[.,]\d+)?\s*(AM|PM)?", re.IGNORECASE)
_HALF = ((re.compile("صباح\\S*|(?<![ء-ي])ص(?![ء-ي])"), "AM"), (re.compile("مساء\\S*|(?<![ء-ي])م(?![ء-ي])"), "PM"))
_DATE = re.compile(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})|(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})(?!\d)")
_NAMED = ("%b %d %Y", "%d %b %Y", "%b %d, %Y", "%d %b, %Y", "%d-%b-%Y", "%B %d, %Y", "%d %B %Y")


@dataclass
class Day:
    code: str
    name: str
    on: date
    stamps: list[datetime] = field(default_factory=list)
    only_out: bool = False
    punched: bool = False  # from a row per punch, where an arrival is only what the device writes by itself
    status: str = "present"

    def times(self, shift: tuple[int, int] | None = None) -> tuple[datetime | None, datetime | None]:
        """The first punch and the last. One alone is the check-out when the file says so or, in a device's log, when it is
        nearer to the end of `shift` than to its start; else the check-in."""
        if not self.stamps:
            return None, None
        first, last = min(self.stamps), max(self.stamps)
        if last - first >= SAME_PRESS:
            return first, last
        return (None, last) if self.only_out or (self.punched and shift and _leaving(first, *shift)) else (first, None)


def joined(was: tuple, given: tuple) -> tuple[datetime | None, datetime | None, str, bool]:
    """A recorded day (check-in, check-out, status) with what a file says of it added, and whether the file still says
    otherwise. Nothing recorded is taken away: the file may be older than the last one, or another door's device."""
    (came, went, state), (first, last, status) = was, given
    state = "present" if state in (None, "regular") else state
    if came and went and went < came:
        went += timedelta(days=1)  # a night's check-out used to be written on the same date
    if not (first or last) and status == "present":
        return came, went, state, False  # an empty row says nothing
    if not (came or went) and state in ("present", "absent"):
        return first, last, status, False  # nothing was recorded to lose
    at = sorted(t for t in (came, went, first, last) if t)
    start = end = None
    if at and (at[-1] - at[0] >= SAME_PRESS or (came and went)):
        start, end = at[0], at[-1]
    elif at and (went or last == came):  # one punch, and one of the two knows that it was the check-out
        end = at[-1]
    elif at:
        start = at[0]
    kept = status if state == "present" and status in BESIDE else state
    otherwise = (kept != status and not (status == "present" and kept in BESIDE)) or first not in (None, start) or last not in (None, end)
    less = (start, end, kept) == (came, went, state) and (first or last) and (first, last) != (start, end)
    return start, end, kept, bool(otherwise or less)


def _leaving(at: datetime, start: int, end: int) -> bool:
    def away(minute: int) -> int:
        gap = abs(at.hour * 60 + at.minute - minute)
        return min(gap, 24 * 60 - gap)
    return away(end) < away(start)


def sample() -> bytes:
    return template_xlsx(COLUMNS, general=NOTES)


def _attlog(content: bytes) -> Table | None:
    """A ZKTeco device's own file, as a table of punches."""
    lines = [(i, line) for i, line in enumerate(content.decode("ascii", "replace").splitlines(), 1) if line.strip()]
    if not lines or not ATTLOG.fullmatch(lines[0][1]):
        return None
    rows = []
    for i, line in lines:
        m = ATTLOG.fullmatch(line)
        rest = m[3].split() if m else []
        out = len(rest) == 4 and rest[1] in ATTLOG_OUT  # with other columns than the usual ones, the state isn't guessed
        rows.append((i, [m[1], m[2], "out" if out else ""] if m else ["", line.strip(), ""]))
    return Table(headers=["user id", "punch time", "state"], rows=rows)


def _matched(table: Table) -> dict[str, int]:
    """The place of each column in the file: by its title, whole or one half of «عربي / English», in the order of its names above."""
    titles = [{p.replace(" ", "") for p in header_parts(h)} for h in table.headers]
    out: dict[str, int] = {}
    for col in (COLUMNS[0], COLUMNS[1], PUNCH, *COLUMNS[2:]):
        names = [normalize_header(n).replace(" ", "") for n in (col.label, col.label_en, col.key, *col.aliases)]
        found = [(names.index(best), i) for i, t in enumerate(titles) if i not in out.values() and (best := next((n for n in names if n in t), None))]
        if found:
            filled = [f for f in found if any(clean_text(cells[f[1]]) for _, cells in table.rows)]
            out[col.key] = min(filled or found)[1]
    return out


def _clock(text: str) -> time | None:
    for word, half in _HALF:
        text = word.sub(half, text)
    m = _CLOCK.search(text)
    if not m:
        return None
    hour, half = int(m[1]), (m[4] or "").upper()
    if half:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if half == "PM" else 0)
    try:
        return time(hour, int(m[2]), int(m[3] or 0))
    except ValueError:
        return None


def _day(text: str, month_first: bool) -> date | None:
    m = _DATE.search(text)
    try:
        if not m:
            words = _CLOCK.sub("", text).strip()
            for shape in _NAMED:
                try:
                    return datetime.strptime(words, shape).date()
                except ValueError:
                    continue
            return None
        if m[1]:
            return date(int(m[1]), int(m[2]), int(m[3]))
        day, month = (m[5], m[4]) if month_first else (m[4], m[5])
        return date(int(m[6]) + (2000 if len(m[6]) == 2 else 0), int(month), int(day))
    except ValueError:
        return None


def _month_first(values: list[str]) -> bool:
    """Whether the whole file writes the month before the day: some date can be read only that way, and none only the
    other way. Said once for the file, or 02/13 and 02/03 of one month would land in two."""
    pairs = [(int(m[4]), int(m[5])) for v in values if (m := _DATE.search(v)) and m[4]]
    return any(b > 12 for _, b in pairs) and not any(a > 12 for a, _ in pairs)


def _missing(at: dict[str, int], dated: bool, headers: list[str]) -> FileProblem | None:
    lacks = []
    if "emp_code" not in at and "emp_name" not in at:
        lacks.append(("كود الموظف أو اسمه", "employee code or name"))
    if not dated:
        lacks.append(("التاريخ", "date"))
    if not at.keys() & {"check_in", "check_out", "punch", "status"}:
        lacks.append(("وقت الحضور أو الانصراف", "check-in or check-out time"))
    if not lacks:
        return None
    there = [h for h in headers if h][:12]
    return FileProblem(f"الملف ناقصه: {'، '.join(a for a, _ in lacks)}. العناوين اللي فيه: {'، '.join(there)}. نزّل ملف المثال وشوف العناوين المطلوبة.",
                       f"The file has no column for: {', '.join(e for _, e in lacks)}. Its titles are: {', '.join(there)}. Download the sample file to see the titles needed.")


def read(content: bytes, filename: str, day_start_hour: int) -> tuple[list[Day], list[Msg], int]:
    """The days in the file, what couldn't be read, and how many rows were left out.
    Raises FileProblem for a file that can't be read or that has a column missing."""
    table = _attlog(content) or read_table(content, filename, MAX_ROWS)
    at = _matched(table)

    def cell(cells: list, key: str) -> str:
        return to_ascii_digits(clean_text(cells[at[key]]) or "") if key in at else ""

    timed = [k for k in ("punch", "check_in", "check_out") if k in at]
    month_first = _month_first([cell(cells, k) for _, cells in table.rows for k in ("date", *timed)])
    dated = "date" in at or any(_day(cell(cells, k), month_first) for _, cells in table.rows for k in timed)
    if problem := _missing(at, dated, table.headers):
        raise problem

    days: dict[tuple, Day] = {}
    problems: list[Msg] = []
    left = 0

    def leave(line: int, ar: str, en: str) -> None:
        nonlocal left
        left += 1
        problems.append(Msg(f"السطر {line}: {ar}", f"Row {line}: {en}"))

    for line, cells in table.rows:
        code, name = cell(cells, "emp_code").lstrip("'"), cell(cells, "emp_name")
        said, given = cell(cells, "date"), {k: cell(cells, k) for k in timed}
        # «-» and «غياب» are no time; «تسعة» is one, and can't be read.
        in_words = next((v for v in given.values() if not re.search(r"\d", v) and normalize_header(v) not in {"", *STATUS, *NO_TIME}), None)
        given = {k: v for k, v in given.items() if re.search(r"\d", v)}
        if not (code or name) or not (said or given or in_words):
            if code or name or not given:
                left += 1
            else:
                leave(line, f"«{given[next(iter(given))]}» من غير كود ولا اسم.", f"“{given[next(iter(given))]}” has no code and no name.")
            continue
        on = _day(said, month_first)
        if said and not on:
            leave(line, f"التاريخ «{said}» مش مقروء.", f"the date “{said}” can't be read.")
            continue
        stamps: dict[str, datetime] = {}
        wrong = in_words
        for k, v in given.items() if not wrong else ():
            clock, own = _clock(v), _day(v, month_first)
            if not clock or not (own or on):
                wrong = v
                break
            stamp = datetime.combine(own or on, clock)
            if not own and k == "check_out":  # a time alone, after midnight when it is before the check-in
                start = stamps.get("check_in")
                stamp += timedelta(days=(stamp < start) if start else clock.hour < day_start_hour)
            stamps[k] = stamp
        if wrong:
            leave(line, f"الوقت «{wrong}» مش مقروء.", f"the time “{wrong}” can't be read.")
            continue
        word = normalize_header(cell(cells, "status"))
        of = on if on and "punch" not in stamps else attendance_day(min(stamps.values()), day_start_hour)
        day = days.setdefault((code or normalize_header(name), of), Day(code, name, of))
        if stamps:
            out = "check_in" not in stamps and ("check_out" in stamps or word in OUT)
            day.only_out = out and (day.only_out or not day.stamps)
            day.punched = "punch" in stamps
            day.stamps += stamps.values()
        if STATUS.get(word, "present") != "present":
            day.status = STATUS[word]
    return list(days.values()), problems, left
