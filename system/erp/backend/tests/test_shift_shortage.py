"""A shift closed short, and its cashier's pay (hr's services/shortages.py): nothing comes off a salary by itself, what whoever
prepares the payroll decides does, and what the shift's shortage turns out to be later is followed. The whole difference used to
go on the pay at the closing, and nobody was asked."""
import asyncio
import re
import uuid
from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from app.activities.general.modules.hr.services import shortages
from app.db.base import AsyncSessionLocal
from app.platform.tenancy import clock
from app.platform.tenancy.context import bind_tenant
from tests.shortage_steps import approved, call, decide, hired, lines, net
from tests.test_accounting_ledger import _balances
from tests.test_ready_finance import _sql, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_returns_in_a_closed_month import _shop as _open_shop

FIRST = clock.today().replace(day=1)
LAST = (FIRST - timedelta(days=1)).replace(day=1)
MONTH, BEFORE = f"{FIRST:%Y-%m}", f"{LAST:%Y-%m}"


async def _shut(env, short, on: date = FIRST, *, hour: int = 10, who: str = "admin", branch: str = "warehouse_id", counted: bool = True) -> uuid.UUID:
    """A shift of that day, counted and closed `short` (below zero: over)."""
    shift, at = uuid.uuid4(), clock.day_start(on) + timedelta(hours=hour)
    await _sql(env, """INSERT INTO shifts (id, cashier_id, warehouse_id, status, initial_amount, started_at, closed_at, expected_balance, closing_balance, difference)
                       VALUES (:i, :u, :w, 'closed', 0, CAST(:at AS timestamptz), CAST(:at AS timestamptz) + interval '1 hour', 1000, :counted, :difference)""",
               i=shift, u=env["users"][who], w=env[branch], at=at, counted=1000 - short if counted else None, difference=-short if counted else None)
    return shift


async def _turns_out(env, shift, short) -> None:
    """Its shortage is another one now: a sale arrived late, or a payment was never taken."""
    await _sql(env, "UPDATE shifts SET difference = :d WHERE id = :s AND tenant_id = :t", d=-short, s=shift, t=env["tenant_id"])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        await shortages.follow(s, shift, env["users"]["admin"])
        await s.commit()


async def _posted(env, shift) -> None:
    """The closing's entry: a loss of the whole shortage."""
    from app.activities.general.modules.accounting.posting.pos import on_shift_closed
    from app.activities.general.modules.pos.models import Shift

    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        await on_shift_closed(s, shift=await s.get(Shift, shift), user_id=env["users"]["admin"])
        await s.commit()


async def _hr_on(env) -> None:
    await _sql(env, "UPDATE tenants SET active_modules = active_modules || CAST(:hr AS jsonb) WHERE id = :t", hr='["hr"]', t=env["tenant_id"])


async def _shop(accounting: bool) -> dict:
    """A shop with an open shift, and the employees' module."""
    env = await _open_shop(accounting)
    await _hr_on(env)
    return env


async def _employed() -> dict:
    env = await _shop(False)
    env["employee"] = await hired(env)
    return env


def _said(rows: list[dict]) -> list[tuple]:
    return [(x["state"], D(x["amount"]), D(x["deducted"])) for x in rows]


async def _records(env) -> list[tuple]:
    rows = await _sql(env, "SELECT record_type, amount FROM hr_advances WHERE tenant_id = :t AND status <> 'cancelled' ORDER BY created_at", t=env["tenant_id"])
    return [(r.record_type, r.amount) for r in rows]


async def _row(env, month: str = BEFORE) -> dict:
    """The one salary of the month, as its table shows it: what it is made of comes to the net."""
    [row] = await call(env, "GET", "/hr/payroll", params={"month": month})
    row = {k: D(str(row[k] or 0)) for k in ("base_pay", "bonus", "lateness_deduction", "deductions", "advances", "advances_carried", "net_salary")}
    assert row["base_pay"] + row["bonus"] - row["lateness_deduction"] - row["deductions"] - (row["advances"] - row["advances_carried"]) == row["net_salary"]
    return row


async def _nothing(env, month: str = BEFORE) -> list[str]:
    return (await call(env, "GET", "/hr/payroll/period", params={"month": month}))["paid_nothing"]


async def _month_report(env, month: str = BEFORE) -> str:
    from tests.test_ready_finance import _client

    token = (await call(env, "POST", "/auth/print-token"))["token"]
    async with _client() as c:
        r = await c.get("/hr/payroll/report/monthly", params={"month": month, "token": token})
    assert r.status_code == 200, r.text
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", r.text.split("</head>")[-1]))


