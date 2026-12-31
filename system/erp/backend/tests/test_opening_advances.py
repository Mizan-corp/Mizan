"""The opening entry carries what staff still owe of their advances, and what the shop still owes them of approved salaries: the
salary that takes an advance back and the payment of a month each close an account that the books must have opened."""
from decimal import Decimal as D

import pytest

from app.platform.tenancy import clock
from tests.shortage_steps import approved, call, decide, hired, lines
from tests.test_accounting_ledger import _balances
from tests.test_profit_whole_salaries import BEFORE, END, FIRST, LAST, MONTH, _figures, _noon, _record, _staffed
from tests.test_ready_finance import _sql, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_shift_shortage import _shut


async def _books_on(env) -> None:
    await _sql(env, "UPDATE tenants SET active_modules = active_modules || CAST('[\"accounting\"]' AS jsonb) WHERE id = :t", t=env["tenant_id"])


async def _opened(env, on=None) -> dict:
    return await call(env, "POST", "/accounting/opening", "accountant", 201, json={"date": str(on or clock.today())})


def _carried(opening: dict, section: str = "employees") -> dict:
    """employee → what the opening entry says they owe, or with `salaries` what they are owed."""
    sign = 1 if section == "employees" else -1
    return {x["party_id"]: sign * (D(str(x["debit"])) - D(str(x["credit"]))) for x in opening["lines"] if x["section"] == section}


async def _owing(env, role: str = "employee_advances") -> dict:
    """employee → what the books say they owe, or on `salaries_payable` what they are owed."""
    sign = 1 if role == "employee_advances" else -1
    return {str(r.id): sign * r.owed for r in await _sql(env, """
        SELECT l.party_id AS id, SUM(l.debit - l.credit) AS owed FROM acc_lines l JOIN acc_accounts a ON a.id = l.account_id
         WHERE l.tenant_id = :t AND a.role = :r GROUP BY l.party_id HAVING SUM(l.debit - l.credit) <> 0""", t=env["tenant_id"], r=role)}


async def _month(env, step: str, month: str = BEFORE, **kw) -> None:
    await call(env, "POST", f"/hr/payroll/period/{step}", params={"month": month}, **kw)


async def _pay(env, month: str = BEFORE) -> None:
    await _month(env, "pay", month, json={"safe_id": str(env["safe_id"])})


async def _rich(env) -> None:
    await _sql(env, "UPDATE safes SET balance = 20000 WHERE id = :s", s=env["safe_id"])


async def _last_month_approved(env) -> str:
    """Two salaries of last month, approved and not paid: the first one's 3,000 less a 500 advance and a 40 penalty, and
    another's of 1,000, all of it taken by an advance of 1,200. The first has taken 200 more since."""
    await _rich(env)
    await _record(env, "سلفة", 500, LAST)
    await _record(env, "خصم", 40, LAST)
    low = await hired(env, "cashier", "منى عادل", 1000)
    await _sql(env, """INSERT INTO hr_advances (id, tenant_id, employee_id, amount, note, record_type, date)
                       VALUES (gen_random_uuid(), :t, :e, 1200, '', 'سلفة', :d)""", t=env["tenant_id"], e=low, d=LAST)
    await lines(env, BEFORE)
    with _noon(END):
        await approved(env, BEFORE)
    await _give(env, 200)
    return low


async def _give(env, amount, who=None) -> str:
    out = await call(env, "POST", "/hr/advances", json={"employee_id": who or env["employee"], "amount": str(amount), "safe_id": str(env["safe_id"])})
    return out["id"]


async def test_only_what_is_still_owed_is_carried_and_the_salaries_that_take_it_back_leave_nothing():
    env = await _staffed(False)
    first, second, gone = env["employee"], await hired(env, "cashier", "كريم حسن"), await hired(env, "accountant", "هالة فؤاد")
    # Last month took back 3,000 of the first one's 3,500: the 500 went on to this month.
    await _record(env, "سلفة", 3500, LAST)
    await lines(env, BEFORE)
    with _noon(END):
        await approved(env, BEFORE)
    await _give(env, 200, first)
    await call(env, "POST", f"/hr/advances/{await _give(env, 90, first)}/cancel", json={"reason": "رجّعها"})
    await _record(env, "خصم", 40)
    await _record(env, "مكافأة", 60)
    settled = await _give(env, 70, second)
    await _sql(env, """UPDATE hr_advances SET settled_reason = 'اتخصمت بره', settled_in_period_id = (SELECT id FROM hr_payroll_periods WHERE tenant_id = :t AND month = :m)
                        WHERE id = :i""", t=env["tenant_id"], m=BEFORE, i=settled)
    await _give(env, 110, second)
    await _give(env, 150, gone)
    await _sql(env, "UPDATE hr_employees SET is_active = false WHERE id = :i", i=gone)

    await _books_on(env)
    owed = {first: 700, second: 110, gone: 150}
    seen = (await call(env, "GET", "/accounting/opening/preview", "accountant", params={"date": str(clock.today())}))
    assert _carried(seen) == _carried(await _opened(env)) == await _owing(env) == owed
    assert seen["balanced"] and seen["sections"]["employees"] == {"count": 3, "debit": 960.0, "credit": 0.0}

    await lines(env)
    await approved(env)
    assert await _owing(env) == {gone: 150}, "the salaries took back the others'"


