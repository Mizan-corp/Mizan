"""A monthly salary doesn't need attendance.

Old code: base pay was the hours recorded, so in a shop that records no attendance every salary came out
zero, with no word about it. Now such a shop pays whole salaries because it said so (`records_attendance`),
never because a month is empty; a shop that hasn't said, and never recorded a day, is asked first. Whoever
joined or left inside the month is paid for the days between. With attendance nothing changed: the payroll
tests from before this file cover that, untouched.
"""
import os
import uuid
from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import text

from app.platform.tenancy.context import current_tenant_id
from tests.test_hr_ready import MONTH, _attend, _client, _headers, _scalar, _session, _workspace

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

D = Decimal
NEXT = "2025-03"


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


async def _says(db, records: bool) -> None:
    await db.execute(text("INSERT INTO hr_settings (key, value) VALUES ('records_attendance', :v) "
                          "ON CONFLICT (tenant_id, key) DO UPDATE SET value = EXCLUDED.value"), {"v": str(records)})
    await db.commit()


async def _employee(db, name: str, salary=2800, hired=None):
    return (await db.execute(text("INSERT INTO hr_employees (name, monthly_salary, hire_date) "
                                  "VALUES (:n, :s, :h) RETURNING id"), {"n": name, "s": salary, "h": hired})).scalar_one()


async def _record(db, emp, kind: str, amount) -> None:
    await db.execute(text("INSERT INTO hr_advances (employee_id, amount, date, record_type, status) "
                          "VALUES (:e, :a, '2025-02-10', :k, 'active')"), {"e": emp, "a": amount, "k": kind})


async def _entry(db, emp, month=MONTH):
    return (await db.execute(text("""
        SELECT pe.* FROM hr_payroll_entries pe JOIN hr_payroll_periods p ON p.id = pe.period_id
        WHERE pe.employee_id = :e AND p.month = :m
    """), {"e": emp, "m": month})).mappings().first()


async def test_a_shop_that_hasnt_said_is_asked_and_nothing_is_calculated():
    ws = await _workspace()
    async with _client() as c:
        h = _headers(ws, "admin")
        assert (await c.get("/hr/payroll/period", params={"month": MONTH}, headers=h)).json()["basis"] == "ask"
        r = await c.post("/hr/payroll/calculate", json={"month": MONTH}, headers=h)
        assert 400 <= r.status_code < 500 and "بيسجّل حضور" in r.json()["detail"]
        assert (await c.get("/hr/payroll", params={"month": MONTH}, headers=h)).json() == []
        assert (await c.get("/hr/payroll/period", params={"month": MONTH}, headers=h)).json()["id"] is None

        saved = await c.put("/hr/settings", json={"settings": {"records_attendance": False}}, headers=h)
        assert saved.json()["records_attendance"] is False
        assert (await c.post("/hr/payroll/calculate", json={"month": MONTH}, headers=h)).json()["total"] == 5200.0
        assert (await c.get("/hr/payroll/period", params={"month": MONTH}, headers=h)).json()["basis"] == "full"
        log = (await c.get("/hr/audit-log", params={"entity_type": "payroll_settings"}, headers=h)).json()["items"]
        assert log[0]["details"] == {"records_attendance": {"from": None, "to": False}} and log[0]["performed_by_name"]