async def _slip(env, month: str = MONTH, lang: str = "ar") -> str:
    from tests.test_ready_finance import _client

    token = (await call(env, "POST", "/auth/print-token"))["token"]
    async with _client() as c:
        r = await c.get(f"/hr/payroll/report/employee/{env['employee']}", params={"month": month, "report_type": "ticket", "lang": lang, "token": token})
    assert r.status_code == 200, r.text
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", r.text.split("</head>")[-1]))


async def test_nothing_is_deducted_by_itself_and_what_is_decided_is():
    env = await _employed()
    big, small = await _shut(env, 120), await _shut(env, 50, hour=15)
    await _shut(env, -30, hour=20)  # over: his pay never hears of it
    await _shut(env, 40, hour=22, counted=False)  # nobody counted it
    assert _said(await lines(env)) == [("undecided", 120, 0), ("undecided", 50, 0)]
    assert await net(env) == 3000 and await _records(env) == []

    await decide(env, big, 70, 120)
    await decide(env, small, 0, 50)
    now = await lines(env)
    assert _said(now) == [("deducted", 120, 70), ("kept", 50, 0)] and await net(env) == 2930
    assert {x["decided_by"] for x in now} == {"accountant"} and {x["name"] for x in now} == {"رانيا سمير"}
    slip = await _slip(env)
    assert "عجز وردية" in slip and "جزء من 120.00" in slip and "70.00" in slip and "50.00" not in slip

    # Another answer before the approval: one record, of what was said last.
    for amount, pay in ((120, 2880), (0, 3000), (30, 2970)):
        await decide(env, big, amount, 120)
        assert await net(env) == pay
    assert await _records(env) == [("خصم", 30)]
    [row] = [r for r in (await call(env, "GET", "/hr/advances", params={"employee_id": env["employee"]}))["items"] if r["status"] != "cancelled"]
    assert row["note"].startswith("عجز وردية ") and row["shift_on"] == row["date"] and row["note"].endswith(f"، {row['shift_branch']}") and row["due_month"] == MONTH
    refused = await call(env, "POST", f"/hr/advances/{row['id']}/cancel", status=409, json={"reason": "غلطة"})
    assert "المرتبات" in refused["detail"]
    await approved(env)
    assert (await call(env, "GET", "/hr/payroll/period", params={"month": MONTH}))["shortages"] == []
    await decide(env, big, 0, 120, status=409)


async def test_what_nobody_decided_waits_for_the_next_month():
    env = await _employed()
    waits, said = await _shut(env, 35, LAST), await _shut(env, 20, LAST, hour=15)
    assert len(await lines(env, BEFORE)) == 2
    await decide(env, said, 0, 20, month=BEFORE)
    await approved(env, BEFORE)
    assert await net(env, BEFORE) == 3000
    [line] = await lines(env)
    assert (line["shift_id"], line["state"], line["on"]) == (str(waits), "undecided", LAST.isoformat())
    await decide(env, waits, 35, 35)
    assert await net(env) == 2965, "of a shift of last month, off this one"


async def test_more_of_it_after_the_decision_asks_again():
    env = await _employed()
    shift = await _shut(env, 20)
    await lines(env)
    await decide(env, shift, 20, 20)
    await _turns_out(env, shift, 50)
    assert await _records(env) == [], "taken off until someone decides"
    assert (await call(env, "GET", "/hr/payroll/period", params={"month": MONTH}))["changed"], "the month says to calculate again"
    [line] = await lines(env)
    assert (line["state"], D(line["amount"]), D(line["was"]["amount"]), D(line["was"]["deducted"]), line["added"]) == ("undecided", 50, 20, 20, False)
    await decide(env, shift, 20, 20, status=409)  # an old screen
    await decide(env, shift, 50, 50)
    assert await net(env) == 2950 and await _records(env) == [("خصم", 50)]

    # What wasn't deducted and got smaller needs no other answer; one that is gone has no line.
    await decide(env, shift, 0, 50)
    await _turns_out(env, shift, 10)
    assert _said(await lines(env)) == [("kept", 10, 0)]
    await _turns_out(env, shift, 0)
    assert await lines(env) == []


async def test_asked_again_and_not_answered_it_is_not_deducted():
    env = await _employed()
    shift = await _shut(env, 20, LAST)
    await lines(env, BEFORE)
    await decide(env, shift, 20, 20, month=BEFORE)
    await _turns_out(env, shift, 50)
    await lines(env, BEFORE)
    await approved(env, BEFORE)
    assert await net(env, BEFORE) == 3000
    assert _said(await lines(env)) == [("undecided", 50, 0)], "all of it, next month"


