"""A customer's payment was recorded in a drawer, the shift was counted and closed, and then it turns out nobody took the money.
The debt comes back today, the shift's shortage and what the cashier was charged for it are corrected today, and the closed
shift keeps its own figures. It could only be left as it was."""
import json
import uuid
from datetime import timedelta
from decimal import Decimal as D

import pytest

from app.platform.tenancy import clock
from tests.shortage_steps import approved, decide, hired, lines, net
from tests.test_accounting_ledger import _balances
from tests.test_cancel_a_drawer_payment import BOTH, WHY, _line, _owing, _paid, _shift
from tests.test_give_back_after_closing import FIGURES, _owes, _safe
from tests.test_ready_finance import _client, _sql, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_returns_in_a_closed_month import _call, _close, _last_month, _reports

PAY = "SELECT record_type, amount, date, note, status, shift_id FROM hr_advances WHERE tenant_id = :t ORDER BY created_at, record_type"


async def _counted(env, shift: uuid.UUID, amount: str) -> None:
    """The drawer counted with a manager."""
    r = await _call(env, "POST", f"/shifts/{shift}/close-with-manager", json={
        "closing_balance": amount, "next_day_drawer": "0", "manager_id": str(env["users"]["boss"]), "manager_password": "Pass12345!"})
    assert r.status_code == 200, r.text


async def _short(accounting: bool = False, counted: str = "0", payments: int = 1, deduct: int = 100) -> tuple[dict, str, list[str], uuid.UUID]:
    """He owed 300, each payment of 100 was recorded in the admin's drawer, and `counted` was in it at the closing. `deduct` of
    the shortage was taken off this month's salary, which isn't approved yet: (shop, customer, payments, shift)."""
    env, customer = await _owing(accounting)
    await hired(env)
    shift = await _shift(env)
    env["profit"] = await _profit(env)
    paid = [await _paid(env, customer) for _ in range(payments)]
    await _counted(env, shift, counted)
    if deduct:
        [line] = await lines(env)
        await decide(env, shift, deduct, line["amount"])
    return env, customer, paid, shift


async def _ask(env, payment: str, who: str = "accountant"):
    async with _client() as c:
        return await c.get(f"/customers/payments/{payment}/never-taken", headers=env["h"][who])


async def _never(env, payment: str, who: str = "accountant", **more):
    async with _client() as c:
        return await c.post(f"/customers/payments/{payment}/reverse", headers=env["h"][who], json={**WHY, "never_taken": True, **more})


async def _pay(env) -> list[tuple]:
    return [(r.record_type, D(str(r.amount))) for r in await _sql(env, PAY, t=env["tenant_id"]) if r.status != "cancelled"]


async def _profit(env) -> D:
    return D((await _reports(env, clock.today().replace(day=1), clock.today()))["/reports/profit"]["net_profit"])


async def _flow(env) -> dict:
    return (await _reports(env, clock.today(), clock.today()))["/reports/cash-flow"]


async def _left(env, paid: bool = True) -> None:
    """The cashier stops working here, after this month's salary took the shortage from him (`paid`) or before."""
    if paid:
        assert await net(env) == 2900
        await approved(env)
    await _sql(env, "UPDATE hr_employees SET is_active = false WHERE tenant_id = :t", t=env["tenant_id"])


async def _owed(env, status: str = "draft") -> list[dict]:
    """The expenses waiting for approval, as its page lists them."""
    r = await _call(env, "GET", "/expenses", params={"status": status})
    assert r.status_code == 200, r.text
    return [e for e in r.json()["data"] if e["correction_id"]]


def _effect(r) -> tuple:
    assert r.status_code == 200, r.text
    x = r.json()
    return D(x["shortage"]), D(x["pays_back"]), D(x["asks_again"]), D(x["over"]), x["refusal"]


async def _state(env, customer: str, shift) -> tuple:
    return (await _owes(env, customer), await _safe(env), await _pay(env), await _sql(env, FIGURES, s=shift),
            await _balances() if env.get("accounting") else None,
            await _sql(env, "SELECT COUNT(*) AS n FROM customer_payments WHERE tenant_id = :t", t=env["tenant_id"]))


