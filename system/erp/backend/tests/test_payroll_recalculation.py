"""A month is approved on what is there when it's approved, and paid as approved. An advance given after the salaries
were calculated used to leave the safe, show on the slip and never be deducted: not by its month, and not by the
next, which took only advances dated in it."""
import asyncio
import os
from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import text

from app.core.exceptions import ConflictError
from app.platform.tenancy.context import bound_tenant_id, current_tenant_id
from tests.test_hr_ready import MONTH, _attend, _client, _headers, _session, _workspace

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


async def _whole_salaries(db) -> None:
    """The shop pays 2600 whole to each: nothing here is about attendance."""
    await db.execute(text("INSERT INTO hr_settings (key, value) VALUES ('records_attendance', 'False')"))
    await db.commit()


async def _give(db, user, ws, amount, day, kind="سلفة", emp=None) -> str:
    from app.activities.general.modules.hr.routes import hr as routes
    from app.activities.general.modules.hr.schemas import AdvanceCreate

    safe = {"safe_id": ws["safe_id"]} if kind == "سلفة" else {}
    return (await routes.add_advance(AdvanceCreate(employee_id=emp or ws["emps"][0], amount=D(amount), date=day, record_type=kind, **safe),
                                     db=db, current_user=user))["id"]


async def _entry(db, emp, month=MONTH):
    return (await db.execute(text("""
        SELECT pe.* FROM hr_payroll_entries pe JOIN hr_payroll_periods p ON p.id = pe.period_id
        WHERE pe.employee_id = :e AND p.month = :m
    """), {"e": emp, "m": month})).mappings().first()


async def _run(db, user, month, *steps) -> None:
    from app.activities.general.modules.hr.services import payroll

    for step in steps:
        await {"calculate": payroll.calculate_payroll_month, "submit": payroll.submit_payroll_period,
               "approve": payroll.approve_payroll_period, "reopen": payroll.reopen_payroll_period}[step](db, month, str(user.id))


async def _pay(db, user, ws, month=MONTH) -> float:
    from app.activities.general.modules.hr.services import payroll

    return await payroll.pay_payroll_period(db, month, str(user.id), safe_id=ws["safe_id"])


# ── The month is what it was calculated from ─────────────────────────────────────────────────

async def test_an_advance_after_the_calculation_stops_each_step_until_it_is_calculated_again():
    ws = await _workspace()
    emp, h = ws["emps"][0], _headers(ws, "admin")
    db, user = await _session(ws)
    async with db, _client() as c:
        step = lambda s: c.post(f"/hr/payroll/period/{s}", params={"month": MONTH}, headers=h)  # noqa: E731
        await _whole_salaries(db)
        await _run(db, user, MONTH, "calculate")
        assert (await c.get("/hr/payroll/period", params={"month": MONTH}, headers=h)).json()["changed"] == []
        await _give(db, user, ws, "300", date(2025, 2, 28))

        r = await step("submit")
        assert r.status_code == 409 and r.json()["detail"] == \
            "في حاجة اتغيرت بعد الحساب: موظف أ (سلفة 300.00 بتاريخ 28 فبراير). احسب تاني."
        [who] = (await c.get("/hr/payroll/period", params={"month": MONTH}, headers=h)).json()["changed"]
        assert (who["name"], who["changes"]) == ("موظف أ", [{"what": "advance", "change": "added", "amount": "300.00", "date": "2025-02-28"}])

        await _run(db, user, MONTH, "calculate", "submit")
        assert (await _entry(db, emp))["net_salary"] == D("2300.00")
        # In review too, and what is calculated again in review stays there for the approver.
        await _give(db, user, ws, "100", date(2025, 2, 28))
        assert (await step("approve")).status_code == 409
        await _run(db, user, MONTH, "calculate", "approve")
        assert (await _entry(db, emp))["net_salary"] == D("2200.00")


