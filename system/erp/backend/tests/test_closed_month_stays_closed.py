"""Nothing entered late changes a closed month, and every refusal says what to do instead: a draft expense of that month is
recorded as of today, a drawer movement by its opposite today, salaries in the next month's. Salaries approved after their month
closed are an expense of today that keeps the month's name. The same with the books and without them."""
import uuid
from datetime import date, timedelta

import pytest

from app.activities.general.modules.finance.services import recurring
from app.db.base import AsyncSessionLocal
from app.platform.printing.sheet import AR_MONTHS
from app.platform.tenancy import clock
from app.platform.tenancy.context import bind_tenant
from tests.test_expense_of_a_closed_month import _figures, _kept
from tests.test_ready_finance import _sql, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_returns_in_a_closed_month import _call, _close, _last_month, _reports, _shop, _sold

BOTH = pytest.mark.parametrize("accounting", [True, False])


async def _with_last_month(accounting: bool) -> tuple[dict, tuple[date, date], str]:
    """A shop whose books cover last month, still open."""
    env = await _shop(accounting)
    await _sold(env, before=True)
    last = _last_month()
    return env, last, last[0].strftime("%Y-%m")


async def _draft(env, on: date, **more) -> str:
    r = await _call(env, "POST", "/expenses", json={
        "warehouse_id": str(env["warehouse_id"]), "amount": 50, "description": "إيجار المعرض", "date": on.isoformat(),
        "payment_method": "safe", "safe_id": str(env["safe_id"]), "notes": "إيصال 12", **more})
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def _expense(env, expense: str):
    return (await _sql(env, "SELECT * FROM expenses WHERE tenant_id = :t AND id = :i", t=env["tenant_id"], i=uuid.UUID(expense)))[0]


@BOTH
async def test_a_draft_of_a_closed_month_is_recorded_as_of_today(accounting):
    env, last, month = await _with_last_month(accounting)
    draft, other = await _draft(env, last[1]), await _draft(env, last[1])
    await _close(env, month)
    closed, kept = await _figures(env, *last), await _kept(env)

    r = await _call(env, "POST", f"/expenses/{draft}/approve", json={"approved": True})
    assert r.status_code == 400 and r.json()["can_date_today"] is True, r.text
    for said in ("إيجار المعرض", month, "مغلق", "بتاريخ النهارده"):
        assert said in r.json()["detail"], r.text
    assert await _kept(env) == kept

    r = await _call(env, "POST", f"/expenses/{draft}/approve", json={"approved": True, "date_today": True})
    assert r.status_code == 200, r.text
    row, own = await _expense(env, draft), last[1]
    assert (row.status, row.date) == ("approved", clock.today())
    assert row.notes == f"إيصال 12 · تاريخه الأصلي {own.day} {AR_MONTHS[own.month - 1]} {own.year}"
    assert await _figures(env, *last) == closed
    assert (await _reports(env, clock.today(), clock.today()))["/reports/profit"]["total_expenses"] == "50.00"
    if accounting:
        [entry] = await _sql(env, "SELECT date FROM acc_entries WHERE tenant_id = :t AND source_type = 'expense'", t=env["tenant_id"])
        assert entry.date == clock.today()

    assert (await _call(env, "POST", f"/expenses/{other}/approve", json={"approved": False})).status_code == 200, "refusing one moves no money"
    assert await _figures(env, *last) == closed


async def test_an_open_months_draft_keeps_its_date():
    env, last, _ = await _with_last_month(accounting=False)
    draft = await _draft(env, last[1])
    r = await _call(env, "POST", f"/expenses/{draft}/approve", json={"approved": True, "date_today": True})
    assert r.status_code == 200, r.text
    row = await _expense(env, draft)
    assert (row.date, row.notes) == (last[1], "إيصال 12")


async def test_a_recurring_one_goes_on_from_its_own_date():
    """Dated today, the next one would be a month from today, and this month's rent would be skipped."""
    env, last, month = await _with_last_month(accounting=False)
    draft = await _draft(env, last[1], is_recurring=True, recurring_interval="monthly")
    await _close(env, month)
    r = await _call(env, "POST", f"/expenses/{draft}/approve", json={"approved": True, "date_today": True})
    assert r.status_code == 200, r.text
    [due] = await _sql(env, "SELECT CAST(CAST(:d AS date) + interval '1 month' AS date) AS on", d=last[1])
    for _ in range(2):  # the night's job makes no second one
        rows = await _sql(env, "SELECT date, status, notes, is_recurring FROM expenses WHERE tenant_id = :t AND recurred_from = :i",
                          t=env["tenant_id"], i=uuid.UUID(draft))
        assert [tuple(r) for r in rows] == [(due.on, "draft", "إيصال 12", True)]
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, env["tenant_id"])
            await recurring.create_due(s, max(due.on, clock.today()))
            await s.commit()


