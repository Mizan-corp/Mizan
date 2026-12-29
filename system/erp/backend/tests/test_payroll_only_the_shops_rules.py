"""Payroll deducts only by a rule the shop set.

Old code: a shop that never opened the payroll settings had its employees' lateness deducted twice over
and two hours taken for a missed punch; an employee with no shift was held to 9-21, so a month of 9-17
lost two thirds of its pay. Now, with no rule, the lateness is shown and nothing is deducted. A shop
that saved its rules keeps them.
"""
import os
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import text

from app.platform.tenancy.context import current_tenant_id
from tests.test_hr_ready import MONTH, _attend, _client, _headers, _session, _workspace

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

D = Decimal
SHIFT = "09:00-17:00"
ANSWERS = {"days_in_month": "24", "paid_leave_days": "4"}  # asked before the first payroll
SAVED = {"grace_period_minutes": "10", "late_penalty_multiplier": "2", "missing_checkout_penalty_hours": "2",
         "apply_missing_checkout_penalty": "True", "default_shift_start_hour": "9", "default_shift_end_hour": "21"}
WORK_DAYS = [d for d in range(1, 29) if datetime(2025, 2, d).weekday() != 4]  # February 2025 without its Fridays


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


def _pay(settings=None, *, shift=SHIFT, late=0, early=0, overtime=0, no_in=False, no_out=False, **employee):
    """The month's pay (7800 for 24 days of 8 hours) when only the first day isn't a full one."""
    from app.activities.general.modules.hr.services.payroll_engine import calculate_payroll

    days = []
    for d in WORK_DAYS:
        start, end = datetime(2025, 2, d, 9, tzinfo=UTC), datetime(2025, 2, d, 17, tzinfo=UTC)
        if d == WORK_DAYS[0]:
            start, end = start + timedelta(minutes=late), end + timedelta(minutes=overtime - early)
            start, end = None if no_in else start, None if no_out else end
        days.append({"check_in": start, "check_out": end, "status": "present"})
    cfg = {**ANSWERS, **(settings or {})}
    result = calculate_payroll({"monthly_salary": "7800", "shift_schedule": shift, **employee}, days, cfg, {}, month=MONTH)
    first = next(x for x in result["daily_breakdown"] if x["date"] == f"2025-02-{WORK_DAYS[0]:02d}")
    return result, first


@pytest.mark.parametrize("day, shown", [
    ({"late": 70}, {"late_minutes": 70, "credited_hours": 1.17}),
    ({"early": 60}, {"early_minutes": 60, "credited_hours": 1.0}),
    ({"no_out": True}, {"check_out": None, "note": "لم يسجل خروج"}),
    ({"no_in": True}, {"check_in": None, "note": "لم يسجل دخول"}),
])
def test_with_no_rule_it_is_shown_and_nothing_is_deducted(day, shown):
    result, first = _pay(**day)
    assert (result["net_salary"], result["lateness_deduction"], result["base_pay"]) == (D("7800.00"), 0, D("7800.00"))
    assert {k: first[k] for k in shown} == shown


def test_with_no_rule_an_unfinished_month_loses_only_the_days_not_worked():
    from app.activities.general.modules.hr.services.payroll_engine import calculate_payroll

    days = [{"check_in": datetime(2025, 2, d, 10, tzinfo=UTC), "check_out": datetime(2025, 2, d, 17, tzinfo=UTC), "status": "present"}
            for d in WORK_DAYS[:12]]
    result = calculate_payroll({"monthly_salary": "7800", "shift_schedule": SHIFT}, days, ANSWERS, {}, month=MONTH)
    assert result["lateness_minutes"] == 12 * 60 and result["lateness_deduction"] == 0
    assert result["net_salary"] == D("3900.00")  # 12 of 24 days


def test_an_employee_with_no_shift_is_not_held_to_an_assumed_one():
    result, first = _pay(shift="")
    assert result["net_salary"] == D("7800.00")
    assert (first["late_minutes"], first["early_minutes"], first["no_shift"]) == (0, 0, True)
    own, first = _pay({"default_shift_start_hour": "9", "default_shift_end_hour": "17"}, shift="", late=30)
    assert first["no_shift"] is False and first["late_minutes"] == 30  # the shift the shop set for them
    # A late rule alone doesn't bring an assumed shift back.
    ruled, _ = _pay({"late_penalty_multiplier": "1", "grace_period_minutes": "0"}, shift="", late=30)
    assert (ruled["net_salary"], ruled["lateness_deduction"]) == (D("7800.00"), 0)