async def test_a_bonus_a_deduction_the_attendance_and_a_cancelled_advance_stop_it_too():
    from app.activities.general.modules.hr.routes import hr as routes
    from app.activities.general.modules.hr.services import payroll, recalculation

    ws = await _workspace()
    a, b = ws["emps"]
    db, user = await _session(ws)

    async def said():
        return [(p["name"], [(c["what"], c.get("change")) for c in p["changes"]])
                for p in await recalculation.changed(db, await payroll.get_period(db, MONTH), MONTH)]

    async with db:
        await _attend(db, a, 3)
        await db.commit()
        old = await _give(db, user, ws, "10", date(2025, 2, 5))
        await _run(db, user, MONTH, "calculate")
        assert await said() == []
        await _give(db, user, ws, "50", date(2025, 2, 6), "مكافأة")
        await _give(db, user, ws, "20", date(2025, 2, 6), "خصم", b)
        await _attend(db, b, 4)
        await db.commit()
        await routes.cancel_advance(old, None, db=db, current_user=user)
        assert await said() == [("موظف أ", [("bonus", "added"), ("advance", "removed")]),
                                ("موظف ب", [("deduction", "added"), ("attendance", None)])]
        with pytest.raises(ConflictError):
            await payroll.submit_payroll_period(db, MONTH, str(user.id))
        await db.rollback()
        await _run(db, user, MONTH, "calculate", "submit")
        assert await said() == []


async def test_calculating_again_keeps_what_was_typed_on_a_salary():
    from app.activities.general.modules.hr.services import payroll

    ws = await _workspace()
    emp = ws["emps"][0]
    db, user = await _session(ws)
    async with db:
        await _whole_salaries(db)
        await _give(db, user, ws, "50", date(2025, 2, 6), "مكافأة")
        await _run(db, user, MONTH, "calculate")
        await payroll.update_payroll_entry(db, (await _entry(db, emp))["id"], D("200"), D("30"), D("-5"), "وعدناه", user.id)
        await _give(db, user, ws, "300", date(2025, 2, 28))
        await _give(db, user, ws, "25", date(2025, 2, 28), "مكافأة")
        await _run(db, user, MONTH, "calculate")
        e = await _entry(db, emp)
        # 150 typed over the first bonus, and the new one with it.
        assert (e["bonus"], e["deductions"], e["drawer_variance"], e["advances"]) == (D("225.00"), D("30.00"), D("-5.00"), D("300.00"))
        assert e["net_salary"] == D("2490.00") and e["notes"] == "وعدناه"


async def test_whoever_was_stopped_after_the_calculation_is_calculated_again_too():
    """Only the active were: a change to one stopped since would have held the month for good."""
    from app.activities.general.modules.hr.routes import hr as routes

    ws = await _workspace()
    emp = ws["emps"][0]
    db, user = await _session(ws)
    async with db:
        await _whole_salaries(db)
        given = await _give(db, user, ws, "300", date(2025, 2, 10))
        await _run(db, user, MONTH, "calculate")
        await db.execute(text("UPDATE hr_employees SET is_active = FALSE WHERE id = :e"), {"e": emp})
        await db.commit()
        await routes.cancel_advance(given, None, db=db, current_user=user)
        with pytest.raises(ConflictError):
            await _run(db, user, MONTH, "submit")
        await db.rollback()
        await _run(db, user, MONTH, "calculate", "submit")
        assert (await _entry(db, emp))["net_salary"] == D("2600.00")


# ── An approved month is paid as approved ────────────────────────────────────────────────────

async def test_a_raise_and_an_advance_after_the_approval_are_the_next_months():
    from app.activities.general.modules.hr.services import payslips

    ws = await _workspace()
    emp, h = ws["emps"][0], _headers(ws, "admin")
    db, user = await _session(ws)
    async with db, _client() as c:
        await _whole_salaries(db)
        await _run(db, user, MONTH, "calculate", "submit", "approve")
        await db.execute(text("UPDATE hr_employees SET monthly_salary = 3000 WHERE id = :e"), {"e": emp})
        await db.commit()
        given = await _give(db, user, ws, "300", date(2025, 2, 28))  # dated in the approved month itself
        with pytest.raises(ConflictError):  # its own deductions are still closed
            await _give(db, user, ws, "5", date(2025, 2, 28), "خصم")
        await db.rollback()
        [who] = (await c.get("/hr/payroll/period", params={"month": MONTH}, headers=h)).json()["changed"]
        assert [x["what"] for x in who["changes"]] == ["salary", "advance"]

        r = await c.post("/hr/payroll/period/pay", params={"month": MONTH}, json={"safe_id": str(ws["safe_id"])}, headers=h)
        assert r.status_code == 200 and r.json()["total"] == 5200.0  # as approved
        assert "2025-02-28" not in await payslips.employee_report(db, emp, MONTH, "ticket")
        await _run(db, user, NEXT, "calculate", "submit", "approve")
        e = await _entry(db, emp, NEXT)
        assert (e["base_salary"], e["advances"], e["net_salary"]) == (D("3000.00"), D("300.00"), D("2700.00"))
        await _run(db, user, "2025-04", "calculate")
        assert (await _entry(db, emp, "2025-04"))["advances"] == 0
        assert await db.scalar(text("SELECT p.month FROM hr_advances a JOIN hr_payroll_periods p ON p.id = a.collected_in_period_id "
                                    "WHERE a.id = :i"), {"i": given}) == NEXT