async def _moved(env, on: date, **body) -> str:
    """A drawer movement of that day, in the admin's shift, still open."""
    shift = (await _sql(env, "SELECT id FROM shifts WHERE tenant_id = :t AND status = 'open' ORDER BY started_at DESC", t=env["tenant_id"]))[0].id
    r = await _call(env, "POST", f"/shifts/{shift}/transactions", json={"amount": 20, "note": "حركة", "payment_method": "cash", **body})
    assert r.status_code == 200, r.text
    if on != clock.today():
        at = clock.day_start(on) + timedelta(hours=12)
        for table in ("drawer_transactions", "customer_payments", "wallet_transactions"):
            await _sql(env, f"UPDATE {table} SET created_at = :at WHERE tenant_id = :t AND created_at >= :today", at=at, t=env["tenant_id"],
                       today=clock.day_start(clock.today()))
    return r.json()["id"]


INCOME = {"type": "deposit", "income": True}
OPPOSITES = [({"type": "expense"}, INCOME, ("«إيداع»", "إيراد")), (INCOME, {"type": "expense"}, ("«مصروف»",)),
             ({"type": "deposit"}, {"type": "withdrawal"}, ("«سحب»",)), ({"type": "withdrawal"}, {"type": "deposit"}, ("«إيداع»", "فلوس المحل"))]


@BOTH
@pytest.mark.parametrize("kind,opposite,says", OPPOSITES, ids=["expense", "income", "deposit", "withdrawal"])
async def test_a_closed_months_drawer_movement_is_undone_by_its_opposite_today(kind, opposite, says, accounting):
    env, last, month = await _with_last_month(accounting)
    tx = await _moved(env, last[1], **kind)
    await _close(env, month)
    closed = await _figures(env, *last)
    before = await _reports(env, last[0], clock.today())

    r = await _call(env, "DELETE", f"/shifts/transactions/{tx}")
    assert r.status_code == 400, r.text
    for said in (month, "مغلق", "20.00", "النهارده", *says):
        assert said in r.json()["detail"], r.text
    assert (await _sql(env, "SELECT cancelled_at FROM drawer_transactions WHERE tenant_id = :t AND id = :i", t=env["tenant_id"], i=uuid.UUID(tx)))[0][0] is None

    todays = await _moved(env, clock.today(), **opposite)  # what it says to do
    assert await _figures(env, *last) == closed
    after = await _reports(env, last[0], clock.today())
    change = {"expense": -20, "withdrawal": -20}.get(kind["type"], 20)
    if "income" in kind or kind["type"] == "expense":  # the owner's money is no profit
        assert float(after["/reports/profit"]["net_profit"]) == float(before["/reports/profit"]["net_profit"]) - change
    if not accounting:
        assert float(after["/reports/cash-flow"]["net_cash_flow"]) == float(before["/reports/cash-flow"]["net_cash_flow"]) - change
    assert (await _call(env, "DELETE", f"/shifts/transactions/{todays}")).status_code == 204, "this month's is cancelled as before"


@BOTH
async def test_a_customers_receipt_in_the_drawer_is_still_undone_today(accounting):
    """The drawer is its only way back, and it is undone by a receipt of today: the closed month keeps the first one."""
    env, last, month = await _with_last_month(accounting)
    tx = await _moved(env, last[1], type="deposit", customer_id=str(env["customer_id"]))
    await _close(env, month)
    closed = await _figures(env, *last)
    r = await _call(env, "DELETE", f"/shifts/transactions/{tx}")
    assert r.status_code == 204, r.text
    assert await _figures(env, *last) == closed


