"""The profit report counts all that was earned, with a ledger and without: what was taken off it for an advance was a cost all
along, what was taken off for a shift is less of that shift's shortage, and any other deduction is other income. A day nobody
worked, and lateness, were earned by nobody: neither a salary nor income."""
from datetime import timedelta
from decimal import Decimal as D

import pytest

from app.activities.general.modules.accounting.posting.payroll import whole_salaries
from app.db.base import AsyncSessionLocal
from app.platform.tenancy import clock
from app.platform.tenancy.context import bind_tenant
from tests.shortage_steps import approved, call, decide, hired, lines, net
from tests.test_accounting_ledger import _balances
from tests.test_profit_shift_shortages import _behind, _on, _profit, _short
from tests.test_ready_finance import _sql, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_returns_in_a_closed_month import _shop
from tests.test_shift_shortage import _hr_on, _posted, _shut

FIRST = clock.today().replace(day=1)
END = FIRST - timedelta(days=1)
LAST = END.replace(day=1)
MONTH, BEFORE = f"{FIRST:%Y-%m}", f"{LAST:%Y-%m}"
BOTH = pytest.mark.parametrize("books", [True, False], ids=["ledger", "documents"])


def _noon(day):
    return _on(clock.day_start(day) + timedelta(hours=12))


async def _staffed(books: bool) -> dict:
    """A shop with one employee, paid 3,000 a month, and nothing sold; its books, where it has them, begin last month."""
    env = await _shop(books)
    env["books"] = books
    if books:
        await call(env, "POST", "/accounting/opening", "accountant", 201, json={"date": str(LAST)})
    else:
        await _hr_on(env)
    env["employee"] = await hired(env)
    return env


async def _record(env, kind: str, amount: int, on=FIRST) -> None:
    await _sql(env, "INSERT INTO hr_advances (id, tenant_id, employee_id, amount, note, record_type, date) VALUES (gen_random_uuid(), :t, :e, :a, '', :k, :d)",
               t=env["tenant_id"], e=env["employee"], a=amount, k=kind, d=on)


async def _short_by(env, short: int, on=FIRST, branch: str = "warehouse_id"):
    shift = await _shut(env, short, on, branch=branch)
    if env["books"]:
        with _noon(on):
            await _posted(env, shift)
    return shift


async def _figures(env, day_from=FIRST, day_to=None, **more) -> dict:
    p = await _profit(env, day_from, day_to or clock.today(), **more)
    short = _short(p) or D(0)
    return {"salaries": D(p["total_expenses"]) - short, "short": short, "income": D(p["other_income"]), "net": D(p["net_profit"])}


@BOTH
async def test_an_advance_a_shortage_and_another_deduction_are_each_what_they_are(books):
    env = await _staffed(books)
    here, there = str(env["warehouse_id"]), str(env["warehouse2_id"])
    await call(env, "POST", "/hr/advances", json={"employee_id": env["employee"], "amount": "500", "safe_id": str(env["safe_id"])})
    await _record(env, "خصم", 150)
    shifts = [await _short_by(env, 120), await _short_by(env, 40, branch="warehouse2_id")]
    assert (await _figures(env))["net"] == -160, "an advance is no cost the day it is given"
    await lines(env)
    await decide(env, shifts[0], 70, 120)
    await decide(env, shifts[1], 10, 40)
    await approved(env)
    assert await net(env) == 2270

    assert await _figures(env) == {"salaries": 3000, "short": 80, "income": 150, "net": -2930}
    assert await _figures(env, warehouse_id=here) == {"salaries": 0, "short": 50, "income": 0, "net": -50}
    assert await _figures(env, warehouse_id=there) == {"salaries": 0, "short": 30, "income": 0, "net": -30}

    # What is behind the line adds up to it, and names nobody's pay: the branch's part of the month's salaries.
    for branch, was, off in ((here, "120.00", "-70.00"), (there, "40.00", "-10.00")):
        behind = await _behind(env, FIRST, clock.today(), warehouse_id=branch)
        assert {(x["kind"], x["value"], x["ref"], x["cashier"] is None, bool(x["branch"])) for x in behind["items"]} == {
            ("closed", was, None, False, True), ("salary", off, MONTH, True, True)}
        assert D(behind["total_value"]) == D(was) + D(off)
    assert (await _behind(env, FIRST, clock.today()))["total_value"] == "80.00"


@BOTH
async def test_an_advance_bigger_than_the_salary_is_no_cost_beside_it_in_either_month(books):
    env = await _staffed(books)
    await _record(env, "سلفة", 3500, LAST)
    await lines(env, BEFORE)
    with _noon(END):
        await approved(env, BEFORE)
    await lines(env)
    await approved(env)
    assert (await net(env, BEFORE), await net(env)) == (0, 2500)
    for month in ((LAST, END), (FIRST, None)):
        assert await _figures(env, *month) == {"salaries": 3000, "short": 0, "income": 0, "net": -3000}


