"""A customer's payment was recorded in a drawer, the shift was counted and closed, and then it turns out nobody took the money.
The debt comes back today, the shift's shortage and what the cashier was charged for it are corrected today, and the closed
shift keeps its own figures. It could only be left as it was."""
import json
import uuid
from datetime import timedelta
from decimal import Decimal as D

import pytest

from app.db.base import engine
from app.db.migrate import _execute_script
from app.db.migrations import MIGRATIONS
from app.platform.tenancy import clock
from tests.test_accounting_ledger import _balances
from tests.test_cancel_a_drawer_payment import BOTH, WHY, _line, _owing, _paid, _shift
from tests.test_give_back_after_closing import FIGURES, _owes, _safe
from tests.test_ready_finance import _client, _sale, _sql, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_returns_in_a_closed_month import _call, _close, _last_month, _reports

PAY = "SELECT record_type, amount, date, note, status, shift_id FROM hr_advances WHERE tenant_id = :t ORDER BY created_at, record_type"


async def _counted(env, shift: uuid.UUID, amount: str) -> None:
    """The drawer counted with a manager: the difference goes on the cashier's pay."""
    r = await _call(env, "POST", f"/shifts/{shift}/close-with-manager", json={
        "closing_balance": amount, "next_day_drawer": "0", "manager_id": str(env["users"]["boss"]), "manager_password": "Pass12345!"})
    assert r.status_code == 200, r.text


async def _short(accounting: bool = False, counted: str = "0", payments: int = 1) -> tuple[dict, str, list[str], uuid.UUID]:
    """He owed 300, each payment of 100 was recorded in the admin's drawer, and `counted` was in it at the closing:
    (shop, customer, payments, shift)."""
    env, customer = await _owing(accounting)
    await _sql(env, "INSERT INTO hr_employees (name, monthly_salary, user_id) VALUES ('رانيا سمير', 3000, :u)", u=env["users"]["admin"])
    shift = await _shift(env)
    env["profit"] = await _profit(env)
    paid = [await _paid(env, customer) for _ in range(payments)]
    await _counted(env, shift, counted)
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
        await _call(env, "PUT", "/hr/settings", json={"settings": {"records_attendance": False}})
        month = {"month": clock.current_month()}
        assert (await _call(env, "POST", "/hr/payroll/calculate", json=month)).json()["total"] == 2900
        for step in ("submit", "approve"):
            r = await _call(env, "POST", f"/hr/payroll/period/{step}", params=month)
            assert r.status_code == 200, r.text
    await _sql(env, "UPDATE hr_employees SET is_active = false WHERE tenant_id = :t", t=env["tenant_id"])


async def _owed(env, status: str = "draft") -> list[dict]:
    """The expenses waiting for approval, as its page lists them."""
    r = await _call(env, "GET", "/expenses", params={"status": status})
    assert r.status_code == 200, r.text
    return [e for e in r.json()["data"] if e["correction_id"]]


def _effect(r) -> tuple:
    assert r.status_code == 200, r.text
    x = r.json()
    return D(x["shortage"]), D(x["pays_back"]), D(x["over"]), x["refusal"]


async def _state(env, customer: str, shift) -> tuple:
    return (await _owes(env, customer), await _safe(env), await _pay(env), await _sql(env, FIGURES, s=shift),
            await _balances() if env.get("accounting") else None,
            await _sql(env, "SELECT COUNT(*) AS n FROM customer_payments WHERE tenant_id = :t", t=env["tenant_id"]))


@BOTH
async def test_the_debt_the_shortage_and_the_cashiers_pay_are_corrected_today(accounting):
    env, customer, (payment,), shift = await _short(accounting)
    env["accounting"] = accounting
    figures, held, books = await _sql(env, FIGURES, s=shift), await _safe(env), await _balances() if accounting else {}
    assert await _owes(env, customer) == 200 and await _pay(env) == [("خصم", 100)] and figures[0].difference == -100
    assert _effect(await _ask(env, payment)) == (100, 100, 0, None)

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
    answers = await asyncio.gather(*(_never(env, payment) for _ in range(4)))
    assert sorted(r.status_code for r in answers) == [200, 409, 409, 409]
    assert await _owes(env, customer) == 300 and await _pay(env) == [("خصم", 100), ("مكافأة", 100)]