def test_with_no_shift_there_is_no_overtime_and_a_day_is_one_day():
    """Nothing says where the overtime would start: the 12 hours of 9-21 were Mizan's, not the shop's."""
    from app.activities.general.modules.hr.services.payroll_engine import calculate_payroll, not_counted

    long, first = _pay(shift="", overtime=6 * 60)  # 9 to 23
    assert (long["overtime_hours"], long["overtime_pay"], long["net_salary"]) == (0, 0, D("7800.00"))
    assert first["work_hours"] == 14  # shown, and the run says it isn't counted
    assert not_counted(long["daily_breakdown"], {}) == {"overtime": True, "lateness": False, "missed_punches": 0}
    assert (long["hourly_rate"], long["shift_length"]) == (None, None)  # an hour has no price
    # Nor do the hours come back as base pay: two days, one of them 14 hours long, are two days' pay.
    days = [{"check_in": datetime(2025, 2, d, 9, tzinfo=UTC), "check_out": datetime(2025, 2, d, 23 if d == 1 else 15, tzinfo=UTC),
             "status": "present"} for d in WORK_DAYS[:2]]
    two = calculate_payroll({"monthly_salary": "7800"}, days, ANSWERS, {}, month=MONTH)
    assert two["net_salary"] == D("650.00")
    # A missing punch leaves the hours unknown: none are made up, and the day is still a day.
    half, first = _pay(shift="", no_out=True)
    assert (first["work_hours"], half["net_salary"]) == (0, D("7800.00"))


@pytest.mark.parametrize("missing", ["no_in", "no_out"])
def test_with_no_shift_a_missed_punch_has_no_price_and_the_run_says_so(missing):
    from app.activities.general.modules.hr.services.payroll_engine import not_counted

    pay, first = _pay({**SAVED, "default_shift_start_hour": "", "default_shift_end_hour": ""}, shift="", **{missing: True})
    assert (pay["net_salary"], pay["lateness_deduction"], pay["missing_scan_minutes"]) == (D("7800.00"), 0, 0)
    assert first["punch_not_deducted"] and "خصم" not in first["note"]
    rules = {"late_penalty_multiplier": "2", "apply_missing_checkout_penalty": "True", "missing_checkout_penalty_hours": "2"}
    assert not_counted(pay["daily_breakdown"], rules) == {"overtime": True, "lateness": True, "missed_punches": 1}
    # What the shop doesn't count for anyone isn't listed; nor is lateness for who is excused from it.
    assert not_counted(pay["daily_breakdown"], {**rules, "overtime_enabled": "False"}, True) == \
        {"overtime": False, "lateness": False, "missed_punches": 1}


def test_no_hours_are_made_up_anywhere():
    from app.activities.general.modules.hr.services.payroll_engine import calculate_payroll, not_counted, parse_shift

    assert parse_shift("", {}) is None and parse_shift("صباحي", {}) is None
    # A shift that can't be read is no shift: nobody is late against a 9 o'clock the shop never wrote.
    pay, first = _pay({"late_penalty_multiplier": "2", "grace_period_minutes": "0"}, shift="صباحي", late=120, early=60)
    assert (pay["net_salary"], first["late_minutes"], first["early_minutes"]) == (D("7800.00"), 0, 0)
    assert not_counted(pay["daily_breakdown"], {})
    # Paid leave and an errand are a day's pay each, with no hours said to be worked.
    days = [{"check_in": datetime(2025, 2, d, 9, tzinfo=UTC), "check_out": None, "status": s} for d, s in ((1, "leave"), (2, "mission"))]
    away = calculate_payroll({"monthly_salary": "7800"}, days, ANSWERS, {}, month=MONTH)
    assert (away["net_salary"], away["total_hours"]) == (D("650.00"), 0)
    # Extra days are priced by the day.
    extra, _ = _pay({"days_in_month": "20"}, shift="")
    assert (extra["base_pay"], extra["bonus_payment"]) == (D("7800.00"), D("1560.00"))  # 24 days of a month of 20