async def test_an_approved_salary_of_a_closed_month_is_still_paid_after_a_raise():
    """Its month can't be reopened, so refusing here would have left the salaries unpayable."""
    from app.activities.general.modules.finance.routes import periods

    ws = await _workspace()
    db, user = await _session(ws)
    async with db:
        await _whole_salaries(db)
        await _run(db, user, MONTH, "calculate", "submit", "approve")
        await periods.close_period(MONTH, db=db, current_user=user)
        await db.execute(text("UPDATE hr_employees SET monthly_salary = 3000 WHERE id = :e"), {"e": ws["emps"][0]})
        await db.commit()
        await _give(db, user, ws, "300", date(2025, 2, 28))
        assert await db.scalar(text("SELECT status FROM accounting_periods WHERE month = :m"), {"m": MONTH}) == "closed"
        assert await _pay(db, user, ws) == 5200.0


# ── Advances from earlier months are seen before the approval ────────────────────────────────

async def test_earlier_advances_are_listed_and_each_can_be_left_out_or_settled():
    ws = await _workspace()
    a, b = ws["emps"]
    h = _headers(ws, "admin")
    db, user = await _session(ws)
    async with db, _client() as c:
        await _whole_salaries(db)
        old = await _give(db, user, ws, "100", date(2024, 11, 5), emp=b)
        gone = await _give(db, user, ws, "250", date(2025, 1, 20))
        own = await _give(db, user, ws, "40", date(2025, 2, 3))
        await _give(db, user, ws, "15", date(2025, 1, 9), "خصم")  # a month's own: no other collects it

        async def earlier():
            r = (await c.get("/hr/payroll/period", params={"month": MONTH}, headers=h)).json()
            assert r["changed"] == []  # each choice calculates its employee again
            return [(x["name"], x["amount"], x["date"], x["state"], x["reason"]) for x in r["earlier_advances"]]

        def decide(i, **body):
            return c.post(f"/hr/payroll/period/earlier-advances/{i}", params={"month": MONTH}, json=body, headers=h)

        assert (await c.get("/hr/payroll/period", params={"month": MONTH}, headers=h)).json()["earlier_advances"] == []
        await _run(db, user, MONTH, "calculate")
        assert await earlier() == [("موظف أ", "250.00", "2025-01-20", "collect", None), ("موظف ب", "100.00", "2024-11-05", "collect", None)]
        assert (await _entry(db, a))["net_salary"] == D("2310.00")

        for body in ({"state": "left_out"}, {"state": "settled", "reason": "  "}, {"state": "lost", "reason": "x"}):
            assert (await decide(old, **body)).status_code == 422
        assert (await decide(own, state="left_out", reason="x")).status_code == 409  # not an earlier one
        assert (await decide(old, state="left_out", reason="اتفقنا على مارس")).status_code == 200
        assert (await decide(gone, state="settled", reason="اتخصمت من مرتب يناير")).status_code == 200
        await db.rollback()
        assert await earlier() == [("موظف أ", "250.00", "2025-01-20", "settled", "اتخصمت من مرتب يناير"),
                                   ("موظف ب", "100.00", "2024-11-05", "left_out", "اتفقنا على مارس")]
        assert ((await _entry(db, a))["net_salary"], (await _entry(db, b))["net_salary"]) == (D("2560.00"), D("2600.00"))
        # Undone, and marked again by whoever reviews it.
        assert (await decide(gone, state="collect")).status_code == 200
        await db.rollback()
        assert (await _entry(db, a))["net_salary"] == D("2310.00")
        await _run(db, user, MONTH, "submit")
        assert (await decide(gone, state="settled", reason="اتخصمت من مرتب يناير")).status_code == 200
        await db.rollback()
        await _run(db, user, MONTH, "approve")
        assert (await decide(gone, state="collect")).status_code == 409
        r = await c.post(f"/hr/advances/{gone}/cancel", json={"reason": "x"}, headers=h)
        assert r.status_code == 409 and "اتسوّت" in r.json()["detail"]

        # March is asked about the one left out, and never sees the settled one.
        await db.rollback()
        await _run(db, user, NEXT, "calculate", "submit", "approve")
        assert ((await _entry(db, a, NEXT))["advances"], (await _entry(db, b, NEXT))["advances"]) == (0, D("100.00"))
        said = (await db.execute(text("SELECT action_type, reason FROM hr_audit_log WHERE entity_type = 'advance' "
                                      "AND action_type IN ('leave_out', 'settle', 'collect') ORDER BY created_at"))).all()
        assert [tuple(x) for x in said] == [("leave_out", "اتفقنا على مارس"), ("settle", "اتخصمت من مرتب يناير"),
                                            ("collect", ""), ("settle", "اتخصمت من مرتب يناير")]