@BOTH
async def test_an_advance_no_salary_paid_back_is_not_in_the_profit(books):
    env = await _staffed(books)
    given = {"employee_id": env["employee"], "amount": "300", "safe_id": str(env["safe_id"])}
    await call(env, "POST", "/hr/advances", json=given)
    [advance] = (await call(env, "GET", "/hr/advances"))["items"]
    await call(env, "POST", f"/hr/advances/{advance['id']}/cancel", json={"reason": "رجّعها"})
    await call(env, "POST", "/hr/advances", json=given)
    await _sql(env, "UPDATE hr_employees SET is_active = false WHERE tenant_id = :t", t=env["tenant_id"])
    assert await _figures(env) == {"salaries": 0, "short": 0, "income": 0, "net": 0}


@BOTH
async def test_a_month_opened_again_is_counted_once_it_is_approved_and_once(books):
    env = await _staffed(books)
    await _record(env, "سلفة", 500)
    shift = await _short_by(env, 120)
    await lines(env)
    await decide(env, shift, 70, 120)
    await approved(env)
    await call(env, "POST", "/hr/payroll/period/reopen", params={"month": MONTH})
    assert await _figures(env) == {"salaries": 0, "short": 120, "income": 0, "net": -120}
    assert [x["kind"] for x in (await _behind(env, FIRST, clock.today()))["items"]] == ["closed"]
    await lines(env)
    await decide(env, shift, 120, 120)
    await approved(env)
    assert await _figures(env) == {"salaries": 3000, "short": 0, "income": 0, "net": -3000}


async def test_books_opened_between_an_advance_and_its_salary_have_the_same_cost():
    env = await _staffed(False)
    await call(env, "POST", "/hr/advances", json={"employee_id": env["employee"], "amount": "500", "safe_id": str(env["safe_id"])})
    await _sql(env, "UPDATE tenants SET active_modules = active_modules || CAST('[\"accounting\"]' AS jsonb) WHERE id = :t", t=env["tenant_id"])
    await call(env, "POST", "/accounting/opening", "accountant", 201, json={"date": str(clock.today())})
    await lines(env)
    await approved(env)
    same = {"salaries": 3000, "short": 0, "income": 0, "net": -3000}
    assert await _figures(env, LAST) == same == await _figures({**env, "books": True}, clock.today())
    assert not (await _balances()).get("employee_advances"), "the advance came in with the opening entry, and the salary took it back"


async def test_a_month_approved_before_it_kept_its_expense_is_known_by_its_name():
    env = await _staffed(False)
    await _record(env, "سلفة", 500)
    await lines(env)
    await approved(env)
    await _sql(env, "UPDATE hr_payroll_periods SET expense_id = NULL WHERE tenant_id = :t", t=env["tenant_id"])
    assert (await _figures(env))["salaries"] == 3000
    await _sql(env, "UPDATE expenses SET notes = 'HR payroll month 2019-01' WHERE tenant_id = :t", t=env["tenant_id"])
    assert (await _figures(env))["salaries"] == 2500, "salaries whose month isn't kept are what was paid"


async def _month(env, rows: list[dict]) -> None:
    """These salaries as the payroll stores them, one employee each, approved. The shop's own employee isn't in it: they had left."""
    await _sql(env, "UPDATE hr_employees SET is_active = false, left_on = :d WHERE tenant_id = :t", t=env["tenant_id"], d=END)
    await _sql(env, "INSERT INTO hr_payroll_periods (id, tenant_id, month, status) VALUES (gen_random_uuid(), :t, :m, 'review')", t=env["tenant_id"], m=MONTH)
    for i, row in enumerate(rows):
        row = {"base_salary": 0, "base_pay": 0, "overtime_pay": 0, "bonus_payment": 0, "bonus": 0, "lateness_deduction": 0, "deductions": 0,
               "advances": 0, "advances_carried": 0, "drawer_variance": 0, "net_salary": 0, **row}
        await _sql(env, "INSERT INTO hr_employees (id, tenant_id, name, monthly_salary) VALUES (gen_random_uuid(), :t, :n, :s)",
                   t=env["tenant_id"], n=f"{MONTH} {i}", s=row["base_salary"])
        await _sql(env, f"""INSERT INTO hr_payroll_entries (id, tenant_id, period_id, employee_id, status, {', '.join(row)})
                            SELECT gen_random_uuid(), :t, p.id, e.id, 'review', {', '.join(f':{k}' for k in row)} FROM hr_payroll_periods p, hr_employees e
                             WHERE p.tenant_id = :t AND p.month = :m AND e.tenant_id = :t AND e.name = :n""", t=env["tenant_id"], m=MONTH, n=f"{MONTH} {i}", **row)
        if row["advances"]:  # the approval compares it with the advances given
            await _sql(env, "INSERT INTO hr_advances (id, tenant_id, employee_id, amount, note, record_type, date) "
                            "SELECT gen_random_uuid(), :t, id, :a, '', 'سلفة', :d FROM hr_employees WHERE tenant_id = :t AND name = :n",
                       t=env["tenant_id"], a=row["advances"], d=FIRST, n=f"{MONTH} {i}")
    await call(env, "POST", "/hr/payroll/period/approve", params={"month": MONTH})