async def test_an_approved_salary_is_not_touched_and_the_next_one_takes_it():
    from app.activities.general.modules.hr.services import payroll
    from app.db.base import AsyncSessionLocal
    from app.platform.tenancy.context import bind_tenant

    env, customer, (payment,), shift = await _short()
    month = clock.current_month()
    period = uuid.uuid4()
    await _sql(env, "INSERT INTO hr_payroll_periods (id, month, status, approved_at) VALUES (:p, :m, 'approved', now())", p=period, m=month)
    await _sql(env, "INSERT INTO hr_payroll_entries (period_id, employee_id, base_salary, deductions, net_salary) "
                    "SELECT :p, id, 3000, 100, 2900 FROM hr_employees WHERE tenant_id = :t", p=period, t=env["tenant_id"])
    await _sql(env, "UPDATE hr_advances SET collected_in_period_id = :p WHERE tenant_id = :t", p=period, t=env["tenant_id"])
    entry = "SELECT * FROM hr_payroll_entries WHERE tenant_id = :t"
    paid = await _sql(env, entry, t=env["tenant_id"])

    assert _effect(await _ask(env, payment)) == (100, 100, 0, None)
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
        env, customer, (payment,), shift = await _short(accounting=True)
    for table, column in (("shifts", "closed_at"), ("hr_advances", "created_at"), ("customer_payments", "created_at"), ("drawer_transactions", "created_at")):
        await _sql(env, f"UPDATE {table} SET {column} = :at WHERE tenant_id = :t AND {column} IS NOT NULL", at=at, t=env["tenant_id"])
    await _close(env, f"{last:%Y-%m}")
    entries = "SELECT id, date FROM acc_entries WHERE tenant_id = :t ORDER BY number"
    before, held = await _sql(env, entries, t=env["tenant_id"]), await _sql(env, FIGURES, s=shift)
    assert before and {x.date for x in before} == {last}

    assert (await _never(env, payment)).status_code == 200
    after = await _sql(env, entries, t=env["tenant_id"])
    assert after[:len(before)] == before and [x.date for x in after[len(before):]] == [clock.today()]
    assert await _sql(env, FIGURES, s=shift) == held and await _owes(env, customer) == 300


async def test_a_deduction_a_manager_dropped_is_not_given_back_twice():
    env, customer, (payment,), shift = await _short()
    await _sql(env, "UPDATE hr_advances SET status = 'cancelled' WHERE tenant_id = :t", t=env["tenant_id"])
    assert _effect(await _ask(env, payment)) == (100, 0, 0, None)
    assert (await _never(env, payment)).status_code == 200
    assert await _pay(env) == [] and await _owes(env, customer) == 300


async def test_no_shortage_or_no_count_is_refused_with_a_way_out():
    env, customer, (payment,), shift = await _short(counted="100")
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
    env, customer, (payment,), shift = await _short(accounting=True, counted="95")
    books = await _balances()
    assert _effect(await _ask(env, payment)) == (5, 5, 95, None)
    assert (await _never(env, payment)).status_code == 200
    now = await _balances()
    assert {k: now.get(k, 0) - books.get(k, 0) for k in {*now, *books} if now.get(k, 0) != books.get(k, 0)} == {
        "receivables": 100, "cash_shortage": -5, "cash_surplus": -95}
    assert await _pay(env) == [("خصم", 5), ("مكافأة", 5)], "he gets back what he was charged, never the extra"


async def test_the_second_payment_is_measured_against_what_is_left_of_the_shortage():
    env, customer, (one, two, three), shift = await _short(accounting=True, counted="150", payments=3)
    assert await _pay(env) == [("خصم", 150)]
    assert _effect(await _ask(env, two)) == (150, 100, 0, None)
    assert (await _never(env, one)).status_code == 200
    assert _effect(await _ask(env, two)) == (50, 50, 50, None)
    assert (await _never(env, two)).status_code == 200
    said = (await _ask(env, three)).json()["refusal"]
    assert "اتصحّح" in said and "«الفلوس رجعت للعميل»" in said
    assert (await _never(env, three)).status_code == 409
    assert await _pay(env) == [("خصم", 150), ("مكافأة", 100), ("مكافأة", 50)]
    now = await _balances()
    assert (now.get("cash_shortage", 0), now.get("cash_surplus", 0)) == (0, -50)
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
    assert _effect(await _ask(env, payment, "admin")) == (100, 100, 0, None)
    assert (await _never(env, payment, "admin")).status_code == 200