# ── An advance is collected once, by the next month approved ─────────────────────────────────

async def test_an_advance_no_month_collected_is_collected_by_the_next_one_and_never_twice():
    from app.activities.general.modules.hr.routes import hr as routes
    from app.activities.general.modules.hr.services import payslips

    ws = await _workspace()
    emp = ws["emps"][0]
    db, user = await _session(ws)
    async with db:
        await _whole_salaries(db)
        early = await _give(db, user, ws, "100", date(2025, 1, 20))  # in a month the shop never ran
        await _run(db, user, MONTH, "calculate", "submit", "approve")
        await _pay(db, user, ws)
        assert (await _entry(db, emp))["advances"] == D("100.00")
        late = await _give(db, user, ws, "300", date(2025, 2, 28))  # February is paid; its cash leaves today
        with pytest.raises(ConflictError):  # what changes a paid month's own pay is still refused
            await _give(db, user, ws, "5", date(2025, 2, 28), "خصم")
        await db.rollback()

        await _run(db, user, NEXT, "calculate", "submit", "approve")
        assert (await _entry(db, emp, NEXT))["advances"] == D("300.00")
        slip = await payslips.employee_report(db, emp, NEXT, "ticket")
        assert "2025-02-28" in slip and "300.00" in slip and "2025-01-20" not in slip
        assert "2025-02-28" not in await payslips.employee_report(db, emp, MONTH, "ticket")
        assert "2025-01-20" in await payslips.employee_report(db, emp, MONTH)
        months = dict((await db.execute(text("SELECT a.id::text, p.month FROM hr_advances a JOIN hr_payroll_periods p "
                                             "ON p.id = a.collected_in_period_id"))).all())
        assert months == {early: MONTH, late: NEXT}
        with pytest.raises(HTTPException) as e:
            await routes.cancel_advance(late, None, db=db, current_user=user)
        assert e.value.status_code == 409 and NEXT in e.value.detail
        await db.rollback()

        # Reopened, March gives it back; it is free to be cancelled or collected again.
        await _run(db, user, NEXT, "reopen")
        assert await db.scalar(text("SELECT collected_in_period_id FROM hr_advances WHERE id = :i"), {"i": late}) is None
        await _run(db, user, NEXT, "submit", "approve")
        await _run(db, user, "2025-04", "calculate")
        assert (await _entry(db, emp, "2025-04"))["advances"] == 0


async def test_two_months_calculated_with_the_same_advance_dont_both_collect_it():
    from app.activities.general.modules.hr.services import payroll

    ws = await _workspace()
    emp = ws["emps"][0]
    db, user = await _session(ws)
    other, _ = await _session(ws)
    async with db, other:
        await _whole_salaries(db)
        await _give(db, user, ws, "300", date(2025, 2, 10))
        for month in (MONTH, NEXT):
            await _run(db, user, month, "calculate", "submit")
            assert (await _entry(db, emp, month))["advances"] == D("300.00")
        done = await asyncio.gather(payroll.approve_payroll_period(db, MONTH, str(user.id)),
                                    payroll.approve_payroll_period(other, NEXT, str(user.id)), return_exceptions=True)
        assert sorted(type(r).__name__ for r in done) == ["ConflictError", "float"]
        await db.rollback()
        await other.rollback()
        left = MONTH if isinstance(done[0], ConflictError) else NEXT
        await _run(db, user, left, "calculate", "approve")
        assert (await _entry(db, emp, left))["advances"] == 0