async def test_what_the_salary_is_divided_by_and_the_paid_leave_are_asked_too():
    """Both used to be filled in (26 and 4) without anyone saying so."""
    ws = await _workspace()
    db, _ = await _session(ws)
    async with db:
        await db.execute(text("DELETE FROM hr_settings WHERE tenant_id = :t"), {"t": ws["tid"]})
        await _attend(db, ws["emps"][0], 3)
        await db.commit()
    h = _headers(ws, "admin")
    async with _client() as c:
        period = lambda: c.get("/hr/payroll/period", params={"month": MONTH}, headers=h)  # noqa: E731
        calculate = lambda: c.post("/hr/payroll/calculate", json={"month": MONTH}, headers=h)  # noqa: E731
        put = lambda **s: c.put("/hr/settings", json={"settings": s}, headers=h)  # noqa: E731
        fresh = (await c.get("/hr/settings", headers=h)).json()
        assert (fresh["days_in_month"], fresh["paid_leave_days"]) == (None, None)
        # Attendance is recorded, so that isn't asked; a slip of a month not calculated waits for the answers too.
        assert (await period()).json()["basis"] == "attendance" and (await period()).json()["asks"] == ["days_in_month", "paid_leave_days"]
        r = await calculate()
        assert 400 <= r.status_code < 500 and "بيتقسم على كام يوم" in r.json()["detail"]
        assert (await c.get("/hr/payroll", params={"month": MONTH}, headers=h)).json() == []

        await put(days_in_month=30)
        assert (await period()).json()["asks"] == ["paid_leave_days"] and (await calculate()).status_code >= 400
        await put(paid_leave_days=0)  # none is an answer
        assert (await period()).json()["asks"] == []
        assert (await calculate()).status_code == 200
        entry = (await c.get("/hr/payroll", params={"month": MONTH}, headers=h)).json()[0]
        assert D(str(entry["base_pay"])) == D("86.67")  # a day of 2600 / 30
        # An answer changes and is never taken back.
        assert (await put(days_in_month=None, paid_leave_days=None)).json()["days_in_month"] == 30
        # A whole salary is divided by nothing, so nothing more is asked.
        db, _ = await _session(ws)
        async with db:
            await db.execute(text("DELETE FROM hr_settings WHERE tenant_id = :t"), {"t": ws["tid"]})
            await db.commit()
        await put(records_attendance=False)
        assert (await period()).json()["asks"] == []


async def test_a_calculated_months_slip_keeps_the_days_it_was_divided_by():
    from app.activities.general.modules.hr.services import payroll, payslips

    ws = await _workspace()
    emp = ws["emps"][0]
    db, user = await _session(ws)
    async with db:
        await _attend(db, emp, 3)
        await payroll.calculate_payroll_month(db, MONTH, str(user.id))
        before = await payslips.employee_report(db, emp, MONTH)
        divided_by = "<span>أيام الشغل في الشهر</span><b>26</b>"
        assert divided_by in before and "<b>208 ساعة</b>" in before
        await db.execute(text("UPDATE hr_settings SET value = '30' WHERE tenant_id = :t AND key = 'days_in_month'"), {"t": ws["tid"]})
        await db.commit()
        after = await payslips.employee_report(db, emp, MONTH)
        assert divided_by in after and "<b>208 ساعة</b>" in after


async def test_the_whole_salary_less_advances_and_what_was_typed():
    from app.activities.general.modules.hr.services import payroll

    ws = await _workspace()
    db, user = await _session(ws)
    a, b = ws["emps"]
    async with db:
        await _record(db, a, "سلفة", 500)
        await _record(db, a, "خصم", 100)
        await _record(db, a, "مكافأة", 50)
        await _record(db, b, "سلفة", 3000)  # more than the salary: the rest is carried, as ever
        await _attend(db, b, 3)  # recorded, but the shop says it doesn't go by attendance
        await _says(db, False)
        await payroll.calculate_payroll_month(db, MONTH, str(user.id))
        one, two = await _entry(db, a), await _entry(db, b)
        assert (one["base_pay"], one["net_salary"]) == (D("2600.00"), D("2050.00"))
        assert (two["base_pay"], two["net_salary"], two["advances_carried"]) == (D("2600.00"), D("0.00"), D("400.00"))
        # Nothing was counted, and the entry doesn't pretend it was.
        assert [one[k] for k in ("working_days", "absent_days", "total_hours", "hourly_rate")] == [None] * 4
        assert one["lateness_deduction"] == one["overtime_pay"] == 0

        await payroll.update_payroll_entry(db, one["id"], D("200"), D("0"), D("0"), None, user.id)
        assert (await _entry(db, a))["net_salary"] == D("2300.00")


