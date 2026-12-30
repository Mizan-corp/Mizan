"""A shift is the times the shop wrote, minutes included. They used to be dropped, so with a lateness rule whoever
came on time for a 9:30 shift lost half an hour's pay a day."""
import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import text

from app.platform.tenancy.context import current_tenant_id
from tests.test_hr_ready import MONTH, _attend, _client, _headers, _session, _workspace

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

D = Decimal
RULE = {"days_in_month": "24", "paid_leave_days": "4", "late_penalty_multiplier": "1", "grace_period_minutes": "0"}
WORK_DAYS = [d for d in range(1, 29) if datetime(2025, 2, d).weekday() != 4]  # February 2025 without its Fridays


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


def _pay(shift, came, left, settings=None, days=WORK_DAYS, shifts=None, **day):
    """The month's pay on 7800 for 24 days, each from `came` to `left` (24-hour "HH:MM"; the next day when earlier)."""
    from app.activities.general.modules.hr.services.payroll_engine import calculate_payroll

    at = lambda d, t: datetime(2025, 2, d, int(t[:2]), int(t[3:]), tzinfo=UTC)  # noqa: E731
    items = [{"check_in": came and at(d, came), "status": "present", **day,
              "check_out": left and at(d, left) + timedelta(days=bool(came and left < came))} for d in days]
    pay = calculate_payroll({"monthly_salary": "7800", "shift_schedule": shift}, items, {**RULE, **(settings or {})}, shifts or {}, month=MONTH)
    return pay, next(d for d in pay["daily_breakdown"] if d.get("check_in") or d.get("check_out"))


def test_whoever_keeps_the_shifts_times_loses_and_gains_nothing():
    pay, first = _pay("09:30-17:30", "09:30", "17:30")
    assert (pay["net_salary"], pay["lateness_deduction"], pay["overtime_pay"]) == (D("7800.00"), 0, 0)
    assert (first["late_minutes"], first["early_minutes"], first["overtime_hours"]) == (0, 0, 0)
    # A length that isn't a round number of hours still pays the month whole.
    pay, _ = _pay("09:20-17:00", "09:20", "17:00")
    assert (pay["net_salary"], pay["base_pay"], pay["shift_length"]) == (D("7800.00"), D("7800.00"), 7.67)


def test_lateness_leaving_early_and_overtime_start_at_the_minute():
    _, first = _pay("09:30-17:30", "09:45", "17:10")
    assert (first["late_minutes"], first["early_minutes"]) == (15, 20)
    pay, first = _pay("09:30-17:00", "09:30", "18:00", days=WORK_DAYS[:1])
    assert (first["overtime_hours"], pay["shift_length"]) == (1.0, 7.5)
    assert pay["overtime_pay"] == D("43.33")  # an hour of 7800 / (24 × 7.5)
    # A missed punch is filled from the shift's own times.
    for came, left in ((None, "17:30"), ("09:30", None)):
        pay, first = _pay("09:30-17:30", came, left, {"apply_missing_checkout_penalty": "True", "missing_checkout_penalty_hours": "1.5"}, WORK_DAYS[:1])
        assert (pay["missing_scan_minutes"], first["late_minutes"], first["early_minutes"]) == (90, 0, 0)
        assert "1.5 ساعة" in first["note"]


def test_whole_hours_pay_what_they_paid():
    pay, first = _pay("09:00-17:00", "10:10", "19:00", days=WORK_DAYS[:1])
    assert (first["late_minutes"], first["overtime_hours"], pay["shift_length"]) == (70, 0.83, 8)
    assert (pay["hourly_rate"], pay["base_pay"], pay["lateness_deduction"], pay["overtime_pay"]) == \
        (D("40.6250"), D("325.14"), D("47.40"), D("33.72"))


def test_coming_after_midnight_to_a_night_shift_is_late_by_that_much():
    """It was held to have left a whole day early: 900 deducted for a day of 300."""
    came_late = _pay("22:00-06:00", "00:10", "06:00", {"day_start_hour": "5"}, days=WORK_DAYS[2:3])[1]
    assert (came_late["late_minutes"], came_late["early_minutes"]) == (130, 0)
    on_time = _pay("22:30-06:30", "22:30", "06:30", days=WORK_DAYS[2:3])[1]
    assert (on_time["late_minutes"], on_time["early_minutes"], on_time["overtime_hours"]) == (0, 0, 0)