async def test_what_the_books_already_have_is_not_carried_again():
    """Accounting was on for a while before its opening entry was posted: an advance and a salary are in the books already."""
    env = await _staffed(False)
    await _give(env, 500)
    await _books_on(env)
    await _give(env, 200)
    assert await _owing(env) == {env["employee"]: 200}
    assert _carried(await call(env, "GET", "/accounting/opening/preview", "accountant", params={"date": str(FIRST)})) == {env["employee"]: 500}
    await lines(env)
    await approved(env)
    assert await _owing(env) == {env["employee"]: -500}, "the salary took back the 500 that the books never had"
    assert _carried(await _opened(env, FIRST)) == {env["employee"]: 500}
    assert await _owing(env) == {}


async def test_a_shifts_shortage_is_no_advance_and_is_not_counted_twice():
    """120 short before the books opened: the drawer was short of it already. The 70 a salary takes back is less of a shortage."""
    env = await _staffed(False)
    shift = await _shut(env, 120)
    await lines(env)
    await decide(env, shift, 70, 120)
    assert (await _figures(env))["net"] == -120
    await _books_on(env)
    assert _carried(await _opened(env)) == {}
    before = await _balances()
    await approved(env)
    now = await _balances()
    assert {k: now.get(k, 0) - before.get(k, 0) for k in now if now.get(k, 0) != before.get(k, 0)} == {
        "salaries_expense": 3000, "salaries_payable": -2930, "cash_shortage": -70}
    assert await _owing(env) == {}


async def _by_hand(env, amount: int) -> None:
    """The entry that puts right books opened without an advance."""
    accounts = dict((await _sql(env, "SELECT role, id FROM acc_accounts WHERE tenant_id = :t AND role IN ('employee_advances', 'opening_equity')", t=env["tenant_id"])))
    draft = await call(env, "POST", "/accounting/drafts", "accountant", 201, json={"date": str(clock.today()), "memo": "سلف قبل بداية الدفاتر", "lines": [
        {"account_id": str(accounts["employee_advances"]), "debit": str(amount), "party_type": "employee", "party_id": env["employee"]},
        {"account_id": str(accounts["opening_equity"]), "credit": str(amount)}]})
    await call(env, "POST", f"/accounting/drafts/{draft['id']}/post", "accountant")


async def test_books_opened_without_them_are_put_right_by_an_entry_written_by_hand():
    """A shop's own server may have opened its books before advances were carried. Its entry stays as it is."""
    env = await _staffed(False)
    await _books_on(env)
    await _opened(env)
    await _record(env, "سلفة", 500)  # given before that day: the books don't have it
    await lines(env)
    await approved(env)
    assert await _owing(env) == {env["employee"]: -500}
    await _by_hand(env, 500)
    assert await _owing(env) == {}


async def _cancel(env, advance: str) -> None:
    await call(env, "POST", f"/hr/advances/{advance}/cancel", json={"reason": "رجّعها"})


async def _safe_differs(env) -> bool:
    """Whether the books and the safe disagree."""
    return any(not i["ok"] for i in (await call(env, "GET", "/accounting/reconciliation", "accountant"))["items"] if i["key"].startswith("safe"))


async def test_a_carried_advance_that_is_cancelled_gives_the_money_back_in_the_books_too():
    env = await _staffed(False)
    carried = await _give(env, 300)
    await _books_on(env)
    early = await _give(env, 100)  # the books have its entry, and the opening entry comes after
    await _opened(env)
    later = await _give(env, 50)
    assert await _owing(env) == {env["employee"]: 450}
    before = await _balances()
    for advance, left in ((carried, 150), (early, 50), (later, 0)):
        await _cancel(env, advance)
        assert (await _owing(env)).get(env["employee"], 0) == left
        assert not await _safe_differs(env)
    assert (await _balances()).get("opening_equity") == before.get("opening_equity"), "nothing of it was earned or lost"


async def test_cancelling_an_advance_before_there_is_an_opening_entry_posts_nothing():
    env = await _staffed(False)
    advance = await _give(env, 300)
    await _books_on(env)
    await _cancel(env, advance)
    assert await _owing(env) == {}
    assert _carried(await _opened(env)) == {} and not await _safe_differs(env)