async def test_after_an_approved_month_only_what_changed_is_asked_or_given_back():
    env = await _employed()
    shift = await _shut(env, 120, LAST)
    await lines(env, BEFORE)
    await decide(env, shift, 70, 120, month=BEFORE)
    await approved(env, BEFORE)
    was = await _slip(env, BEFORE)
    assert "70.00" in was

    await _turns_out(env, shift, 70)
    assert await lines(env) == [] and await net(env) == 3000, "70 of the 120 were deducted, and 70 are short"
    await _turns_out(env, shift, 40)
    [back] = await lines(env)
    assert _said([back]) == [("back", 40, 70)] and (D(back["back"]), back["taken_in"]) == (30, BEFORE) and await net(env) == 3030
    assert "راجع من عجز وردية" in await _slip(env) and "Given back" in await _slip(env, lang="en")
    await decide(env, shift, 0, 30, status=409)  # it goes back by itself
    returning = lambda rows: [(r["due_month"] if "due_month" in r else None, r["collected_month"]) for r in rows["items"] if r["record_type"] == "مكافأة" and r["status"] == "active"]
    assert returning(await call(env, "GET", "/hr/advances")) == [(MONTH, None)]
    await _turns_out(env, shift, 65)
    assert _said(await lines(env)) == [("undecided", 25, 0), ("back", 40, 70)], "a late sale since: only what it added is asked about"
    await decide(env, shift, 25, 25)
    assert await net(env) == 3005
    assert await _slip(env, BEFORE) == was and await net(env, BEFORE) == 2930, "the approved month stays as it was"
    await approved(env)
    assert returning(await call(env, "GET", "/hr/advances")) == [(None, MONTH)]


async def _books(env) -> dict:
    return {k: v for k, v in (await _balances()).items() if v}


async def _moved(env, before: dict) -> dict:
    now = await _books(env)
    return {k: now.get(k, 0) - before.get(k, 0) for k in {*now, *before} if now.get(k, 0) != before.get(k, 0)}


async def _short_last_month(short: int) -> tuple[dict, uuid.UUID]:
    """A shift of last month, its closing posted, and last month's salaries calculated: (shop, shift)."""
    env = await _shop(True)
    env["employee"] = await hired(env)
    await _sql(env, "UPDATE hr_employees SET drawer_from = :d WHERE tenant_id = :t", d=LAST, t=env["tenant_id"])
    shift = await _shut(env, short, LAST)
    await _posted(env, shift)
    await lines(env, BEFORE)
    return env, shift


async def _typed(env, month: str = MONTH, status: int = 200, **changed) -> dict:
    """The month's one salary, changed by hand."""
    [e] = await _sql(env, """SELECT pe.id, pe.bonus, pe.deductions, pe.drawer_variance FROM hr_payroll_entries pe JOIN hr_payroll_periods p ON p.id = pe.period_id
                              WHERE pe.tenant_id = :t AND p.month = :m""", t=env["tenant_id"], m=month)
    return await call(env, "PUT", f"/hr/payroll/{e.id}", status=status, json={
        "bonus": str(e.bonus), "deductions": str(e.deductions), "drawer_variance": str(e.drawer_variance), "notes": "", **changed})


@pytest.mark.parametrize("deducted,loss,due", [(120, 0, 2880), (70, 50, 2930), (0, 120, 3000)])
async def test_what_is_deducted_is_that_much_less_of_a_loss(deducted, loss, due):
    """The closing posted the whole shortage as a loss. The deduction used to be posted as other income, beside it."""
    env = await _shop(True)
    env["employee"] = await hired(env)
    shift = await _shut(env, 120)
    await _posted(env, shift)
    before = await _books(env)
    await lines(env)
    await decide(env, shift, deducted, 120)
    await approved(env)
    now = await _books(env)
    assert {k: now.get(k, 0) - before.get(k, 0) for k in {*now, *before} if now.get(k, 0) != before.get(k, 0)} == {
        "salaries_expense": 3000, "salaries_payable": -due, **({"cash_shortage": -deducted} if deducted else {})}
    assert now.get("cash_shortage", 0) == loss
    [branch] = {r.warehouse_id for r in await _sql(env, """SELECT l.warehouse_id FROM acc_lines l JOIN acc_accounts a ON a.id = l.account_id
                                                            WHERE l.tenant_id = :t AND a.role = 'cash_shortage'""", t=env["tenant_id"])}
    assert branch == env["warehouse_id"]