def test_hours_the_shop_set_count_overtime_and_ask_nothing():
    from app.activities.general.modules.hr.services.payroll_engine import calculate_payroll, not_counted

    default = {"default_shift_start_hour": "9", "default_shift_end_hour": "17"}
    for settings, shift in ((default, ""), ({}, SHIFT)):  # the shop's default shift, or the employee's own
        paid, first = _pay(settings, shift=shift, overtime=120)
        assert first["overtime_hours"] == 2 and paid["overtime_pay"] == D("81.25")  # 2 × 7800 ÷ (24 × 8)
        assert not_counted(paid["daily_breakdown"], settings) is None
    # A temporary shift is the shop's too: the salary is divided by its hours, not by Mizan's 12.
    days = [{"check_in": datetime(2025, 2, d, 9, tzinfo=UTC), "check_out": datetime(2025, 2, d, 19 if d == 1 else 17, tzinfo=UTC),
             "status": "present", "shift_override": SHIFT if d == 1 else None} for d in WORK_DAYS]
    one = calculate_payroll({"monthly_salary": "7800"}, days, ANSWERS, {}, month=MONTH)
    assert (one["base_pay"], one["overtime_pay"]) == (D("7800.00"), D("81.25"))
    assert not_counted(one["daily_breakdown"], {})  # the other days still have none


def test_the_shops_own_rules_are_kept():
    """10 minutes' grace, then double; two hours for a missed punch: 7800 / (24 × 8) = 40.625 an hour."""
    late, first = _pay(SAVED, late=70)
    assert first["late_minutes"] == 60 and late["lateness_deduction"] == D("81.25")
    assert late["net_salary"] == D("7671.35")  # and the 70 minutes themselves aren't paid
    early, _ = _pay(SAVED, early=60)
    assert early["net_salary"] == D("7718.75")


@pytest.mark.parametrize("missed, note", [({"no_in": True}, "افتراض دخول وخصم 2 ساعة"), ({"no_out": True}, "افتراض خروج وخصم 2 ساعة")])
def test_a_missed_punch_costs_the_shops_hours_once_whichever_it_is(missed, note):
    """Old code: a missed check-out also ended the day two hours early, so it cost four; and a missed check-in, read as
    arriving at 17:00, 470 minutes late on top of the two hours."""
    pay, first = _pay(SAVED, **missed)
    assert (first["late_minutes"], first["early_minutes"], first["work_hours"], first["note"]) == (0, 0, 8.0, note)
    assert (pay["missing_scan_minutes"], pay["lateness_deduction"], pay["net_salary"]) == (120, D("81.25"), D("7718.75"))
    half, first = _pay({**SAVED, "missing_checkout_penalty_hours": "1.5"}, **missed)
    assert half["lateness_deduction"] == D("60.94") and "وخصم 1.5 ساعة" in first["note"]


def test_a_missed_check_in_costs_nothing_when_the_shop_deducts_nothing():
    off, _ = _pay({**SAVED, "apply_missing_checkout_penalty": "False"}, no_in=True)
    assert off["net_salary"] == D("7800.00")


def test_lateness_cancels_overtime_only_when_the_shop_said_so():
    kept, first = _pay(late=40, overtime=120)
    assert first["overtime_hours"] == 1.33 and kept["overtime_pay"] > 0
    own_limit, first = _pay(late=40, overtime=120, max_lateness_before_overtime_cancellation=15)
    assert first["overtime_hours"] == 0 and own_limit["overtime_pay"] == 0
    # No number counts for less than another (30 used to, being the one the column filled in by itself).
    for settings in (None, SAVED):
        assert _pay(settings, late=45, overtime=120, max_lateness_before_overtime_cancellation=30)[1]["overtime_hours"] == 0
        assert _pay(settings, late=45, overtime=120)[1]["overtime_hours"] == 1.25


