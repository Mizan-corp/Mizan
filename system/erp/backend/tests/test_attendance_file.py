"""The attendance file is read by its titles in Arabic or English, as people write them and as fingerprint devices do. What
can't be read is said, in the reader's language: it is never saved as a day with a punch missing, which costs money."""
import asyncio
import io
import os
import uuid
from datetime import date, datetime

import openpyxl
import pytest

from tests.test_hr_ready import _client, _headers, _scalar, _session, _workspace, cleanup_db_connections  # noqa: F401


def _read(content, filename="days.csv", day_start=5):
    from app.activities.general.modules.hr.services.attendance_file import read

    days, problems, left = read(content if isinstance(content, bytes) else content.encode(), filename, day_start)
    shown = [(d.code or d.name, d.on.isoformat(), *(t and t.isoformat(sep=" ")[5:16] for t in d.times()), d.status) for d in days]
    return shown, [p.ar for p in problems], left


def _refused(content, filename="days.csv"):
    from app.platform.imports.reader import FileProblem

    with pytest.raises(FileProblem) as e:
        _read(content, filename)
    return e.value.message, e.value.message_en


@pytest.mark.parametrize("titles", [
    "كود الموظف,الاسم,التاريخ,الحضور,الانصراف",
    "الكود,اسم الموظف,اليوم,وقت الدخول,وقت الخروج",
    "رقم البصمة,الموظف,تاريخ الحضور,أول بصمة,آخر بصمة",
    "Employee Code,Name,Date,Check In,Check Out",
    "Person ID,Name,Date,Check-in,Check-out",
    "كود الموظف / Employee code,اسم الموظف / Employee name,التاريخ / Date *,الحضور / Check in,الانصراف / Check out",
])
def test_the_titles_are_read_in_both_languages(titles):
    assert _read(f"{titles}\n7,منى علي,2025-02-03,09:05,17:00\n") == ([("7", "2025-02-03", "02-03 09:05", "02-03 17:00", "present")], [], 0)