async def test_what_goes_back_to_him_is_a_loss_again_and_not_a_salary():
    env = await _shop(True)
    env["employee"] = await hired(env)
    await _sql(env, "UPDATE hr_employees SET drawer_from = :d WHERE tenant_id = :t", d=LAST, t=env["tenant_id"])
    shift = await _shut(env, 120, LAST)
    await lines(env, BEFORE)
    await decide(env, shift, 70, 120, month=BEFORE)
    await approved(env, BEFORE)
    before = await _books(env)
    await _turns_out(env, shift, 40)
    await lines(env)
    await approved(env)
    now = await _books(env)
    assert await net(env) == 3030
    assert {k: now.get(k, 0) - before.get(k, 0) for k in now if now.get(k, 0) != before.get(k, 0)} == {
        "salaries_expense": 3000, "salaries_payable": -3030, "cash_shortage": 30}


async def test_no_more_goes_back_than_the_salary_had():
    """3,500 to deduct of a salary of 3,000: 3,000 was taken. When the shortage turned out to be nothing the next salary used to
    be 6,500, the 500 nobody had paid with it."""
    env, shift = await _short_last_month(3500)
    await decide(env, shift, 3500, 3500, month=BEFORE)
    [line] = (await call(env, "GET", "/hr/payroll/period", "accountant", params={"month": BEFORE}))["shortages"]
    assert (line["state"], D(line["deducted"]), D(line["uncovered"]), D(line["others"]), D(line["carried"])) == ("deducted", 3500, 500, 0, 0)
    # Before the approval too, the table, the slip and the report have the 3,000 it really takes.
    row, unapproved = await _row(env), await _slip(env, BEFORE)
    assert (row["deductions"], row["net_salary"]) == (3000, 0) and await _nothing(env) == ["رانيا سمير"]
    assert "جزء من 3,500.00" in unapproved and "500.00" not in unapproved.replace("3,500.00", "")
    assert "3,000.00" in await _month_report(env) and "3,500.00" not in await _month_report(env)
    before = await _books(env)
    await approved(env, BEFORE)
    assert await _row(env) == row and await _nothing(env) == []
    assert await _moved(env, before) == {"salaries_expense": 3000, "cash_shortage": -3000}
    assert await _records(env) == [("خصم", 3000)]
    slip = await _slip(env, BEFORE)
    assert "3,000.00" in slip and "جزء من 3,500.00" in slip

    await _turns_out(env, shift, 0)
    [back] = await lines(env)
    assert (back["state"], D(back["back"]), await net(env)) == ("back", 3000, 6000)
    before = await _books(env)
    await approved(env)
    assert await _moved(env, before) == {"salaries_expense": 3000, "cash_shortage": 3000, "salaries_payable": -6000}


async def test_what_the_salary_goes_to_first_when_it_covers_not_all():
    """Another deduction, then the shift's shortage, then the advance: the line, the row and the slip say the same."""
    env, shift = await _short_last_month(3500)
    await _sql(env, """INSERT INTO hr_advances (id, tenant_id, employee_id, amount, note, record_type, date)
                       VALUES (gen_random_uuid(), :t, :e, 150, 'كسر شاشة', 'خصم', :d), (gen_random_uuid(), :t, :e, 500, '', 'سلفة', :d)""",
               t=env["tenant_id"], e=env["employee"], d=LAST)
    await lines(env, BEFORE)
    assert await _nothing(env) == [] and await net(env, BEFORE) == 2350
    await decide(env, shift, 3500, 3500, month=BEFORE)
    [line] = (await call(env, "GET", "/hr/payroll/period", "accountant", params={"month": BEFORE}))["shortages"]
    assert [D(line[k]) for k in ("deducted", "uncovered", "others", "carried")] == [3500, 650, 150, 500]
    row = await _row(env)
    assert [row[k] for k in ("deductions", "advances", "advances_carried", "net_salary")] == [3000, 500, 500, 0] and await _nothing(env) == ["رانيا سمير"]
    slip = await _slip(env, BEFORE)
    assert slip.index("كسر شاشة") < slip.index("عجز وردية") < slip.index("سلفة") and "2,850.00" in slip and "جزء من 3,500.00" in slip

    # Another deduction by hand comes before it as well, and a bonus covers more of it.
    await _typed(env, BEFORE, deductions="3100")
    assert (await _row(env))["deductions"] == 3000
    [line] = await lines(env, BEFORE)
    assert (D(line["uncovered"]), D(line["others"])) == (750, 250), "calculated again, what was typed stays"
    await _typed(env, BEFORE, deductions="2900", bonus="100")
    [line] = await lines(env, BEFORE)
    assert (D(line["uncovered"]), D(line["others"]), (await _row(env))["deductions"]) == (550, 150, 3100)
    before = await _books(env)
    await approved(env, BEFORE)
    assert await _moved(env, before) == {"salaries_expense": 3100, "cash_shortage": -2950, "other_income": -150}
    [line] = await lines(env)
    assert (D(line["amount"]), line["left_of"]["month"], D(line["left_of"]["amount"])) == (550, BEFORE, 550) and await net(env) == 2500