@BOTH
async def test_the_debt_the_shortage_and_the_cashiers_pay_are_corrected_today(accounting):
    env, customer, (payment,), shift = await _short(accounting)
    await approved(env)
    env["accounting"] = accounting
    figures, held, books = await _sql(env, FIGURES, s=shift), await _safe(env), await _balances() if accounting else {}
    assert await _owes(env, customer) == 200 and await _pay(env) == [("خصم", 100)] and figures[0].difference == -100
    assert _effect(await _ask(env, payment)) == (100, 100, 0, 0, None)

    flow = await _flow(env)
    r = await _never(env, payment)
    assert r.status_code == 200, r.text
    assert await _flow(env) == flow, "the cash flow of the day too: nothing came in or went out"
    assert (r.json()["amount"], r.json()["reverses_id"], r.json()["safe_id"], r.json()["shift_id"]) == (-100.0, payment, None, None)
    assert WHY["reason"] in r.json()["note"]
    assert (await _owes(env, customer), await _safe(env)) == (300, held), "no money moves: there never was any"
    assert await _sql(env, FIGURES, s=shift) == figures, "the closed shift keeps its own figures"
    rows = await _sql(env, PAY, t=env["tenant_id"])
    assert [(x.record_type, x.amount, x.shift_id) for x in rows] == [("خصم", 100, shift), ("مكافأة", 100, shift)]
    assert rows[1].date == clock.today()
    if accounting:
        now = await _balances()
        assert {k: now.get(k, 0) - books.get(k, 0) for k in {*now, *books} if now.get(k, 0) != books.get(k, 0)} == {
            "receivables": 100, "cash_shortage": -100}

    line = await _line(env, customer, r.json()["id"])
    assert (line["type"], line["debit"]) == ("payment_reversal", 100.0) and (await _line(env, customer, payment))["can_reverse"] is False
    said = await _sql(env, "SELECT details, user_id FROM audit_log WHERE tenant_id = :t AND entity_type = 'customer_payment' "
                           "AND action_type = 'never_taken'", t=env["tenant_id"])
    assert len(said) == 1 and str(said[0].user_id) == str(env["users"]["accountant"])
    told = json.loads(said[0].details)
    assert (told["reason"], told["shift_id"], D(told["shortage_corrected"]), D(told["paid_back"])) == (WHY["reason"], str(shift), 100, 100)

    # The closed shift says so, or its old shortage would be read as still standing.
    summary = (await _call(env, "GET", f"/shifts/{shift}/summary")).json()
    assert D(str(summary["variance"])) == -100
    assert [(D(str(x["amount"])), x["on"], bool(x["customer"])) for x in summary["corrections"]] == [(100, clock.today().isoformat(), True)]

    before = await _state(env, customer, shift)
    assert (await _never(env, payment)).status_code == 409
    assert (await _call(env, "POST", f"/customers/payments/{payment}/reverse", json={**WHY, "safe_id": str(env["safe_id"])})).status_code == 409
    assert await _state(env, customer, shift) == before, "a second press changes nothing"


async def test_two_presses_at_once_correct_it_once():
    import asyncio

    env, customer, (payment,), shift = await _short()
    await approved(env)
    answers = await asyncio.gather(*(_never(env, payment) for _ in range(4)))
    assert sorted(r.status_code for r in answers) == [200, 409, 409, 409]
    assert await _owes(env, customer) == 300 and await _pay(env) == [("خصم", 100), ("مكافأة", 100)]


async def test_a_deduction_of_a_month_still_open_is_taken_off_until_it_is_decided_again():
    env, customer, (payment,), shift = await _short(counted="0", payments=1)
    assert await net(env) == 2900
    assert _effect(await _ask(env, payment)) == (100, 0, 100, 0, None)
    assert (await _never(env, payment)).status_code == 200
    assert await _pay(env) == [] and (await _call(env, "GET", "/hr/payroll/period", params={"month": clock.current_month()})).json()["changed"]
    assert await lines(env) == [] and await net(env) == 3000, "nothing is short any more"


async def test_an_approved_salary_is_not_touched_and_the_next_one_takes_it():
    from app.activities.general.modules.hr.services import payroll
    from app.db.base import AsyncSessionLocal
    from app.platform.tenancy.context import bind_tenant

    env, customer, (payment,), shift = await _short()
    await approved(env)
    entry = "SELECT * FROM hr_payroll_entries WHERE tenant_id = :t"
    paid = await _sql(env, entry, t=env["tenant_id"])

    assert _effect(await _ask(env, payment)) == (100, 100, 0, 0, None)
    assert (await _never(env, payment)).status_code == 200
    assert await _sql(env, entry, t=env["tenant_id"]) == paid
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        after = (clock.today().replace(day=28) + timedelta(days=7)).strftime("%Y-%m")
        [records] = (await payroll.load_records(s, after)).values()
    assert [(x["kind"], x["amount"]) for x in records] == [("bonus", 100)], "the first salary not approved yet takes it"