async def test_the_migration_clears_only_the_limit_the_column_filled_in():
    from app.db.base import engine
    from app.db.migrations import MIGRATIONS

    column, schema = "max_lateness_before_overtime_cancellation", f"hr_limit_{uuid.uuid4().hex[:8]}"
    try:
        async with engine.begin() as conn:
            await conn.execute(text(f"CREATE SCHEMA {schema}"))
            await conn.execute(text(f"SET LOCAL search_path TO {schema}"))
            await conn.execute(text(f"CREATE TABLE hr_employees (name text, {column} integer DEFAULT 30)"))
            await conn.execute(text("INSERT INTO hr_employees (name) VALUES ('nobody set it')"))
            await conn.execute(text("INSERT INTO hr_employees VALUES ('none', NULL), ('0', 0), ('15', 15), ('45', 45)"))
            sql = dict(MIGRATIONS)["hr/20261228_01_no_overtime_limit_nobody_set.sql"]
            await (await conn.get_raw_connection()).driver_connection.execute(sql)  # whole, as the runner sends it
            await conn.execute(text("INSERT INTO hr_employees (name) VALUES ('new')"))
            rows = (await conn.execute(text("SELECT * FROM hr_employees"))).all()
        assert dict(tuple(r) for r in rows) == {"nobody set it": None, "none": None, "0": 0, "15": 15, "45": 45, "new": None}
    finally:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))


async def test_a_new_employee_gets_no_overtime_limit_nobody_typed():
    ws = await _workspace()
    h = _headers(ws, "admin")
    async with _client() as c:
        made = await c.post("/hr/employees", headers=h, json={"name": "موظف جديد", "monthly_salary": "3000"})
        assert made.status_code in (200, 201), made.text
        read = lambda: c.get("/hr/employees", headers=h, params={"q": "موظف جديد"})  # noqa: E731
        items = (await read()).json()
        row = (items["items"] if isinstance(items, dict) else items)[0]
        assert row["max_lateness_before_overtime_cancellation"] is None
        await c.put(f"/hr/employees/{row['id']}", headers=h, json={"max_lateness_before_overtime_cancellation": 0})
        items = (await read()).json()
        assert (items["items"] if isinstance(items, dict) else items)[0]["max_lateness_before_overtime_cancellation"] == 0


async def test_the_settings_say_no_rule_until_the_shop_sets_one():
    ws = await _workspace()
    h = _headers(ws, "admin")
    rules = ("grace_period_minutes", "late_penalty_multiplier", "missing_checkout_penalty_hours", "default_shift_start_hour",
             "default_shift_end_hour")
    async with _client() as c:
        fresh = (await c.get("/hr/settings", headers=h)).json()
        assert [fresh[k] for k in rules] == [None] * 5 and fresh["apply_missing_checkout_penalty"] is False
        saved = (await c.put("/hr/settings", headers=h, json={"settings": {"late_penalty_multiplier": "1", "grace_period_minutes": 5}})).json()
        assert (float(saved["late_penalty_multiplier"]), saved["grace_period_minutes"]) == (1, 5)
        # Saving something else leaves the rule; emptying it removes it.
        assert float((await c.put("/hr/settings", headers=h, json={"settings": {"weekend_day": 5}})).json()["late_penalty_multiplier"]) == 1
        cleared = (await c.put("/hr/settings", headers=h, json={"settings": {"late_penalty_multiplier": None, "weekend_day": None}})).json()
        assert (cleared["late_penalty_multiplier"], cleared["grace_period_minutes"], cleared["weekend_day"]) == (None, 5, 5)
        log = (await c.get("/hr/audit-log", headers=h, params={"entity_type": "payroll_settings"})).json()["items"]
        assert log[0]["details"] == {"late_penalty_multiplier": {"from": 1, "to": None}}
        # Whether the shop records attendance is an answer: it changes, and an empty one takes nothing back.
        for sent, kept in ((False, False), (None, False), (True, True)):
            assert (await c.put("/hr/settings", headers=h, json={"settings": {"records_attendance": sent}})).json()["records_attendance"] is kept