def test_excel_in_arabic_windows_and_its_unicode_text():
    text = "كود;التاريخ;الحضور;الانصراف;الحالة\n٧;٣/٢/٢٠٢٥;٠٩:٠٥ ص;٠٥:١٠ م;حاضر\n٧;٤/٢/٢٠٢٥;;;إجازة\n"
    want = ([("7", "2025-02-03", "02-03 09:05", "02-03 17:10", "present"), ("7", "2025-02-04", None, None, "leave")], [], 0)
    assert _read(text) == want
    assert _read(text.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")).encode("cp1256")) == want
    assert _read(text.replace(";", "\t").encode("utf-16"), "days.txt") == want


def test_a_device_that_writes_a_row_for_each_punch():
    """ZKTeco's log: a night shift's end is the day before's, a finger pressed twice is one punch, and one alone is what it says."""
    log = ("Department,Name,No.,Date/Time,Status,Location ID,ID Number,VerifyCode,CardNo\n"
           "Shop,Mona,7,03/02/2025 9:01:10 AM,C/In,1,,1,\nShop,Mona,7,03/02/2025 9:02:00 AM,C/In,1,,1,\n"
           "Shop,Mona,7,03/02/2025 1:00:00 PM,C/Out,1,,1,\nShop,Mona,7,03/02/2025 5:03:00 PM,C/Out,1,,1,\n"
           "Shop,Ali,8,03/02/2025 6:00:00 PM,C/In,1,,1,\nShop,Ali,8,04/02/2025 2:10:00 AM,C/Out,1,,1,\n"
           "Shop,Ali,8,05/02/2025 5:00:00 PM,C/Out,1,,1,\nShop,Mona,7,05/02/2025 9:00:00 AM,C/In,1,,1,\n")
    assert _read(log) == ([("7", "2025-02-03", "02-03 09:01", "02-03 17:03", "present"), ("8", "2025-02-03", "02-03 18:00", "02-04 02:10", "present"),
                           ("8", "2025-02-05", None, "02-05 17:00", "present"), ("7", "2025-02-05", "02-05 09:00", None, "present")], [], 0)


def test_a_devices_daily_report():
    """Its first code column is often empty and its «No.» is only the row's number; on duty and off duty are the shift, not the punches."""
    report = ("Emp No.,AC-No.,No.,Name,Date,Timetable,On duty,Off duty,Clock In,Clock Out,Late\n"
              ",31,1,Mona,2/13/2025,Day,09:00,17:00,09:12,17:01,00:12\n,32,2,Ali,2/3/2025,Night,18:00,02:00,18:05,02:03,\n,31,3,Mona,2/14/2025,Day,09:00,17:00,-,,\n")
    assert _read(report) == ([("31", "2025-02-13", "02-13 09:12", "02-13 17:01", "present"), ("32", "2025-02-03", "02-03 18:05", "02-04 02:03", "present"),
                              ("31", "2025-02-14", None, None, "present")], [], 0)


ATTLOG = ("      104\t2025-02-03 08:54:12\t1\t0\t1\t0\r\n      104\t2025-02-03 17:38:45\t1\t1\t15\t0\r\n"
          "      104\t2025-02-04 17:02:00\t1\t0\t1\t0\r\n      105\t2025-02-04 17:02:00\t1\t1\t1\t0\r\n\r\n   garbled 12\r\n")


def test_the_file_a_zkteco_device_gives_by_usb():
    """It has no titles. A finger alone is out when the device says so, or when it is nearer the shift's end: the device
    says "in" for whoever pressed no key."""
    from app.activities.general.modules.hr.services.attendance_file import read

    shown, said, left = _read(ATTLOG, "1_attlog.dat")
    assert shown == [("104", "2025-02-03", "02-03 08:54", "02-03 17:38", "present"), ("104", "2025-02-04", "02-04 17:02", None, "present"),
                     ("105", "2025-02-04", None, "02-04 17:02", "present")]
    assert (said, left) == (["السطر 6: «garbled 12» من غير كود ولا اسم."], 1)
    lone = read(ATTLOG.encode(), "1_attlog.dat", 5)[0][1]
    at = datetime(2025, 2, 4, 17, 2)
    for shift, times in (((540, 1020), (None, at)), ((960, 0), (at, None)), ((1080, 1020), (None, at)), (None, (at, None))):
        assert lone.times(shift) == times, shift
    # Another number of columns: the state isn't guessed. A sheet whose first column is a number isn't a device's file.
    assert _read("104\t2025-02-04 17:02:00\t1\t1\t0\n", "attlog.dat")[0] == [("104", "2025-02-04", "02-04 17:02", None, "present")]
    assert "الملف ناقصه" in _refused("104,2025-02-04\n105,2025-02-04\n")[0]


def test_what_cant_be_read_is_said_and_not_saved_as_a_missed_punch():
    days, said, left = _read("كود,التاريخ,الحضور,الانصراف\n7,2025-02-03,09:00,1700\n7,31/31/2025,09:00,17:00\n7,2025-02-04,09:00,17:00\n")
    assert [d[1] for d in days] == ["2025-02-04"] and left == 2
    assert said == ["السطر 2: الوقت «1700» مش مقروء.", "السطر 3: التاريخ «31/31/2025» مش مقروء."]
    # A time in words is a time; a dash, a day off and an absence are none.
    days, said, left = _read("كود,التاريخ,الحضور,الانصراف\n7,2025-02-03,09:00,خمسة\n7,2025-02-04,تسعة,17:00\n7,2025-02-05,-,--:--\n7,2025-02-06,غياب,OFF\n")
    assert days == [("7", "2025-02-05", None, None, "present"), ("7", "2025-02-06", None, None, "present")] and left == 2
    assert said == ["السطر 2: الوقت «خمسة» مش مقروء.", "السطر 3: الوقت «تسعة» مش مقروء."]


def test_a_file_with_a_column_missing_is_refused_by_the_columns_name():
    ar, en = _refused("كود,الحضور\n7,09:00\n")
    assert ar.startswith("الملف ناقصه: التاريخ. العناوين اللي فيه: كود، الحضور.") and en.startswith("The file has no column for: date. Its titles are: كود, الحضور.")
    ar, en = _refused("القسم,المبلغ\nالبيع,5\n")
    assert "كود الموظف أو اسمه، التاريخ، وقت الحضور أو الانصراف" in ar and "employee code or name, date, check-in or check-out time" in en
    assert "xls" in _refused(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "log.xls")[1]


def test_the_sample_file_is_read_as_it_is():
    from app.activities.general.modules.hr.services.attendance_file import sample

    assert _read(sample(), "attendance-sample.xlsx") == ([("1001", "2026-12-01", "12-01 09:00", "12-01 17:00", "present")], [], 0)
    book = openpyxl.Workbook()
    book.active.append(["الاسم", "التاريخ", "الحضور", "الانصراف"])
    book.active.append(["منى", datetime(2025, 2, 3), datetime(2025, 2, 3, 9, 5).time(), datetime(2025, 2, 3, 17, 0).time()])
    book.save(out := io.BytesIO())
    assert _read(out.getvalue(), "days.xlsx")[0] == [("منى", "2025-02-03", "02-03 09:05", "02-03 17:00", "present")]


@pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
async def test_it_is_written_to_the_right_employee_and_answers_in_the_readers_language():
    from sqlalchemy import text

    ws = await _workspace()
    db, _ = await _session(ws)
    a, b = ws["emps"]
    async with db:
        await db.execute(text("UPDATE hr_employees SET emp_code = '31' WHERE tenant_id = :t AND id = :a"), {"t": ws["tid"], "a": a})
        await db.execute(text("INSERT INTO hr_employees (emp_code, name, monthly_salary) VALUES ('77', 'موظف ب', 100)"))
        await db.commit()

        async def send(rows: str, lang: str, check: str = ""):
            async with _client() as c:
                return await c.post(f"/hr/attendance/import-csv?lang={lang}{check}", headers=_headers(ws, "admin"),
                                    files={"file": ("days.csv", f"الكود,الاسم,التاريخ,الحضور,الانصراف\n{rows}".encode(), "text/csv")})

        seen = (await send("31,,3/2/2025,09:00,17:00\n31,,4/2/2025,تسعة,17:00\n", "ar", "&check=true")).json()
        assert seen == {"saved": False, "added": 1, "updated": 0, "skipped": 1, "total": 2, "errors": ["السطر 3: الوقت «تسعة» مش مقروء."], "kept": [], "not_yours": []}
        assert await _scalar(db, "SELECT count(*) FROM hr_attendance WHERE tenant_id = :t", t=ws["tid"]) == 0
        got = (await send("00000031,,3/2/2025,09:00,17:00\n,موظف ب,3/2/2025,09:00,17:00\n,موظف ب,4/2/2025,09:00,17:00\n99,,3/2/2025,09:00,17:00\n", "en")).json()
        assert (got["saved"], got["added"], got["skipped"], len(got["errors"])) == (True, 1, 3, 2)
        assert got["errors"][0].startswith("More than one employee is called “موظف ب”") and "“99”" in got["errors"][1]
        assert await _scalar(db, "SELECT work_date FROM hr_attendance WHERE employee_id = :e", e=a) == date(2025, 2, 3)
        assert await _scalar(db, "SELECT count(*) FROM hr_attendance WHERE employee_id = :e", e=b) == 0
        later = (await send("31,,3/2/2025,10:00,17:00\n", "en")).json()
        assert (later["added"], later["updated"], later["skipped"], later["errors"]) == (0, 0, 1, [])
        assert later["kept"][0].endswith(", Mon 3 Feb 2025: recorded 09:00 to 17:00; the file says 10:00 to 17:00.")
        async with _client() as c:
            refused = await c.post("/hr/attendance/import-csv?lang=en", headers=_headers(ws, "admin"), files={"file": ("x.csv", b"code,check in\n31,09:00\n", "text/csv")})
            assert refused.status_code == 400 and "no column for: date" in refused.json()["detail"]
            sample = await c.get("/hr/attendance/sample-file", headers=_headers(ws, "admin"))
            assert sample.status_code == 200 and sample.content[:2] == b"PK"
            assert (await c.get("/hr/attendance/sample-file", headers=_headers(ws, "cashier"))).status_code == 403


@pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
async def test_a_devices_whole_history_twice_changes_nothing_the_second_time():
    from sqlalchemy import text

    ws = await _workspace()  # both work 09:00-17:00
    db, _ = await _session(ws)
    a, _ = ws["emps"]
    async with db:
        await db.execute(text("UPDATE hr_employees SET emp_code = '104' WHERE tenant_id = :t AND id = :a"), {"t": ws["tid"], "a": a})
        await db.commit()

        async def send(extra: str = "") -> dict:
            async with _client() as c:
                r = await c.post("/hr/attendance/import-csv", headers=_headers(ws, "admin"), files={"file": ("1_attlog.dat", (ATTLOG + extra).encode(), "application/octet-stream")})
                assert r.status_code == 200, r.text
                return r.json()

        first = await send()
        assert (first["added"], first["updated"], first["skipped"]) == (2, 0, 2) and "مفيش موظف هنا باسم أو كود «105»." in first["errors"]
        days = (await db.execute(text("SELECT work_date, check_in, check_out FROM hr_attendance WHERE employee_id = :a ORDER BY 1"), {"a": a})).all()
        assert [(d.day, i and i.hour, o and o.hour) for d, i, o in days] == [(3, 8, 17), (4, None, 17)]
        await db.commit()
        again = await send("104\t2025-02-04 09:01:00\t1\t0\t1\t0\r\n")
        assert (again["added"], again["updated"], again["skipped"], again["kept"]) == (0, 1, 3, [])


@pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
async def test_an_older_file_after_a_newer_one_takes_no_punch_away():
    """QA's order on r704: the device's file, the same with the evening's punch, and the first one again."""
    from sqlalchemy import text

    ws = await _workspace()
    db, _ = await _session(ws)
    a, _ = ws["emps"]
    async with db:
        await db.execute(text("UPDATE hr_employees SET emp_code = '902', name = 'منى' WHERE tenant_id = :t AND id = :a"), {"t": ws["tid"], "a": a})
        await db.commit()

        async def send(rows: str, name: str = "1_attlog.dat", query: str = "") -> tuple:
            async with _client() as c:
                r = await c.post(f"/hr/attendance/import-csv{query}", headers=_headers(ws, "admin"), files={"file": (name, rows.encode(), "application/octet-stream")})
                assert r.status_code == 200, r.text
                return tuple(r.json()[k] for k in ("added", "updated", "skipped", "kept"))

        async def days() -> list:
            await db.rollback()
            rows = (await db.execute(text("SELECT work_date, check_in, check_out, status FROM hr_attendance WHERE employee_id = :a ORDER BY 1"), {"a": a})).all()
            return [(d.day, i and f"{i:%H:%M}", o and f"{o:%H:%M}", st) for d, i, o, st in rows]

        older = "902\t2025-12-27 08:54:00\t1\t0\t1\t0\n902\t2025-12-27 17:38:00\t1\t1\t1\t0\n902\t2025-12-29 09:10:00\t1\t0\t1\t0\n"
        newer = older + "902\t2025-12-29 17:01:00\t1\t0\t1\t0\n"
        whole = [(27, "08:54", "17:38", "present"), (29, "09:10", "17:01", "present")]
        assert await send(older) == (2, 0, 0, [])
        assert await send(newer) == (0, 1, 1, [])
        assert await days() == whole
        kept = ["منى، الاثنين 29 ديسمبر 2025: المسجّل حضور 09:10 وانصراف 17:01، وفي الملف حضور 09:10 من غير انصراف."]
        assert await send(older, query="?check=true") == (0, 0, 2, kept)  # said before it is saved too
        assert await send(older) == (0, 0, 2, kept)
        assert await days() == whole

        # What a file adds is still added: the check-in from one device and the check-out from another, an earlier check-in.
        assert await send("902\t2025-12-30 09:05:00\t2\t0\t1\t0\n") == (1, 0, 0, [])
        assert await send("902\t2025-12-30 17:03:00\t3\t1\t1\t0\n902\t2025-12-27 08:40:00\t3\t0\t1\t0\n") == (0, 2, 0, [])
        whole = [(27, "08:40", "17:38", "present"), (29, "09:10", "17:01", "present"), (30, "09:05", "17:03", "present")]
        assert await days() == whole

        # A leave is given to a day with nothing in it. It never empties one that was worked, nor does an absence take a leave away.
        sheet = "الكود,التاريخ,الحضور,الانصراف,الحالة\n"
        assert await send(sheet + "902,31/12/2025,,,غائب\n", "days.csv") == (1, 0, 0, [])
        assert await send(sheet + "902,31/12/2025,,,إجازة\n902,30/12/2025,,,غائب\n", "days.csv") == (
            0, 1, 1, ["منى، الثلاثاء 30 ديسمبر 2025: المسجّل حضور 09:05 وانصراف 17:03، وفي الملف غائب."])
        assert await send(sheet + "902,31/12/2025,,,غائب\n902,30/12/2025,,,\n", "days.csv") == (
            0, 0, 2, ["منى، الأربعاء 31 ديسمبر 2025: المسجّل إجازة، وفي الملف غائب."])  # an empty row says nothing
        assert await days() == [*whole, (31, None, None, "leave")]


@pytest.mark.parametrize("recorded, given, day, differs", [
    (("09:00", None), ("09:00", None), ("09:00", None), False),
    (("09:00", None), (None, "17:00"), ("09:00", "17:00"), False),
    ((None, "17:00"), ("09:00", None), ("09:00", "17:00"), False),
    (("09:00", "13:00"), ("09:00", "17:00"), ("09:00", "17:00"), False),  # the first file was taken at noon
    (("09:00", "17:00"), ("09:00", "13:00"), ("09:00", "17:00"), True),
    (("09:00", "17:00"), ("08:30", "16:00"), ("08:30", "17:00"), True),  # added to, and it still says otherwise
    (("17:02", None), (None, "17:02"), (None, "17:02"), False),  # one punch, better read: it was the check-out
    ((None, "17:02"), ("17:02", None), (None, "17:02"), True),
    (("09:00", "09:03"), ("09:00", None), ("09:00", "09:03"), True),
    (("22:00", "06:00"), ("22:00", "+06:00"), ("22:00", "+06:00"), False),  # a night's check-out used to be written on the same date
])
def test_a_file_adds_to_a_recorded_day_and_never_takes_from_it(recorded, given, day, differs):
    from app.activities.general.modules.hr.services.attendance_file import joined

    def at(clock):
        return clock and datetime.fromisoformat(f"2025-02-0{4 if clock[0] == '+' else 3} {clock.lstrip('+')}")

    first, last, status, said = joined((*map(at, recorded), "present"), (*map(at, given), "present"))
    assert ((first, last), status, said) == ((at(day[0]), at(day[1])), "present", differs)


@pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
async def test_a_file_sent_twice_at_once_is_imported_once_and_answered_the_same():
    """A double click: the second answer said every day was left, though the first had just saved them."""
    from sqlalchemy import text

    ws = await _workspace()
    db, _ = await _session(ws)
    async with db:
        await db.execute(text("UPDATE hr_employees SET emp_code = '31' WHERE tenant_id = :t AND id = :a"), {"t": ws["tid"], "a": ws["emps"][0]})
        await db.commit()

        async def send(rows: str, attempt: str, query: str = ""):
            async with _client() as c:
                return await c.post(f"/hr/attendance/import-csv?lang=ar{query}", headers=_headers(ws, "admin"), data={"client_id": attempt},
                                    files={"file": ("days.csv", f"الكود,التاريخ,الحضور,الانصراف\n{rows}".encode(), "text/csv")})

        rows, attempt = "31,3/2/2025,09:00,17:00\n31,4/2/2025,09:00,17:00\n31,5/2/2025,تسعة,17:00\n", str(uuid.uuid4())
        assert (await send(rows, attempt, "&check=true")).json()["saved"] is False  # reading it first takes nothing of the attempt
        one, two = (r.json() for r in await asyncio.gather(send(rows, attempt), send(rows, attempt)))
        assert one == two and (one["saved"], one["added"], one["skipped"], len(one["errors"])) == (True, 2, 1, 1)
        assert await _scalar(db, "SELECT count(*) FROM hr_audit_log WHERE tenant_id = :t AND action_type = 'import'", t=ws["tid"]) == 1
        assert (await send("31,6/2/2025,09:00,17:00\n", attempt)).status_code == 422  # another file is another attempt
        later = (await send(rows, str(uuid.uuid4()))).json()  # and the same file chosen again is read again
        assert (later["added"], later["skipped"]) == (0, 3)