async def test_a_closed_month_is_not_touched():
    last = _last_month()[1]
    at = clock.day_start(last) + timedelta(hours=12)
    with pytest.MonkeyPatch.context() as m:
        m.setattr(clock, "now", lambda: at)
        env, customer, (payment,), shift = await _short(accounting=True, deduct=0)
    for table, column in (("shifts", "closed_at"), ("customer_payments", "created_at"), ("drawer_transactions", "created_at")):
        await _sql(env, f"UPDATE {table} SET {column} = :at WHERE tenant_id = :t AND {column} IS NOT NULL", at=at, t=env["tenant_id"])
    await _close(env, f"{last:%Y-%m}")
    entries = "SELECT id, date FROM acc_entries WHERE tenant_id = :t ORDER BY number"
    before, held = await _sql(env, entries, t=env["tenant_id"]), await _sql(env, FIGURES, s=shift)
    assert before and {x.date for x in before} == {last}

    assert (await _never(env, payment)).status_code == 200
    after = await _sql(env, entries, t=env["tenant_id"])
    assert after[:len(before)] == before and [x.date for x in after[len(before):]] == [clock.today()]
    assert await _sql(env, FIGURES, s=shift) == held and await _owes(env, customer) == 300


async def test_a_shortage_nobody_deducted_gives_nothing_back():
    env, customer, (payment,), shift = await _short(deduct=0)
    [line] = await lines(env)
    await decide(env, shift, 0, line["amount"])
    assert _effect(await _ask(env, payment)) == (100, 0, 0, 0, None)
    assert (await _never(env, payment)).status_code == 200
    assert await _pay(env) == [] and await _owes(env, customer) == 300


async def test_no_shortage_or_no_count_is_refused_with_a_way_out():
    env, customer, (payment,), shift = await _short(counted="100", deduct=0)
    env["accounting"] = False
    before = await _state(env, customer, shift)
    said = (await _ask(env, payment)).json()["refusal"]
    assert "من غير عجز" in said and "«الفلوس رجعت للعميل»" in said
    r = await _never(env, payment)
    assert (r.status_code, r.json()["detail"]) == (409, said)
    await _sql(env, "UPDATE shifts SET closing_balance = NULL, difference = NULL WHERE id = :s", s=shift)  # closed by the night
    said = (await _ask(env, payment)).json()["refusal"]
    assert "شاشة الورديات" in said and (await _never(env, payment)).json()["detail"] == said
    await _sql(env, "UPDATE shifts SET closing_balance = 100, difference = 0 WHERE id = :s", s=shift)
    assert await _state(env, customer, shift) == before


async def test_a_shortage_smaller_than_the_payment_says_how_much_is_left_over():
    env, customer, (payment,), shift = await _short(accounting=True, counted="95", deduct=5)
    await approved(env)
    books = await _balances()
    assert _effect(await _ask(env, payment)) == (5, 5, 0, 95, None)
    assert (await _never(env, payment)).status_code == 200
    now = await _balances()
    assert {k: now.get(k, 0) - books.get(k, 0) for k in {*now, *books} if now.get(k, 0) != books.get(k, 0)} == {
        "receivables": 100, "cash_shortage": -5, "cash_surplus": -95}
    assert await _pay(env) == [("خصم", 5), ("مكافأة", 5)], "he gets back what he was charged, never the extra"