@pytest.mark.parametrize("written, start, end", [
    ("09:30-17:00", "09:30", "17:00"), ("9-21", "09:00", "21:00"), ("9.30 – 5.30 م", "09:30", "17:30"),
    ("9:30 صباحا الى 5:30 مساءً", "09:30", "17:30"), ("9 ص الى 5 م", "09:00", "17:00"), ("10 am - 6 pm", "10:00", "18:00"),
    ("12 pm - 12 am", "12:00", "00:00"), ("16:00-24:00", "16:00", "00:00"), ("22:15:00-06:00:00", "22:15", "06:00"),
])
def test_written_times_are_read_as_written(written, start, end):
    from app.activities.general.modules.hr.services.payroll_engine import parse_shift

    minutes = lambda t: int(t[:2]) * 60 + int(t[3:])  # noqa: E731
    assert parse_shift(written) == (minutes(start), minutes(end))


@pytest.mark.parametrize("written", ["صباحي", "9:5-17:00", "25-30", "09:70-17:00", "9 صباحا الى 12 مساء", "9876543210"])
def test_times_that_say_nothing_sure_are_no_shift(written):
    from app.activities.general.modules.hr.services.payroll_engine import not_counted, parse_shift

    assert parse_shift(written) is None and parse_shift(written, {}, (540, 1020)) == (540, 1020)
    pay, _ = _pay(written, "10:00", "17:00")
    assert (pay["net_salary"], pay["lateness_deduction"]) == (D("7800.00"), 0)
    assert not_counted(pay["daily_breakdown"], RULE)["lateness"]  # the run names the employee


def test_a_days_shift_from_the_list_is_found_before_its_id_is_read_as_times():
    evening = {"9a17": {"id": "9a17", "name": "مسائي 9-10", "start_time": "16:30", "end_time": "23:00"}}
    for named in ("9a17", "مسائي 9-10"):
        _, first = _pay("09:00-17:00", "16:30", "23:00", days=WORK_DAYS[:1], shifts=evening, shift_override=named)
        assert (first["late_minutes"], first["early_minutes"], first["overtime_hours"]) == (0, 0, 0)


async def test_the_default_shift_takes_minutes_and_reads_the_hours_saved_before():
    ws = await _workspace()
    h = _headers(ws, "admin")
    db, _ = await _session(ws)
    async with db:
        await db.execute(text("INSERT INTO hr_settings (key, value) VALUES ('default_shift_start_hour', '9'), ('default_shift_end_hour', '21')"))
        await db.commit()
    shown = lambda s: (s["default_shift_start_hour"], s["default_shift_end_hour"])  # noqa: E731
    async with _client() as c:
        assert shown((await c.get("/hr/settings", headers=h)).json()) == ("09:00", "21:00")
        put = lambda start, end: c.put("/hr/settings", headers=h, json={"settings": {  # noqa: E731
            "default_shift_start_hour": start, "default_shift_end_hour": end}})
        assert shown((await put("09:30", "17:30")).json()) == ("09:30", "17:30")
        assert (await put("09:75", "17:30")).status_code == 422
    pay, first = _pay("", "09:30", "17:30", {"default_shift_start_hour": "09:30", "default_shift_end_hour": "17:30"})
    assert (pay["net_salary"], first["no_shift"], first["late_minutes"]) == (D("7800.00"), False, 0)


async def test_the_payslip_shows_the_length_the_month_was_priced_by():
    from app.activities.general.modules.hr.services import payroll, payslips

    ws = await _workspace()
    emp = ws["emps"][0]
    db, user = await _session(ws)
    async with db:
        await db.execute(text("UPDATE hr_employees SET shift_schedule = '09:30-17:00' WHERE id = :e"), {"e": emp})
        await _attend(db, emp, 3, ci=10)
        await db.commit()
        await payroll.calculate_payroll_month(db, MONTH, str(user.id))
        assert ">7.5 ساعة<" in await payslips.employee_report(db, emp, MONTH)
        # A rate kept to two decimals (1.28 for 1.2821) doesn't bend the length shown.
        await db.execute(text("UPDATE hr_payroll_entries SET base_salary = 250, hourly_rate = 1.28 WHERE tenant_id = :t AND employee_id = :e"),
                         {"t": ws["tid"], "e": emp})
        assert ">7.5 ساعة<" in await payslips.employee_report(db, emp, MONTH)
        await db.rollback()
        # A month calculated when the shift was another (or before its minutes counted) keeps the length it was paid by.
        await db.execute(text("UPDATE hr_employees SET shift_schedule = '09:00-17:00' WHERE id = :e"), {"e": emp})
        await db.commit()
        assert ">7.5 ساعة<" in await payslips.employee_report(db, emp, MONTH)