async def test_an_advance_over_the_pay_takes_what_there_is_and_the_rest_is_shown_and_collected_next():
    from app.activities.general.modules.hr.services import payslips

    ws = await _workspace()
    emp = ws["emps"][0]
    db, user = await _session(ws)
    async with db:
        await _whole_salaries(db)
        await _give(db, user, ws, "3000", date(2025, 2, 10))
        await _run(db, user, MONTH, "calculate", "submit", "approve")
        e = await _entry(db, emp)
        assert (e["net_salary"], e["advances"], e["advances_carried"]) == (0, D("3000.00"), D("400.00"))
        for kind in ("ticket", "detailed"):
            slip = await payslips.employee_report(db, emp, MONTH, kind)
            assert "مرحّلة للشهر التالي" in slip and "400.00" in slip
        await _pay(db, user, ws)
        await _run(db, user, NEXT, "calculate", "submit", "approve")
        e = await _entry(db, emp, NEXT)
        assert (e["advances"], e["net_salary"], e["advances_carried"]) == (D("400.00"), D("2200.00"), 0)  # not the 3000 again
        assert f"من رواتب شهر {MONTH}" in await payslips.employee_report(db, emp, NEXT, "ticket")
        # The month it came from can't take the rest back from a month that collected it.
        await db.execute(text("UPDATE hr_payroll_periods SET status = 'approved' WHERE tenant_id = :t AND month = :m"),
                         {"t": bound_tenant_id(), "m": MONTH})
        await db.commit()
        with pytest.raises(ConflictError, match=NEXT):
            await _run(db, user, MONTH, "reopen")


# ── Months from before the link ──────────────────────────────────────────────────────────────

async def test_the_migration_links_what_a_month_deducted_and_leaves_what_it_missed():
    from pathlib import Path

    from app.activities.general.modules.hr.services import payslips
    from app.activities.general.modules import hr

    ws = await _workspace()
    emp = ws["emps"][0]
    db, user = await _session(ws)
    async with db:
        await _whole_salaries(db)
        taken = await _give(db, user, ws, "200", date(2025, 2, 20))
        await _run(db, user, MONTH, "calculate", "submit", "approve")
        await _pay(db, user, ws)
        missed = await _give(db, user, ws, "300", date(2025, 2, 5))  # dated earlier, given after
        t = {"t": bound_tenant_id()}
        await db.execute(text("UPDATE hr_advances SET collected_in_period_id = NULL WHERE tenant_id = :t"), t)
        await db.execute(text("UPDATE hr_payroll_entries SET calculated_from = NULL WHERE tenant_id = :t"), t)
        await db.commit()
        sql = (Path(hr.__path__[0]) / "migrations" / "20261228_02_advances_collected_once.sql").read_text(encoding="utf-8")
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        await (await db.connection()).exec_driver_sql(sql[sql.index("UPDATE hr_advances"):])
        await db.execute(text("SELECT set_config('app.bypass', 'off', true)"))
        await db.commit()
        linked = dict((await db.execute(text("SELECT id::text, collected_in_period_id IS NOT NULL FROM hr_advances"))).all())
        assert linked == {taken: True, missed: False}
        slip = await payslips.employee_report(db, emp, MONTH, "ticket")
        assert "2025-02-20" in slip and "2025-02-05" not in slip
        await _run(db, user, NEXT, "calculate")
        assert (await _entry(db, emp, NEXT))["advances"] == D("300.00")
        # A month calculated before and not paid yet: its advances' total is compared.
        await db.execute(text("UPDATE hr_payroll_entries SET calculated_from = NULL, advances = 0 WHERE tenant_id = :t"), t)
        await db.commit()
        with pytest.raises(ConflictError, match="السلف كانت 0.00 وبقت 300.00"):
            await _run(db, user, NEXT, "submit")