async def test_the_second_payment_is_measured_against_what_is_left_of_the_shortage():
    env, customer, (one, two, three), shift = await _short(accounting=True, counted="150", payments=3, deduct=150)
    await approved(env)
    assert await _pay(env) == [("خصم", 150)]
    assert _effect(await _ask(env, two)) == (150, 100, 0, 0, None)
    assert (await _never(env, one)).status_code == 200
    assert _effect(await _ask(env, two)) == (50, 50, 0, 50, None)
    assert (await _never(env, two)).status_code == 200
    said = (await _ask(env, three)).json()["refusal"]
    assert "اتصحّح" in said and "«الفلوس رجعت للعميل»" in said
    assert (await _never(env, three)).status_code == 409
    assert await _pay(env) == [("خصم", 150), ("مكافأة", 100), ("مكافأة", 50)]
    now = await _balances()
    assert (now.get("cash_shortage", 0), now.get("cash_surplus", 0)) == (-150, -50), "no loss, and the 150 are his until his next salary"
    corrections = (await _call(env, "GET", f"/shifts/{shift}/summary")).json()["corrections"]
    assert [D(str(x["amount"])) for x in corrections] == [100, 50]


async def test_who_may_and_not_the_shifts_own_cashier_unless_he_is_the_owner():
    env, customer, (payment,), shift = await _short()
    for who in ("cashier", "boss"):
        assert (await _never(env, payment, who)).status_code == 403
    assert (await _ask(env, payment, "boss")).status_code == 403
    said = (await _ask(env, payment, "admin")).json()["refusal"]
    assert "ورديتك" in said and "صاحب المحل" in said
    r = await _never(env, payment, "admin")
    assert (r.status_code, r.json()["detail"]) == (403, said) and await _owes(env, customer) == 200
    owner = uuid.uuid4()
    await _sql(env, "INSERT INTO owner_accounts (id, login, full_name, password_hash) VALUES (:o, :e, 'صاحب المحل', 'x')", o=owner, e=f"{owner}@example.com")
    await _sql(env, "UPDATE users SET owner_account_id = :o WHERE id = :u", o=owner, u=env["users"]["admin"])
    assert _effect(await _ask(env, payment, "admin")) == (100, 0, 100, 0, None)
    assert (await _never(env, payment, "admin")).status_code == 200


async def test_whoever_doesnt_work_in_the_shifts_branch_is_told_which_it_is():
    env, customer, (payment,), shift = await _short()
    was = await _state(env, customer, shift)
    await _sql(env, "UPDATE user_warehouses SET warehouse_id = :w WHERE user_id = :u", w=env["warehouse2_id"], u=env["users"]["accountant"])
    await _sql(env, "UPDATE users SET all_branches = false WHERE id = :u", u=env["users"]["accountant"])
    [(branch,)] = await _sql(env, "SELECT name FROM warehouses WHERE id = :w", w=env["warehouse_id"])
    for r in (await _ask(env, payment), await _never(env, payment)):
        said = r.json()["detail"]
        assert r.status_code == 403 and branch in said and said.endswith("اطلب من المدير يضيفك."), said
    assert await _state(env, customer, shift) == was


async def test_only_for_cash_in_a_drawer_that_is_closed_and_with_nowhere_to_leave_from():
    env, customer = await _owing()
    drawer, safe = await _paid(env, customer), await _paid(env, customer, safe_id=str(env["safe_id"]))
    held = await _safe(env)
    for payment in (drawer, safe):
        assert (await _never(env, payment, "admin")).status_code == 409
        assert (await _ask(env, payment, "admin")).status_code == 409
    assert (await _ask(env, str(uuid.uuid4()))).status_code == 404
    env, customer, (payment,), shift = await _short()
    r = await _never(env, payment, safe_id=str(env["safe_id"]))
    assert r.status_code == 400 and await _owes(env, customer) == 200
    assert held


@pytest.mark.parametrize("told", [True, False])
async def test_a_shift_closed_without_a_manager_charged_nobody(told):
    """Nor any other, until it is decided: only the debt and the shortage are corrected."""
    env, customer = await _owing()
    if told:
        await hired(env)
    shift, payment = await _shift(env), await _paid(env, customer)
    assert (await _call(env, "POST", f"/shifts/{shift}/close", json={"closing_balance": "0"})).status_code == 200
    assert _effect(await _ask(env, payment)) == (100, 0, 0, 0, None)
    assert (await _never(env, payment)).status_code == 200
    assert await _pay(env) == [] and await _owes(env, customer) == 300