async def test_nothing_to_be_paid_is_said_only_when_the_shifts_took_it():
    env, shift = await _short_last_month(100)
    await _sql(env, "INSERT INTO hr_advances (id, tenant_id, employee_id, amount, note, record_type, date) VALUES (gen_random_uuid(), :t, :e, 3000, '', 'سلفة', :d)",
               t=env["tenant_id"], e=env["employee"], d=LAST)
    await lines(env, BEFORE)
    await decide(env, shift, 100, 100, month=BEFORE)
    assert await net(env, BEFORE) == 0 and await _nothing(env) == [], "the advance alone is all of it"


async def test_a_shortage_bigger_than_the_salary_is_asked_about_again_for_the_rest():
    env, shift = await _short_last_month(3500)
    other = await _shut(env, 200, LAST, hour=15)
    await lines(env, BEFORE)
    await decide(env, shift, 3200, 3500, month=BEFORE)
    await decide(env, other, 200, 200, month=BEFORE)
    now = (await call(env, "GET", "/hr/payroll/period", "accountant", params={"month": BEFORE}))["shortages"]
    assert [(D(x["deducted"]), D(x["uncovered"])) for x in now] == [(3200, 200), (200, 200)], "the last decided is left first"
    await approved(env, BEFORE)
    assert await _records(env) == [("خصم", 3000)], "the second shift's isn't a record of nothing"
    asked = await lines(env)
    assert [(x["state"], D(x["amount"]), x["left_of"]["month"], D(x["left_of"]["amount"])) for x in asked] == [
        ("undecided", 200, BEFORE, 200), ("undecided", 200, BEFORE, 200)], "300 were never to be deducted"
    before = await _books(env)
    await decide(env, shift, 200, 200)
    await decide(env, other, 0, 200)
    assert await net(env) == 2800
    await approved(env)
    assert await _moved(env, before) == {"salaries_expense": 3000, "cash_shortage": -200, "salaries_payable": -2800}


@pytest.mark.parametrize("short, decided, due", [(120, 70, 2930), (3500, 3500, 0)])
async def test_a_month_opened_and_approved_twice_is_in_the_books_once(short, decided, due):
    env, shift = await _short_last_month(short)
    before = await _books(env)
    await decide(env, shift, decided, short, month=BEFORE)
    await approved(env, BEFORE)
    once, records, slip = await _moved(env, before), await _records(env), await _slip(env, BEFORE)
    assert once.get("cash_shortage") == -min(decided, 3000)
    for _ in range(2):
        await call(env, "POST", "/hr/payroll/period/reopen", params={"month": BEFORE})
        assert await _moved(env, before) == {}, "opened again, as if it was never approved"
        [line] = (await call(env, "GET", "/hr/payroll/period", "accountant", params={"month": BEFORE}))["shortages"]
        assert (line["state"], D(line["amount"]), D(line["deducted"])) == ("deducted", short, decided)
        await approved(env, BEFORE)
        assert (await _moved(env, before), await _records(env), await net(env, BEFORE)) == (once, records, due)
        assert await _slip(env, BEFORE) == slip


async def test_a_decision_changed_after_the_approval_leaves_nothing_of_the_first():
    env, shift = await _short_last_month(120)
    before = await _books(env)
    await decide(env, shift, 70, 120, month=BEFORE)
    await approved(env, BEFORE)
    await decide(env, shift, 0, 120, month=BEFORE, status=409)  # not while it is approved
    for amount, due in ((120, 2880), (0, 3000), (30, 2970)):
        await call(env, "POST", "/hr/payroll/period/reopen", params={"month": BEFORE})
        await decide(env, shift, amount, 120, month=BEFORE)
        await approved(env, BEFORE)
        assert await net(env, BEFORE) == due and await _records(env) == ([("خصم", amount)] if amount else [])
        assert await _moved(env, before) == {"salaries_expense": 3000, "salaries_payable": -due, **({"cash_shortage": -amount} if amount else {})}
    assert await lines(env) == [] and await net(env) == 3000, "the 90 that stay his employer's aren't asked about again"