@pytest.mark.parametrize("by_hand", [False, True])
async def test_cancelling_one_the_books_were_opened_without(by_hand):
    """The safe has its money back. The employee's account goes down only by what an entry written by hand put there."""
    env = await _staffed(False)
    advance = await _give(env, 300)
    await _sql(env, "UPDATE hr_advances SET status = 'cancelled' WHERE id = :i", i=advance)  # the entry is made as those were
    await _books_on(env)
    assert _carried(await _opened(env)) == {}
    await _sql(env, "UPDATE hr_advances SET status = 'active' WHERE id = :i", i=advance)
    if by_hand:
        await _by_hand(env, 300)
    await _cancel(env, advance)
    assert await _owing(env) == {} and not await _safe_differs(env)


async def test_an_approved_salary_not_paid_yet_is_carried_and_paying_it_leaves_nothing():
    """What is left to pay: after the penalty and the advance the month took back. An advance still open stays its own line."""
    env = await _staffed(False)
    low = await _last_month_approved(env)
    await _books_on(env)
    seen = await call(env, "GET", "/accounting/opening/preview", "accountant", params={"date": str(clock.today())})
    opened = await _opened(env)
    assert _carried(seen, "salaries") == _carried(opened, "salaries") == await _owing(env, "salaries_payable") == {env["employee"]: 2460}
    assert _carried(seen) == _carried(opened) == await _owing(env) == {env["employee"]: 200, low: 200}
    assert seen["balanced"] and seen["sections"]["salaries"] == {"count": 1, "debit": 0.0, "credit": 2460.0}

    before = await _balances()
    await _pay(env)
    now = await _balances()
    assert now.get("salaries_payable", 0) - before["salaries_payable"] == 2460
    assert await _owing(env, "salaries_payable") == {}, "paid: nothing is owed to them"
    assert await _owing(env) == {env["employee"]: 200, low: 200}, "paying a month takes no advance back"

    await lines(env)
    await approved(env)
    await _pay(env, MONTH)
    assert await _owing(env) == await _owing(env, "salaries_payable") == {}


async def test_a_paid_month_and_one_not_approved_yet_are_owed_to_nobody():
    env = await _staffed(False)
    await _rich(env)
    await lines(env, BEFORE)
    with _noon(END):
        await approved(env, BEFORE)
        await _pay(env)
    await lines(env)
    await _books_on(env)
    assert _carried(await _opened(env), "salaries") == {}


async def test_a_month_paid_after_the_books_began_without_their_opening_entry_is_put_right_by_it():
    env = await _staffed(False)
    await _last_month_approved(env)
    await _books_on(env)
    await _pay(env)
    assert await _owing(env, "salaries_payable") == {env["employee"]: -2460}
    assert _carried(await _opened(env), "salaries") == {env["employee"]: 2460}
    assert await _owing(env, "salaries_payable") == {}


async def test_a_carried_month_that_is_opened_again_is_not_owed_twice():
    """No entry of its own to reverse: what the opening entry carried of it goes back to where it came from."""
    env = await _staffed(False)
    low = await _last_month_approved(env)
    await _books_on(env)
    await _opened(env)
    await _month(env, "reopen")
    assert await _owing(env, "salaries_payable") == {}
    assert await _owing(env) == {env["employee"]: 700, low: 1200}, "the advances the month had taken back are owed again"
    for again in (True, False):  # approved with the books on, the month has an entry, and opening it once more reverses that
        await lines(env, BEFORE)
        await approved(env, BEFORE)
        assert await _owing(env, "salaries_payable") == {env["employee"]: 2460}
        assert await _owing(env) == {env["employee"]: 200, low: 200}
        if again:
            await _month(env, "reopen")
            assert await _owing(env, "salaries_payable") == {} and await _owing(env) == {env["employee"]: 700, low: 1200}
    await _pay(env)
    assert await _owing(env, "salaries_payable") == {} and await _owing(env) == {env["employee"]: 200, low: 200}


async def test_opening_a_month_again_leaves_the_books_alone_when_they_never_had_it():
    """Books opened before salaries were carried (a shop's own server): there is no salary in them to take out."""
    env = await _staffed(False)
    await _last_month_approved(env)
    await _books_on(env)
    for status in ("draft", "approved"):  # the entry is made as if nobody was owed a salary, as those were
        await _sql(env, "UPDATE hr_payroll_periods SET status = :s WHERE tenant_id = :t AND month = :m", t=env["tenant_id"], m=BEFORE, s=status)
        if status == "draft":
            assert _carried(await _opened(env), "salaries") == {}
    await _month(env, "reopen")
    assert await _owing(env, "salaries_payable") == {}
    await lines(env, BEFORE)
    await approved(env, BEFORE)
    await _pay(env)
    assert await _owing(env, "salaries_payable") == {}