@pytest.mark.parametrize("hired, pay, days, words", [
    (None, "2800.00", 28, "الشهر كامل"),
    (date(2025, 2, 1), "2800.00", 28, "الشهر كامل"),
    (date(2025, 2, 19), "1000.00", 10, "من 19 فبراير لآخر الشهر: 10 أيام من 28"),
    (date(2025, 2, 27), "200.00", 2, "من 27 فبراير لآخر الشهر: يومين من 28"),
    (date(2025, 2, 28), "100.00", 1, "من 28 فبراير لآخر الشهر: يوم واحد من 28"),
])
async def test_who_joined_in_the_month_is_paid_for_the_days_from_there(hired, pay, days, words):
    from app.activities.general.modules.hr.services import full_salary, payroll

    ws = await _workspace()
    db, user = await _session(ws)
    async with db:
        emp = await _employee(db, "ياسر", hired=hired)
        await _says(db, False)
        await payroll.calculate_payroll_month(db, MONTH, str(user.id))
        entry = await _entry(db, emp)
        paid = full_salary.worked(entry["daily_breakdown"])
        assert entry["base_pay"] == entry["net_salary"] == D(pay) and entry["base_salary"] == D("2800.00")
        assert paid["days"] == days and paid["words"] == words


@pytest.mark.parametrize("hired, left, pay, words", [
    (None, date(2025, 2, 14), "1400.00", "من أول الشهر لحد 14 فبراير: 14 يوم من 28"),
    (None, date(2025, 2, 1), "100.00", "من أول الشهر لحد 1 فبراير: يوم واحد من 28"),
    (None, date(2025, 2, 28), "2800.00", "الشهر كامل"),
    (None, date(2025, 3, 5), "2800.00", "الشهر كامل"),  # stopped before February was calculated: it is owed whole
    (date(2025, 2, 10), date(2025, 2, 19), "1000.00", "من 10 فبراير لحد 19 فبراير: 10 أيام من 28"),
    (date(2025, 2, 10), date(2025, 2, 10), "100.00", "10 فبراير بس: يوم واحد من 28"),
])
async def test_who_left_in_the_month_is_paid_up_to_the_last_day(hired, left, pay, words):
    from app.activities.general.modules.hr.services import full_salary, payroll, payslips

    ws = await _workspace()
    db, user = await _session(ws)
    async with db:
        emp = await _employee(db, "ياسر", hired=hired)
        await db.execute(text("UPDATE hr_employees SET is_active = false, left_on = :l WHERE id = :e"), {"l": left, "e": emp})
        await _says(db, False)
        await payroll.calculate_payroll_month(db, MONTH, str(user.id))
        entry = await _entry(db, emp)
        assert entry["base_pay"] == entry["net_salary"] == D(pay) and entry["base_salary"] == D("2800.00")
        assert full_salary.worked(entry["daily_breakdown"])["words"] == words
        for kind in ("ticket", "detailed"):
            assert words == "الشهر كامل" or words in await payslips.employee_report(db, emp, MONTH, kind)