async def test_the_rest_decided_next_month_goes_when_the_first_month_takes_it_all():
    env, shift = await _short_last_month(3500)
    await decide(env, shift, 3500, 3500, month=BEFORE)
    await approved(env, BEFORE)
    await lines(env)
    await decide(env, shift, 500, 500)
    await call(env, "POST", "/hr/payroll/period/reopen", params={"month": BEFORE})
    assert await _records(env) == [("خصم", 3500)] and await lines(env) == [] and await net(env) == 3000, "asked about once"
    await _typed(env, BEFORE, bonus="600")
    await approved(env, BEFORE)
    assert await net(env, BEFORE) == 100 and await _records(env) == [("خصم", 3500)] and await lines(env) == []

    # Once the next month took the rest, the first one opened again keeps what it took.
    env, shift = await _short_last_month(3500)
    await decide(env, shift, 3500, 3500, month=BEFORE)
    await approved(env, BEFORE)
    await lines(env)
    await decide(env, shift, 500, 500)
    await approved(env)
    await call(env, "POST", "/hr/payroll/period/reopen", params={"month": BEFORE})
    assert await _records(env) == [("خصم", 3000), ("خصم", 500)]


async def test_typed_by_hand_a_salary_keeps_what_is_about_its_shifts():
    env, shift = await _short_last_month(120)
    await decide(env, shift, 70, 120, month=BEFORE)
    said = await _typed(env, BEFORE, status=422, deductions="69.99")
    assert "70.00" in said["detail"] and "«عجز الورديات»" in said["detail"] and "“Shift shortages”" in said["detail_en"]
    await _typed(env, BEFORE, deductions="90")
    assert await net(env, BEFORE) == 2910
    await _typed(env, BEFORE, deductions="70")
    before = await _books(env)
    await approved(env, BEFORE)
    assert await _moved(env, before) == {"salaries_expense": 3000, "salaries_payable": -2930, "cash_shortage": -70}

    await _turns_out(env, shift, 40)
    await lines(env)
    said = await _typed(env, status=422, bonus="0")
    assert "30.00" in said["detail"] and "30.00" in said["detail_en"] and await net(env) == 3030


async def test_the_books_count_no_more_than_the_salary_itself_does():
    """Whatever a salary's row says by now, its entry follows the row: what isn't in its deductions wasn't deducted for a shift."""
    env, shift = await _short_last_month(120)
    await decide(env, shift, 70, 120, month=BEFORE)
    await _sql(env, "UPDATE hr_payroll_entries SET deductions = 0, drawer_variance = -100, net_salary = 2900 WHERE tenant_id = :t", t=env["tenant_id"])
    before = await _books(env)
    await approved(env, BEFORE)
    assert await _moved(env, before) == {"salaries_expense": 3000, "salaries_payable": -2900, "other_income": -100}

    env, shift = await _short_last_month(120)
    await decide(env, shift, 70, 120, month=BEFORE)
    await approved(env, BEFORE)
    await _turns_out(env, shift, 40)
    await lines(env)
    await _sql(env, """UPDATE hr_payroll_entries SET bonus = 0, net_salary = 3000 WHERE tenant_id = :t
                          AND period_id = (SELECT id FROM hr_payroll_periods WHERE tenant_id = :t AND month = :m)""", t=env["tenant_id"], m=MONTH)
    before = await _books(env)
    await approved(env)
    assert await _moved(env, before) == {"salaries_expense": 3000, "salaries_payable": -3000}


async def test_a_bonus_that_names_a_shift_is_a_salary():
    """What an older version put on the pay for a drawer that was over: nobody decided about it, and it is no shortage."""
    env, _ = await _short_last_month(120)
    over = await _shut(env, -50)
    await _sql(env, """INSERT INTO hr_advances (id, tenant_id, employee_id, amount, note, record_type, date, shift_id)
                       VALUES (gen_random_uuid(), :t, :e, 50, 'فرق عجز/زيادة الدرج', 'مكافأة', :d, :s)""", t=env["tenant_id"], e=env["employee"], d=FIRST, s=over)
    await lines(env)
    before = await _books(env)
    await approved(env)
    assert await _moved(env, before) == {"salaries_expense": 3050, "salaries_payable": -3050}


def test_a_new_installation_fills_what_a_decision_leaves_out():
    """Its tables are made from the models, not from the migration, and every decision was refused there: it had no id."""
    from app.activities.general.modules.hr.models.shift_shortage import ShiftShortage

    written = {"tenant_id", "shift_id", "employee_id", "shortage", "deducted", "shift_on"}
    assert [c.name for c in ShiftShortage.__table__.c if not c.nullable and c.server_default is None and c.name not in written] == []