async def _salaries(env, month: str) -> None:
    """One employee's 3000 for the month, sent for review."""
    await _sql(env, "UPDATE tenants SET active_modules = active_modules - 'hr' || CAST(:hr AS jsonb) WHERE id = :t", hr='["hr"]', t=env["tenant_id"])
    r = await _call(env, "POST", "/hr/employees", json={"name": "سارة علي", "monthly_salary": 3000})
    assert r.status_code in (200, 201), r.text
    await _call(env, "PUT", "/hr/settings", json={"settings": {"records_attendance": False}})
    assert (await _call(env, "POST", "/hr/payroll/calculate", json={"month": month})).json()["total"] == 3000
    assert (await _call(env, "POST", "/hr/payroll/period/submit", params={"month": month})).status_code == 200


async def _salary_expenses(env) -> list[tuple]:
    rows = await _sql(env, "SELECT description, date, amount, status FROM expenses WHERE tenant_id = :t AND payment_method = 'payroll' ORDER BY approved_at",
                      t=env["tenant_id"])
    return [(r.description, r.date, int(r.amount), r.status) for r in rows]


def _title(day: date) -> str:
    return f"مرتبات {AR_MONTHS[day.month - 1]} {day.year}"


@BOTH
async def test_salaries_approved_after_their_month_closed_are_an_expense_of_today(accounting):
    env, last, month = await _with_last_month(accounting)
    await _salaries(env, month)
    assert (await _call(env, "GET", "/hr/payroll/period", params={"month": month})).json()["month_closed"] is False
    await _close(env, month)
    closed = await _figures(env, *last)
    period = (await _call(env, "GET", "/hr/payroll/period", params={"month": month})).json()
    assert (period["month_closed"], period["expense_title"]) == (True, _title(last[0])), "said before he confirms"

    r = await _call(env, "POST", "/hr/payroll/period/approve", params={"month": month})
    assert r.status_code == 200, r.text
    assert await _salary_expenses(env) == [(_title(last[0]), clock.today(), 3000, "approved")]
    assert await _figures(env, *last) == closed
    assert (await _reports(env, clock.today(), clock.today()))["/reports/profit"]["total_expenses"] == "3000.00"

    # An expense of this month: opened again as any other, and approved once more.
    assert (await _call(env, "POST", "/hr/payroll/period/reopen", params={"month": month})).status_code == 200
    assert [e[3] for e in await _salary_expenses(env)] == ["cancelled"]
    assert await _figures(env, *last) == closed


@BOTH
async def test_salaries_in_a_closed_month_are_not_opened_again(accounting):
    env, last, month = await _with_last_month(accounting)
    await _salaries(env, month)
    assert (await _call(env, "POST", "/hr/payroll/period/approve", params={"month": month})).status_code == 200
    assert await _salary_expenses(env) == [(_title(last[0]), last[0], 3000, "approved")], "an open month's stay in it"
    await _close(env, month)
    closed = await _figures(env, *last)

    r = await _call(env, "POST", "/hr/payroll/period/reopen", params={"month": month})
    assert r.status_code == 400, r.text
    for said in (_title(last[0]), month, "مغلق", "الشهر الجاي", "مكافأة", "خصم"):
        assert said in r.json()["detail"], r.text
    assert await _figures(env, *last) == closed
    assert (await _call(env, "GET", "/hr/payroll/period", params={"month": month})).json()["status"] == "approved"

    await _call(env, "POST", f"/safes/{env['safe_id']}/deposit", json={"amount": 9000})
    r = await _call(env, "POST", "/hr/payroll/period/pay", params={"month": month}, json={"safe_id": str(env["safe_id"])})
    assert r.status_code == 200, "they are paid as approved"
    assert await _figures(env, *last) == closed


async def test_nothing_of_these_goes_through_while_this_month_is_closed():
    env, _, month = await _with_last_month(accounting=False)
    draft, tx = await _draft(env, clock.today()), await _moved(env, clock.today(), type="expense")
    await _salaries(env, month)
    await _close(env, clock.current_month())
    for method, path, kw in (("POST", f"/expenses/{draft}/approve", {"json": {"approved": True, "date_today": True}}),
                             ("DELETE", f"/shifts/transactions/{tx}", {}),
                             ("POST", "/hr/payroll/period/approve", {"params": {"month": month}}),
                             ("POST", "/hr/payroll/period/reopen", {"params": {"month": month}})):
        r = await _call(env, method, path, **kw)
        assert r.status_code == 400 and f"الشهر {clock.current_month()} مغلق" in r.json()["detail"], (path, r.text)