async def test_whoever_doesnt_work_in_the_shifts_branch_is_told_which_it_is():
    env, customer, (payment,), shift = await _short()
    was = await _state(env, customer, shift)
    await _sql(env, "UPDATE user_warehouses SET warehouse_id = :w WHERE user_id = :u", w=env["warehouse2_id"], u=env["users"]["accountant"])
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
    """Whoever closes alone isn't charged at the closing: only the debt and the shortage are corrected."""
    env, customer = await _owing()
    if told:
        await _sql(env, "INSERT INTO hr_employees (name, monthly_salary, user_id) VALUES ('رانيا سمير', 3000, :u)", u=env["users"]["admin"])
    shift, payment = await _shift(env), await _paid(env, customer)
    assert (await _call(env, "POST", f"/shifts/{shift}/close", json={"closing_balance": "0"})).status_code == 200
    assert _effect(await _ask(env, payment)) == (100, 0, 0, None)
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
    assert (sum(books.values()), books.get("cash_shortage", 0)) == (0, 0)
    assert (await _never(env, payment)).status_code == 409 and len(await _owed(env)) == 1, "one for each correction"

    r = await _call(env, "POST", f"/expenses/{draft['id']}/approve", json={"approved": True, "safe_id": str(env["safe_id"])})
    assert r.status_code == 200, r.text
    assert (await _owes(env, customer), await _safe(env), await _owed(env)) == (300, held - 100, [])
    assert await _profit(env) == env["profit"] - 3000, "his whole salary, and nothing else"
    report = (await _reports(env, clock.today().replace(day=1), clock.today()))["/reports/profit"]
    assert [D(e["amount"]) for e in report["expenses_detail"] if e["opens"] == "shift_shortage"] == [100], "closed, corrected, and owed back"
    if accounting:
        after = await _balances()
        assert (sum(after.values()), after["cash_shortage"], after["receivables"]) == (0, 100, books["receivables"])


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
    assert (D(asked["pays_back"]), asked["left"], asked["refusal"]) == (0, False, None)
    r = await _never(env, payment)
    assert (r.status_code, r.json()["expense_id"]) == (200, None)
    assert await _owed(env) == [] and await _owes(env, customer) == 300
    assert await _pay(env) == [("خصم", 100), ("مكافأة", 100)], "the two cancel out if he comes back"


# ── Closed before a deduction named its shift ─────────────────────────────────

async def _linked(env) -> tuple[int, int]:
    """The migration's own block over deductions that don't name their shift yet: how many of this shop's it said it linked, and left."""
    fix, said = dict(MIGRATIONS)["hr/20261229_03_shift_of_a_record.sql"], []
    async with engine.begin() as conn:
        await _execute_script(conn, fix[fix.index("DO $$"):], said.append)
    [[slug]] = await _sql(env, "SELECT slug FROM tenants WHERE id = :t", t=env["tenant_id"])
    return next(((int(line.split()[1]), int(line.split("shift, ")[1].split()[0])) for line in said if line.strip().startswith(f"{slug}: ")), (0, 0))


async def _as_before(env) -> None:
    """The deductions as they were written until 30 December 2026: without their shift, and with its day in UTC."""
    await _sql(env, """UPDATE hr_advances a SET shift_id = NULL,
                              note = replace(a.note, to_char(s.started_at AT TIME ZONE :zone, 'YYYY-MM-DD'), to_char(s.started_at AT TIME ZONE 'UTC', 'YYYY-MM-DD'))
                         FROM shifts s WHERE a.tenant_id = :t AND s.id = a.shift_id""", t=env["tenant_id"], zone=clock.TZ_NAME)