@BOTH
async def test_a_cashier_who_left_is_owed_by_a_draft_and_the_books_end_as_if_it_was_never_entered(accounting):
    env, customer, (payment,), shift = await _short(accounting)
    await _left(env)
    held, pay = await _safe(env), await _pay(env)
    asked = (await _ask(env, payment)).json()
    assert (D(asked["pays_back"]), asked["left"], asked["refusal"]) == (100, True, None)
    r = await _never(env, payment)
    assert r.status_code == 200, r.text

    # Waiting: the debt is back, no money has moved, and nothing was written where no salary would ever take it.
    [draft] = await _owed(env)
    assert (draft["id"], draft["correction_id"]) == (r.json()["expense_id"], r.json()["id"])
    assert (draft["status"], D(str(draft["amount"])), draft["owed_to"], bool(draft["owed_for"])) == ("draft", 100, "رانيا سمير", True)
    assert (await _owes(env, customer), await _safe(env), await _pay(env)) == (300, held, pay)
    assert await _profit(env) == env["profit"] - 2900, "his salary less what was taken from him: he hasn't been handed it yet"
    books = await _balances() if accounting else {}
    assert (sum(books.values()), books.get("cash_shortage", 0)) == (0, -100 if accounting else 0), "his until he has it"
    assert (await _never(env, payment)).status_code == 409 and len(await _owed(env)) == 1, "one for each correction"

    r = await _call(env, "POST", f"/expenses/{draft['id']}/approve", json={"approved": True, "safe_id": str(env["safe_id"])})
    assert r.status_code == 200, r.text
    assert (await _owes(env, customer), await _safe(env), await _owed(env)) == (300, held - 100, [])
    assert await _profit(env) == env["profit"] - 3000, "his whole salary, and nothing else"
    report = (await _reports(env, clock.today().replace(day=1), clock.today()))["/reports/profit"]
    assert (D(report["total_expenses"]), [e for e in report["expenses_detail"] if e["opens"] == "shift_shortage"]) == (3000, []), "no shift was short"
    if accounting:
        after = await _balances()
        assert (sum(after.values()), after.get("cash_shortage", 0), after["receivables"]) == (0, 0, books["receivables"])


async def test_what_he_is_owed_keeps_its_amount_and_waits_until_he_has_it():
    env, customer, (payment,), shift = await _short()
    await _left(env)
    held = await _safe(env)
    one = (await _never(env, payment)).json()["expense_id"]
    for change in ({"amount": "20"}, {"category_id": None}, {"is_recurring": True}, {"notes": "x", "description": "غيره"}):
        r = await _call(env, "PUT", f"/expenses/{one}", json=change)
        assert r.status_code == 409 and "رانيا سمير" in r.json()["detail"], r.text
    assert (await _call(env, "PUT", f"/expenses/{one}", json={"notes": "هييجي ياخدها الخميس"})).status_code == 200
    with pytest.raises(Exception, match="uq_expenses_correction"):
        await _sql(env, "INSERT INTO expenses (amount, description, status, correction_id) SELECT amount, description, 'draft', correction_id "
                        "FROM expenses WHERE tenant_id = :t AND id = :i", t=env["tenant_id"], i=uuid.UUID(one))

    # Paid from the wrong safe and cancelled: the money is back, and it is still his.
    approve = {"approved": True, "safe_id": str(env["safe_id"])}
    assert (await _call(env, "POST", f"/expenses/{one}/approve", json=approve)).status_code == 200
    assert await _safe(env) == held - 100 and await _owed(env) == []
    assert (await _call(env, "POST", f"/expenses/{one}/cancel", json={"reason": "خزنة غلط"})).status_code == 200
    [again] = await _owed(env)
    assert await _safe(env) == held and again["id"] != one and (D(str(again["amount"])), again["owed_to"]) == (100, "رانيا سمير")
    listed = (await _call(env, "GET", "/expenses", params={"expense_id": again["id"]})).json()
    assert [e["id"] for e in listed["data"]] == [again["id"]] and listed["total"] == 1
    assert (await _call(env, "POST", f"/expenses/{again['id']}/approve", json=approve)).status_code == 200
    assert await _safe(env) == held - 100 and await _owed(env) == []


async def test_who_left_before_anything_was_taken_from_him_is_owed_nothing():
    env, customer, (payment,), shift = await _short()
    await _left(env, paid=False)
    asked = (await _ask(env, payment)).json()
    assert (D(asked["pays_back"]), D(asked["asks_again"]), asked["left"], asked["refusal"]) == (0, 100, False, None)
    r = await _never(env, payment)
    assert (r.status_code, r.json()["expense_id"]) == (200, None)
    assert await _owed(env) == [] and await _owes(env, customer) == 300 and await _pay(env) == []