async def test_a_month_opened_again_asks_about_what_changed_since():
    env = await _employed()
    shift = await _shut(env, 100, LAST)
    await lines(env, BEFORE)
    await decide(env, shift, 100, 100, month=BEFORE)
    await approved(env, BEFORE)
    await _turns_out(env, shift, 40)
    assert await _records(env) == [("خصم", 100), ("مكافأة", 60)]
    await call(env, "POST", "/hr/payroll/period/reopen", params={"month": BEFORE})
    assert await _records(env) == [], "nothing goes back twice"
    [line] = await lines(env, BEFORE)
    assert (line["state"], D(line["amount"]), D(line["was"]["amount"])) == ("undecided", 40, 100)
    assert await lines(env) == [], "one month at a time asks about it"
    await decide(env, shift, 40, 40, month=BEFORE)
    await approved(env, BEFORE)
    assert await net(env, BEFORE) == 2960 and await lines(env) == [] and await net(env) == 3000


async def test_who_decides_and_how_much():
    env = await _employed()
    shift = await _shut(env, 50)
    assert [x["own"] for x in await lines(env, who="admin")] == [True] and [x["own"] for x in await lines(env)] == [False]
    said = await decide(env, shift, 0, 50, who="admin", status=403)
    assert "ورديتك" in said["detail"] and "your own" in said["detail_en"]
    await decide(env, shift, 10, 50, who="cashier", status=403)
    assert "العجز" in (await decide(env, shift, 51, 50, status=422))["detail"]
    await decide(env, shift, -1, 50, status=422)
    await decide(env, uuid.uuid4(), 10, 50, status=409)
    await decide(env, shift, 10, 50, month=BEFORE, status=409)
    other = await _shop(False)
    await decide(other, shift, 10, 50, status=409)
    assert await _records(env) == []

    owner = uuid.uuid4()
    await _sql(env, "INSERT INTO owner_accounts (id, login, full_name, password_hash) VALUES (:o, :e, 'صاحب المحل', 'x')", o=owner, e=f"{owner}@example.com")
    await _sql(env, "UPDATE users SET owner_account_id = :o WHERE id = :u", o=owner, u=env["users"]["admin"])
    await decide(env, shift, 50, 50, who="admin")
    assert await _records(env) == [("خصم", 50)]


async def test_two_presses_at_once_deduct_it_once():
    env = await _employed()
    shift = await _shut(env, 50)
    await lines(env)
    await asyncio.gather(*(decide(env, shift, amount, 50) for amount in (50, 50, 30, 50)))
    [(_, amount)] = await _records(env)
    assert await net(env) == 3000 - amount


async def test_from_when_an_account_counts():
    env = await _shop(False)
    old, last, this = await _shut(env, 10, LAST - timedelta(days=1)), await _shut(env, 20, LAST), await _shut(env, 30)
    accounts = await call(env, "GET", "/hr/employees/accounts")
    assert accounts["counts_from"] == LAST.isoformat() and all(a["employee_id"] is None for a in accounts["items"])
    env["employee"] = await hired(env)
    assert [x["shift_id"] for x in await lines(env)] == [str(last), str(this)] and old
    await decide(env, last, 20, 20)

    # Taken off the account and linked again: what was decided stays, and nothing comes twice.
    path, admin = f"/hr/employees/{env['employee']}", str(env["users"]["admin"])
    await call(env, "PUT", path, json={"user_id": None})
    assert _said(await lines(env)) == [("deducted", 20, 20)] and await net(env) == 2980
    await call(env, "PUT", path, json={"user_id": admin})
    assert _said(await lines(env)) == [("deducted", 20, 20), ("undecided", 30, 0)] and await net(env) == 2980

    # Linked once last month's salaries are approved, only this month's count.
    await _sql(env, "INSERT INTO hr_payroll_periods (month, status) VALUES (:m, 'approved')", m=BEFORE)
    assert (await call(env, "GET", "/hr/employees/accounts"))["counts_from"] == FIRST.isoformat()