async def test_the_last_day_worked_is_kept_and_changes_no_month_already_approved():
    """Old code: whoever was stopped before the month was calculated wasn't paid for the days worked in it."""
    from app.activities.general.modules.hr.services import payroll
    from app.platform.tenancy import clock

    ws = await _workspace()
    a, b = ws["emps"]
    today = clock.now().date()
    async with _client() as c:
        h = _headers(ws, "admin")

        async def changed():
            period = (await c.get("/hr/payroll/period", params={"month": MONTH}, headers=h)).json()
            assert period["leavers"] == []
            return [(x["employee_id"], [(y["what"], y["to"]) for y in x["changes"]]) for x in period["changed"]]

        async def stop(emp, day=None):
            return (await c.delete(f"/hr/employees/{emp}", params={"last_day": day} if day else {}, headers=h)).status_code

        async def edit(emp, **values):
            return (await c.put(f"/hr/employees/{emp}", json=values, headers=h)).status_code

        assert (await c.put("/hr/settings", json={"settings": {"records_attendance": False}}, headers=h)).status_code == 200
        assert await edit(a, hire_date="2025-01-10") == 200
        assert [await stop(a, day) for day in ("2025-01-09", f"{today.year + 1}-12-31")] == [422, 422]
        assert await edit(a, left_on="2025-02-04") == 422  # still working here
        assert (await c.post("/hr/payroll/calculate", json={"month": MONTH}, headers=h)).status_code == 200 and await changed() == []
        assert await stop(a, "2025-02-28") == 204 and await changed() == []  # the month's own last day: paid the same
        assert [await stop(a, "2025-02-04"), await stop(b)] == [204, 204]
        people = {x["id"]: x for x in (await c.get("/hr/employees", params={"include_inactive": True}, headers=h)).json()["items"]}
        assert people[str(a)]["left_on"] == "2025-02-04" and people[str(b)]["left_on"] == today.isoformat()
        # Calculated whole before that day was known: it isn't sent for review until it is calculated again.
        assert await changed() == [(str(a), [("left", "2025-02-04")])]
        refused = await c.post("/hr/payroll/period/submit", params={"month": MONTH}, headers=h)
        assert refused.status_code == 409 and "آخر يوم شغل 4 فبراير" in refused.text
        assert (await c.post("/hr/payroll/calculate", json={"month": MONTH}, headers=h)).status_code == 200 and await changed() == []
        assert await stop(a, "2025-02-07") == 204 and await edit(a, position="بائع") == 200  # corrected, and kept
        assert await edit(a, left_on=None) == 422  # never today by itself for someone who left before
        assert await changed() == [(str(a), [("left", "2025-02-07")])]
        assert (await c.put(f"/hr/employees/{a}", json={"is_active": True}, headers=h)).status_code == 200
        assert await changed() == [(str(a), [("left", None)])]
        assert await stop(a, "2025-02-04") == 204 and await changed() == []
    db, user = await _session(ws)
    async with db:
        assert await _scalar(db, "SELECT left_on FROM hr_employees WHERE id = :e", e=a) == date(2025, 2, 4)
        paid = (await _entry(db, a))["net_salary"]
        assert paid == D("371.43")  # 4 days of 28
        await payroll.submit_payroll_period(db, MONTH, str(user.id))
        await payroll.approve_payroll_period(db, MONTH, str(user.id))
    async with _client() as c:
        h = _headers(ws, "admin")
        assert await stop(a, "2025-02-07") == 204  # corrected after the approval: said, and paid as approved
        period = (await c.get("/hr/payroll/period", params={"month": MONTH}, headers=h)).json()
        assert [x["changes"] for x in period["changed"]] == [[{"what": "left", "to": "2025-02-07"}]]
        assert (await c.put(f"/hr/employees/{b}", json={"is_active": True}, headers=h)).status_code == 200
    db, user = await _session(ws)
    async with db:
        assert (await _entry(db, a))["net_salary"] == paid
        assert await _scalar(db, "SELECT left_on FROM hr_employees WHERE id = :e", e=b) is None
        await payroll.calculate_payroll_month(db, NEXT, str(user.id))
        assert not await _entry(db, a, NEXT) and await _entry(db, b, NEXT)


async def test_who_was_stopped_before_the_day_was_kept_is_named_and_not_guessed():
    ws = await _workspace()
    a, _ = ws["emps"]
    db, user = await _session(ws)
    from app.activities.general.modules.hr.services import leavers, payroll, recalculation
    from app.platform.tenancy import clock

    month = clock.now().strftime("%Y-%m")
    async with db:
        await _says(db, False)
        from app.activities.general.modules.hr.services.employees import stop_employee
        await stop_employee(db, a, user)
        await db.execute(text("UPDATE hr_employees SET left_on = NULL WHERE id = :e"), {"e": a})
        await db.commit()

        async def needs(m):
            return [x["needs"] for x in await leavers.to_look_at(db, m, await payroll.get_period(db, m), "full")]
        await payroll.calculate_payroll_month(db, month, str(user.id))
        assert not await _entry(db, a, month) and await needs(month) == ["day"]
        # Written now: the month knows it is missing them, and pays them once calculated.
        await stop_employee(db, a, user)
        assert await needs(month) == ["day"]  # not given: still not known
        await stop_employee(db, a, user, clock.now().date())
        assert await needs(month) == []
        found = (await recalculation.changed(db, await payroll.get_period(db, month), month))["changed"]
        assert [(x["employee_id"], x["changes"][0]["what"]) for x in found] == [(str(a), "left")]
        await payroll.calculate_payroll_month(db, month, str(user.id))
        assert await _entry(db, a, month) and not (await recalculation.changed(db, await payroll.get_period(db, month), month))["changed"]


