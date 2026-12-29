"""An expense of a closed month is never cancelled: it would leave that month's profit, cash flow and expenses. Money that
came back is income of today. With this month closed too, no expense is cancelled. The same with the books and without them."""
import uuid
from datetime import date

import pytest

from app.platform.tenancy import clock
from tests.test_ready_finance import _sql, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_returns_in_a_closed_month import _call, _close, _last_month, _reports, _shop, _sold


async def _paid(env, on: date) -> str:
    """An expense of 50 of that day, paid from the safe."""
    r = await _call(env, "POST", "/expenses", json={
        "warehouse_id": str(env["warehouse_id"]), "amount": 50, "description": "صيانة التكييف", "date": on.isoformat(),
        "payment_method": "safe", "safe_id": str(env["safe_id"])})
    assert r.status_code == 201, r.text
    expense = r.json()["id"]
    r = await _call(env, "POST", f"/expenses/{expense}/approve", json={"approved": True})
    assert r.status_code == 200, r.text
    return expense


async def _figures(env, day_from: date, day_to: date) -> dict:
    r = await _call(env, "GET", "/expenses/summary", params={"date_from": day_from.isoformat(), "date_to": day_to.isoformat()})
    assert r.status_code == 200, r.text
    return {**await _reports(env, day_from, day_to), "/expenses/summary": r.json()}


async def _kept(env) -> tuple:
    """What a refused cancellation must leave as it was."""
    t = env["tenant_id"]
    return (await _sql(env, "SELECT id, status, cancelled_at FROM expenses WHERE tenant_id = :t ORDER BY id", t=t),
            await _sql(env, "SELECT balance FROM safes WHERE tenant_id = :t ORDER BY id", t=t),
            await _sql(env, "SELECT count(*) FROM safe_transactions WHERE tenant_id = :t", t=t))


@pytest.mark.parametrize("accounting", [True, False])
async def test_a_closed_months_expense_is_not_cancelled(accounting):
    env = await _shop(accounting)
    await _sold(env, before=True)
    last = _last_month()
    month, expense = last[0].strftime("%Y-%m"), await _paid(env, last[1])
    await _close(env, month)
    closed, kept = await _figures(env, *last), await _kept(env)
    assert closed["/reports/profit"]["total_expenses"] == "50.00"

    r = await _call(env, "POST", f"/expenses/{expense}/cancel", json={"reason": "اتسجل غلط"})
    assert r.status_code == 400, r.text
    for said in ("صيانة التكييف", month, "مغلق", "إيراد"):
        assert said in r.json()["detail"], r.text
    assert (await _figures(env, *last), await _kept(env)) == (closed, kept)

    this_month = await _paid(env, clock.today())
    r = await _call(env, "POST", f"/expenses/{this_month}/cancel", json={})
    assert r.status_code == 200 and r.json()["status"] == "cancelled", "this month's is cancelled as before"


@pytest.mark.parametrize("accounting", [True, False])
async def test_its_money_that_came_back_is_income_of_today(accounting):
    """What the refusal says to do instead."""
    env = await _shop(accounting)
    await _sold(env, before=True)
    last = _last_month()
    await _paid(env, last[1])
    await _close(env, last[0].strftime("%Y-%m"))
    closed = await _figures(env, *last)
    admin = "SELECT s.id FROM shifts s WHERE s.tenant_id = :t AND s.status = 'open' ORDER BY s.started_at DESC LIMIT 1"
    shift = (await _sql(env, admin, t=env["tenant_id"]))[0].id
    r = await _call(env, "POST", f"/shifts/{shift}/transactions", json={
        "type": "deposit", "amount": 50, "note": "رجوع مصروف التكييف", "payment_method": "cash", "income": True})
    assert r.status_code == 200, r.text
    assert await _figures(env, *last) == closed
    assert (await _reports(env, clock.today(), clock.today()))["/reports/profit"]["other_income"] == "50.00"


@pytest.mark.parametrize("accounting", [True, False])
async def test_no_expense_is_cancelled_while_this_month_is_closed(accounting):
    env = await _shop(accounting)
    expense = await _paid(env, clock.today())
    await _close(env, clock.current_month())
    kept = await _kept(env)
    r = await _call(env, "POST", f"/expenses/{expense}/cancel", json={})
    assert r.status_code == 400 and f"الشهر {clock.current_month()} مغلق" in r.json()["detail"], r.text
    assert await _kept(env) == kept


async def test_what_can_never_be_cancelled_keeps_its_own_reason():
    """A closed month doesn't hide why: a draft is deleted instead, a cancelled one is already cancelled."""
    env = await _shop(accounting=False)
    last = _last_month()
    gone = await _paid(env, last[1])
    assert (await _call(env, "POST", f"/expenses/{gone}/cancel", json={})).status_code == 200
    await _close(env, last[0].strftime("%Y-%m"))
    assert (await _call(env, "POST", f"/expenses/{gone}/cancel", json={})).status_code == 409
    assert (await _call(env, "POST", f"/expenses/{uuid.uuid4()}/cancel", json={})).status_code == 404