async def _another(env, customer: str, amount: str) -> tuple[str, uuid.UUID]:
    """The same cashier's next shift, a moment later, short by `amount`: (payment, shift)."""
    r = await _call(env, "POST", "/shifts/open", json={"warehouse_id": str(env["warehouse_id"]), "initial_amount": "0"})
    assert r.status_code in (200, 201), r.text
    shift, payment = await _shift(env), await _paid(env, customer, amount=amount)
    await _counted(env, shift, "0")
    return payment, shift


async def _shifts_of_pay(env) -> list[tuple]:
    return [(r.amount, r.shift_id) for r in await _sql(env, PAY, t=env["tenant_id"])]


async def test_an_old_deduction_is_linked_to_the_one_shift_it_fits():
    env, customer, (payment,), first = await _short()
    _, second = await _another(env, customer, "40")
    await _as_before(env)
    assert await _linked(env) == (2, 0), "closed within a minute of each other, and the amounts tell them apart"
    assert sorted(await _shifts_of_pay(env)) == [(40, second), (100, first)]
    assert await _linked(env) == (0, 0), "a second run finds nothing to do"
    assert _effect(await _ask(env, payment)) == (100, 100, 0, None)


async def test_two_shifts_that_fit_the_same_deduction_link_nothing_and_it_says_so():
    env, customer, (payment,), first = await _short()
    await _another(env, customer, "100")
    await _as_before(env)
    assert await _linked(env) == (0, 2)
    assert {shift for _, shift in await _shifts_of_pay(env)} == {None}

    before = await _pay(env)
    r = await _ask(env, payment)
    assert _effect(r) == (100, 0, 0, None) and r.json()["unsure"] is True
    assert (await _never(env, payment)).status_code == 200
    assert await _pay(env) == before == [("خصم", 100), ("خصم", 100)], "put right by hand in payroll"
    assert await _owes(env, customer) == 200, "what the customer owes, and the shortage, are corrected all the same"
    assert [D(str(x["amount"])) for x in (await _call(env, "GET", f"/shifts/{first}/summary")).json()["corrections"]] == [100]


@pytest.mark.parametrize("change", ["amount = 90", "created_at = created_at - interval '1 hour'", "note = 'فرق عجز/زيادة الدرج — وردية الفرع 2020-01-01'"])
async def test_a_deduction_that_fits_no_shift_is_left_for_payroll(change):
    env, _, (payment,), _ = await _short()
    await _as_before(env)
    await _sql(env, f"UPDATE hr_advances SET {change} WHERE tenant_id = :t", t=env["tenant_id"])
    assert await _linked(env) == (0, 1)
    r = await _ask(env, payment)
    assert _effect(r) == (100, 0, 0, None) and r.json()["unsure"] is True


async def test_a_shift_an_invoice_reached_late_is_known_by_both_its_deductions():
    env, _, (payment,), shift = await _short()
    sale = await _sale(env)
    await _sql(env, "UPDATE sales SET shift_id = :s WHERE id = :i AND tenant_id = :t", s=shift, i=sale.id, t=env["tenant_id"])
    await _sql(env, "UPDATE shifts SET difference = -140 WHERE id = :s AND tenant_id = :t", s=shift, t=env["tenant_id"])
    await _as_before(env)
    assert await _linked(env) == (0, 1), "the closing's 100 isn't all of the 140"
    await _sql(env, "INSERT INTO hr_advances (employee_id, amount, note, record_type, date) SELECT employee_id, 40, note || :late, record_type, date FROM hr_advances"
                    " WHERE tenant_id = :t", late=f"، تعديل لوصول الفاتورة {sale.invoice_number} بعد الإغلاق", t=env["tenant_id"])
    assert await _linked(env) == (2, 0)
    assert await _shifts_of_pay(env) == [(100, shift), (40, shift)]
    r = await _ask(env, payment)
    assert _effect(r) == (140, 100, 0, None) and r.json()["unsure"] is False


async def test_a_deduction_of_that_day_a_manager_dropped_asks_for_nothing():
    env, _, (payment,), _ = await _short()
    await _as_before(env)
    await _sql(env, "UPDATE hr_advances SET status = 'cancelled' WHERE tenant_id = :t", t=env["tenant_id"])
    r = await _ask(env, payment)
    assert _effect(r) == (100, 0, 0, None) and r.json()["unsure"] is False