async def test_a_shop_with_attendance_is_calculated_as_ever_and_told_who_isnt_in_it():
    from app.activities.general.modules.hr.services import leavers, payroll

    ws = await _workspace()
    a, b = ws["emps"]
    db, user = await _session(ws)
    async with db:
        for emp in (a, b):
            for day in (2, 3, 4):
                await _attend(db, emp, day)
        await _says(db, True)
        await payroll.calculate_payroll_month(db, MONTH, str(user.id), employee_id=str(b))
        before = dict(await _entry(db, b))
        for emp in (a, b):
            await db.execute(text("UPDATE hr_employees SET is_active = false, left_on = '2025-02-04' WHERE id = :e"), {"e": emp})
        await db.commit()
        await payroll.calculate_payroll_month(db, MONTH, str(user.id))
        after = dict(await _entry(db, b))
        assert not await _entry(db, a) and after["net_salary"] == before["net_salary"] and after["daily_breakdown"] == before["daily_breakdown"]
        found = await leavers.to_look_at(db, MONTH, await payroll.get_period(db, MONTH), "attendance")
        assert [(x["id"], x["needs"]) for x in found] == [(a, "out")]


async def test_who_joins_after_the_month_has_no_pay_in_it():
    from app.activities.general.modules.hr.services import payroll

    ws = await _workspace()
    db, user = await _session(ws)
    async with db:
        later = await _employee(db, "لسه مابدأتش", hired=date(2025, 3, 1))
        await _says(db, False)
        out = await payroll.calculate_payroll_month(db, MONTH, str(user.id))
        assert out["employees"] == 2 and not await _entry(db, later)

        # Calculated first, then the day turned out to be later: the draft doesn't keep paying him.
        await db.execute(text("UPDATE hr_employees SET hire_date = '2025-03-02' WHERE id = :e"), {"e": ws["emps"][0]})
        await db.commit()
        assert await _entry(db, ws["emps"][0])
        await payroll.calculate_payroll_month(db, MONTH, str(user.id))
        assert not await _entry(db, ws["emps"][0]) and await _entry(db, ws["emps"][1])

        with pytest.raises(HTTPException) as e:
            await payroll.calculate_payroll_month(db, "2099-01", str(user.id))
        assert e.value.detail == payroll.NOT_STARTED


async def test_with_attendance_an_empty_month_is_never_a_full_salary():
    from app.activities.general.modules.hr.services import payroll

    ws = await _workspace()
    db, user = await _session(ws)
    a, b = ws["emps"]
    async with db:
        await _attend(db, a, 3)
        await db.commit()
        # Never said, but it has attendance: calculated from it as before, and the other gets nothing by guess.
        assert await payroll.pay_basis(db, await payroll.load_hr_settings(db)) == "attendance"
        await payroll.calculate_payroll_month(db, MONTH, str(user.id))
        before = dict(await _entry(db, a))
        assert before["base_pay"] == D("100.00") and before["working_days"] == 1
        assert (await _entry(db, b))["net_salary"] == 0 and (await _entry(db, b))["working_days"] == 0

        await _says(db, True)
        await payroll.calculate_payroll_month(db, MONTH, str(user.id))
        assert dict(await _entry(db, a)) == before
        await payroll.calculate_payroll_month(db, NEXT, str(user.id))
        assert (await _entry(db, a, NEXT))["net_salary"] == 0