FULL = {"base_salary": 3000, "base_pay": 3000}
# (what is on the salary, its expense, what is other income)
KINDS = [
    ({**FULL, "net_salary": 3000}, 3000, 0),
    ({**FULL, "base_pay": 0}, 0, 0),  # worked no day
    ({**FULL, "base_pay": 1200, "net_salary": 1200}, 1200, 0),  # absent, on unpaid leave, joined late or left early in the month
    ({**FULL, "lateness_deduction": 200, "net_salary": 2800}, 2800, 0),
    ({**FULL, "base_pay": 100, "lateness_deduction": 250}, 0, 0),  # late by more than was worked
    ({**FULL, "base_pay": 100, "lateness_deduction": 250, "bonus": 400, "net_salary": 250}, 250, 0),
    ({**FULL, "deductions": 150, "net_salary": 2850}, 3000, 150),
    ({**FULL, "base_pay": 500, "deductions": 800}, 500, 500),  # no more is taken than there is
    ({**FULL, "advances": 500, "net_salary": 2500}, 3000, 0),
    ({**FULL, "advances": 3500, "advances_carried": 500}, 3000, 0),
    ({**FULL, "overtime_pay": 90, "bonus_payment": 100, "bonus": 250, "net_salary": 3440}, 3440, 0),
    ({**FULL, "drawer_variance": 40, "net_salary": 3040}, 3040, 0),
    ({**FULL, "drawer_variance": -40, "net_salary": 2960}, 3000, 40),
    ({**FULL, "base_pay": 2000, "lateness_deduction": 100, "overtime_pay": 50, "bonus": 60, "deductions": 110, "advances": 400, "net_salary": 1500}, 2010, 110),
    # From before what the days worked came to was kept: which part is absence isn't known, so all of it stays as it was.
    ({**FULL, "base_pay": None, "lateness_deduction": 100, "deductions": 50, "net_salary": 1700}, 3000, 1300),
]


@BOTH
async def test_whatever_is_on_a_salary_the_profit_is_less_by_what_was_paid_and_what_paid_an_advance_back(books):
    env = await _staffed(books)
    await _month(env, [row for row, *_ in KINDS])
    cost = [row.get("net_salary", 0) + row.get("advances", 0) - row.get("advances_carried", 0) for row, *_ in KINDS]
    [period] = await _sql(env, "SELECT id FROM hr_payroll_periods WHERE tenant_id = :t", t=env["tenant_id"])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        split = {x.employee_id: x for x in await whole_salaries(s, [period.id])}
    names = await _sql(env, "SELECT id, name FROM hr_employees WHERE tenant_id = :t AND name LIKE :m", t=env["tenant_id"], m=f"{MONTH} %")
    assert len(split) == len(names) == len(KINDS)
    for employee, name in names:
        i = int(name.split()[-1])
        row, expense, other = KINDS[i]
        assert (split[employee].expense, split[employee].other, expense - other) == (expense, other, cost[i]), row
    assert await _figures(env) == {"salaries": sum(e for _, e, _ in KINDS), "short": 0, "income": sum(o for *_, o in KINDS), "net": -sum(cost)}


@BOTH
async def test_two_who_worked_no_day_are_no_salary_and_no_income(books):
    """One of three was paid. The full salaries of the other two were called other income."""
    env = await _staffed(books)
    nobody = {"base_salary": 6000, "base_pay": 0, "working_days": 0}
    await _month(env, [nobody, {"base_salary": 6000, "base_pay": 5900, "working_days": 26, "overtime_pay": 50,
                                "lateness_deduction": 120, "net_salary": 5830}, nobody])
    assert await _figures(env) == {"salaries": 5830, "short": 0, "income": 0, "net": -5830}


@BOTH
async def test_a_month_nobody_worked_and_nobody_was_paid_shows_nothing(books):
    env = await _staffed(books)
    await _month(env, [{"base_salary": 6000, "base_pay": 0, "working_days": 0}] * 2)
    [[kept]] = await _sql(env, "SELECT count(*) FROM expenses WHERE tenant_id = :t", t=env["tenant_id"])
    assert kept == 0, "nor an expense of 0.00 in the list of expenses"
    await call(env, "POST", "/hr/payroll/period/pay", params={"month": MONTH})
    p = await _profit(env, FIRST, clock.today())
    assert (p["expenses_detail"], p["total_expenses"], p["other_income"], p["net_profit"]) == ([], "0.00", "0.00", "0.00")