async def test_the_payslip_says_it_was_not_deducted():
    from app.activities.general.modules.hr.services import payroll, payslips
    from app.activities.general.modules.hr.services.reports import NO_SHIFT, UNDEDUCTED

    ws = await _workspace()
    late_emp, no_shift_emp = ws["emps"]
    db, user = await _session(ws)
    async with db:
        await db.execute(text("UPDATE hr_employees SET shift_schedule = NULL WHERE id = :e"), {"e": no_shift_emp})
        for emp in ws["emps"]:
            await _attend(db, emp, 3, ci=10)
        await db.commit()
        await payroll.calculate_payroll_month(db, MONTH, str(user.id))
        entries = dict((await db.execute(text("SELECT employee_id, lateness_deduction FROM hr_payroll_entries"))).all())
        assert entries == {late_emp: 0, no_shift_emp: 0}
        for emp, note in ((late_emp, UNDEDUCTED), (no_shift_emp, NO_SHIFT)):
            assert note in await payslips.employee_report(db, emp, MONTH)
        # The day's length the engine divides by is nobody's shift: with none set, the slip counts days.
        slip = await payslips.employee_report(db, no_shift_emp, MONTH)
        assert "غير محددة" in slip and "1 يوم × " in slip and "أجر اليوم" in slip
        assert "ساعات المناوبة" not in slip and "الساعات المطلوبة" not in slip and "لم تُخصم" not in slip
        assert "ساعات المناوبة" in await payslips.employee_report(db, late_emp, MONTH)
        assert "وما اتخصمش عنهم حاجة" in await payslips.employee_report(db, late_emp, MONTH, "ticket")


async def test_the_run_names_who_has_no_shift_until_there_is_one():
    ws = await _workspace()
    own_shift, no_shift = ws["emps"]
    h = _headers(ws, "admin")
    db, _user = await _session(ws)
    async with db:
        await db.execute(text("UPDATE hr_employees SET shift_schedule = NULL WHERE id = :e"), {"e": no_shift})
        for emp in ws["emps"]:
            await _attend(db, emp, 3, co=23)
        await db.commit()
    async with _client() as c:
        async def run() -> dict:
            assert (await c.post("/hr/payroll/calculate", headers=h, json={"month": MONTH})).status_code == 200
            return {uuid.UUID(r["employee_id"]): r for r in (await c.get("/hr/payroll", headers=h, params={"month": MONTH})).json()}

        rows = await run()
        assert rows[own_shift]["not_counted"] is None
        assert rows[no_shift]["not_counted"] == {"overtime": True, "lateness": False, "missed_punches": 0}
        assert D(rows[own_shift]["overtime_pay"]) > 0 and D(rows[no_shift]["overtime_pay"]) == 0
        # An amount can still be added by hand.
        assert (await c.put(f"/hr/payroll/{rows[no_shift]['id']}", headers=h, json={"bonus": "150.00"})).status_code == 200
        # A shop that counts no overtime at all has nothing to be told.
        await c.put("/hr/settings", headers=h, json={"settings": {"overtime_enabled": False}})
        assert (await run())[no_shift]["not_counted"] is None
        # With the shift set, it is counted and no longer mentioned.
        await c.put("/hr/settings", headers=h, json={"settings": {"overtime_enabled": True}})
        await c.put(f"/hr/employees/{no_shift}", headers=h, json={"shift_schedule": SHIFT})
        row = (await run())[no_shift]
        assert row["not_counted"] is None and D(row["overtime_pay"]) > 0


async def test_a_salary_paid_without_attendance_mentions_no_lateness():
    from app.activities.general.modules.hr.services import payroll, payslips
    from app.activities.general.modules.hr.services.reports import NO_SHIFT, UNDEDUCTED

    ws = await _workspace()
    late_emp, no_shift_emp = ws["emps"]
    db, user = await _session(ws)
    async with db:
        await db.execute(text("UPDATE hr_employees SET shift_schedule = NULL WHERE id = :e"), {"e": no_shift_emp})
        await _attend(db, late_emp, 3, ci=10)  # recorded before the shop said it doesn't
        await db.execute(text("INSERT INTO hr_settings (key, value) VALUES ('records_attendance', 'False')"))
        await db.commit()
        await payroll.calculate_payroll_month(db, MONTH, str(user.id))
        for emp in ws["emps"]:
            for kind in ("detailed", "ticket"):
                slip = await payslips.employee_report(db, emp, MONTH, kind)
                assert UNDEDUCTED not in slip and NO_SHIFT not in slip and "التأخير" not in slip