async def test_an_approved_month_keeps_what_it_said_when_the_shop_starts_recording():
    from app.activities.general.modules.hr.services import payroll, payslips

    ws = await _workspace()
    db, user = await _session(ws)
    async with db:
        await db.execute(text("UPDATE hr_employees SET hire_date = '2025-02-15' WHERE id = :e"), {"e": ws["emps"][1]})
        await _says(db, False)
        await payroll.calculate_payroll_month(db, MONTH, str(user.id))
        await payroll.submit_payroll_period(db, MONTH, str(user.id))
        assert await payroll.approve_payroll_period(db, MONTH, str(user.id)) == 3900.0
        slips = [await payslips.employee_report(db, e, MONTH, "ticket") for e in ws["emps"]]
        assert "الشهر كامل" in slips[0] and "2,600.00" in slips[0] and "حضور" not in slips[0]
        assert "من 15 فبراير لآخر الشهر: 14 يوم من 28" in slips[1] and "2,600.00" in slips[1] and "1,300.00" in slips[1]

        await _says(db, True)
        await db.execute(text("UPDATE hr_employees SET hire_date = '2025-02-20', monthly_salary = 9000 WHERE tenant_id = :t"),
                         {"t": ws["tid"]})
        await db.commit()
        assert [await payslips.employee_report(db, e, MONTH, "ticket") for e in ws["emps"]] == slips
        with pytest.raises(HTTPException):
            await payroll.calculate_payroll_month(db, MONTH, str(user.id))


async def test_the_reports_say_how_it_was_calculated_and_show_no_attendance():
    from app.activities.general.modules.hr.services import payslips

    ws = await _workspace()
    db, _ = await _session(ws)
    async with db:
        await db.execute(text("UPDATE hr_employees SET hire_date = '2025-02-15' WHERE id = :e"), {"e": ws["emps"][1]})
        await db.commit()
        for report in (payslips.monthly_report(db, MONTH), payslips.employee_report(db, ws["emps"][0], MONTH)):
            with pytest.raises(HTTPException):  # not said yet: no preview of zeros either
                await report
        await _says(db, False)
        month = await payslips.monthly_report(db, MONTH)
        assert month.count("من غير حضور") == 1 and "14 يوم من 28" in month and "3,900.00" in month
        assert "حضور" not in month.replace("من غير حضور", "")
        detailed = await payslips.employee_report(db, ws["emps"][1], MONTH)
        assert "2,600.00 × 14 ÷ 28" in detailed and "1,300.00" in detailed
        for counted in ("ساعات الوردية", "أيام الشغل في الشهر", "خصم التأخير", "أيام الشهر"):
            assert counted not in detailed

        # Nothing deducted: no heading over nothing. No code given: the paper doesn't print our own id.
        emp = await _employee(db, "ياسر")
        await db.commit()
        slip, detailed = await payslips.employee_report(db, emp, MONTH, "ticket"), await payslips.employee_report(db, emp, MONTH)
        assert "المخصوم" not in slip and str(emp) not in slip + detailed + await payslips.monthly_report(db, MONTH)


async def test_the_ledger_records_what_was_earned():
    """A joiner's salary is short of the days before the job: they are not an expense, nor pay withheld."""
    from app.activities.general.modules.hr.services import payroll

    ws = await _workspace()
    db, user = await _session(ws)
    async with db:
        await db.execute(text("UPDATE hr_employees SET is_active = false WHERE id = :e"), {"e": ws["emps"][0]})
        await db.execute(text("UPDATE hr_employees SET hire_date = '2025-02-15' WHERE id = :e"), {"e": ws["emps"][1]})
        await _record(db, ws["emps"][1], "خصم", 100)
        await _says(db, False)
        await payroll.calculate_payroll_month(db, MONTH, str(user.id))
        await payroll.submit_payroll_period(db, MONTH, str(user.id))
        await payroll.approve_payroll_period(db, MONTH, str(user.id))
        lines = (await db.execute(text("""
            SELECT l.debit, l.credit FROM acc_lines l JOIN acc_entries j ON j.id = l.entry_id
            WHERE j.source_type = 'payroll' ORDER BY l.debit DESC, l.credit DESC
        """))).all()
        assert [tuple(x) for x in lines] == [(D("1300"), D("0")), (D("0"), D("1200")), (D("0"), D("100"))]


async def test_another_shop_s_attendance_doesnt_answer_for_this_one():
    from app.activities.general.modules.hr.services import payroll

    other = await _workspace()
    db, _ = await _session(other)
    async with db:
        await _attend(db, other["emps"][0], 3)
        await db.commit()
    db, _ = await _session(await _workspace())
    async with db:
        assert await payroll.pay_basis(db, {}) == "ask"
        assert await payroll.pay_basis(db, {"records_attendance": "False"}) == "full"
        assert uuid.UUID(str(current_tenant_id.get())) != other["tid"]