async def test_an_account_is_of_one_employee():
    env = await _employed()
    taken = await call(env, "POST", "/hr/employees", status=409, json={"name": "كريم", "user_id": str(env["users"]["admin"])})
    assert "رانيا سمير" in taken["detail"] and "رانيا سمير" in taken["detail_en"]
    await call(env, "POST", "/hr/employees", status=404, json={"name": "كريم", "user_id": str((await _shop(False))["users"]["admin"])})
    [mine] = [a for a in (await call(env, "GET", "/hr/employees/accounts"))["items"] if a["employee_id"]]
    assert (mine["id"], mine["employee_id"]) == (str(env["users"]["admin"]), env["employee"])

    # The account goes to someone else: what the first one was asked about stays theirs.
    shift = await _shut(env, 50)
    await lines(env)
    await decide(env, shift, 20, 50)
    await call(env, "PUT", f"/hr/employees/{env['employee']}", json={"user_id": None})
    await call(env, "POST", "/hr/employees", json={"name": "كريم", "monthly_salary": "1000", "user_id": str(env["users"]["admin"])})
    [line] = await lines(env)
    assert (line["name"], line["state"]) == ("رانيا سمير", "deducted")


async def test_an_account_is_free_once_its_employee_stops():
    env = await _employed()
    path, account = f"/hr/employees/{env['employee']}", str(env["users"]["admin"])
    await call(env, "DELETE", path, status=204)
    await call(env, "POST", "/hr/employees", json={"name": "كريم", "user_id": account})
    back = await call(env, "PUT", path, status=409, json={"is_active": True})
    assert "كريم" in back["detail"]


async def test_the_staff_page_says_whose_file_it_is():
    env = await _shop(False)
    path = f"/users/{env['users']['cashier']}/work"
    first = await call(env, "GET", path)
    assert (first["file"]["name"], first["file"]["action"], first["file"]["to"]) == (None, "اربطه", "/hr?tab=employees")
    [same] = [await call(env, "POST", "/hr/employees", json={"name": "cashier ", "position": "كاشير"})]
    alike = (await call(env, "GET", path))["file"]
    assert alike["name"] is None and str(same["id"]) in alike["to"] and "at=account" in alike["to"], "of the same name: to be linked there"
    await call(env, "PUT", f"/hr/employees/{same['id']}", json={"user_id": str(env["users"]["cashier"])})
    linked = (await call(env, "GET", path))["file"]
    assert (linked["name"], linked["about"], linked["action_en"], linked["permission"]) == ("cashier ", "كاشير", "Open it", "payroll")
    await _sql(env, "UPDATE tenants SET active_modules = active_modules - 'hr' WHERE id = :t", t=env["tenant_id"])
    assert (await call(env, "GET", path))["file"] is None


async def test_the_branch_and_the_time_are_said_where_there_is_more_than_one():
    env = await _employed()
    # His own open shift is of today: on the 1st of a month it would be that day's second.
    await _sql(env, "UPDATE shifts SET started_at = :at WHERE tenant_id = :t AND status::text = 'open'", at=clock.day_start(FIRST) - timedelta(days=1), t=env["tenant_id"])
    await _sql(env, "UPDATE warehouses SET is_active = false WHERE id = :w", w=env["warehouse2_id"])
    await _shut(env, 10)
    [line] = await lines(env)
    assert (line["branch"], line["at"], line["on"]) == (None, None, FIRST.isoformat())
    await _sql(env, "UPDATE warehouses SET is_active = true WHERE id = :w", w=env["warehouse2_id"])
    second = await _shut(env, 20, hour=16, branch="warehouse2_id")
    one, two = await lines(env)
    assert (one["at"], two["at"], two["branch"]) == ("10:00", "16:00", "فرع ٢") and one["branch"]
    await decide(env, second, 20, 20)
    assert "4:00 م، فرع ٢" in await _slip(env)


async def test_hr_off_what_it_recorded_is_corrected_all_the_same():
    env = await _employed()
    shift = await _shut(env, 50)
    await lines(env)
    await decide(env, shift, 50, 50)
    await _sql(env, "UPDATE tenants SET active_modules = active_modules - 'hr' WHERE id = :t", t=env["tenant_id"])
    await _turns_out(env, shift, 20)
    assert await _records(env) == []


@pytest.mark.parametrize("lang, said", [("ar", "عجز وردية السبت 7 نوفمبر، 4:00 م، فرع المعادي"), ("en", "Shortage, shift of Sat 7 Nov, 4:00 PM, فرع المعادي")])
async def test_the_slip_says_which_shift(lang, said):
    from app.activities.general.modules.hr.services.slip import _record

    of = {"on": "2026-11-07", "at": "16:00", "branch": "فرع المعادي", "of": "120.00"}
    item = _record({"kind": "deduction", "amount": D(70), "date": date(2026, 11, 7), "note": "عجز وردية", "shift": of}, lang)
    assert item.name == said and "120.00" in str(item.why)
