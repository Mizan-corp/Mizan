"""What drawers were short of, and over by, in the profit report of a shop without a ledger (reporting/service.py): the net
is the one the ledger has, whatever is found out later and whatever the cashier's pay is charged for it."""
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest

from app.activities.general.modules.finance.services import safes
from app.activities.general.modules.pos import service as pos_service
from app.activities.general.modules.sales.services import sales as sales_service
from app.db.base import AsyncSessionLocal
from app.platform.tenancy import clock
from app.platform.tenancy.context import bind_tenant
from tests.shortage_steps import approved, decide, hired, lines, net
from tests.test_accounting_ledger import _sale
from tests.test_cancel_a_drawer_payment import BOTH, _owing, _paid, _shift
from tests.test_cash_with_a_person import _do, _held
from tests.test_payment_never_taken import _counted, _never
from tests.test_ready_finance import _sql, _ws, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_returns_in_a_closed_month import _call, _last_month
from tests.test_shift_shortage import _hr_on

LINE = "عجز الورديات"


async def _profit(env, day_from, day_to, who: str = "admin", **more) -> dict:
    r = await _call({**env, "h": {"admin": env["h"][who]}}, "GET", "/reports/profit", params={"from_date": str(day_from), "to_date": str(day_to), **more})
    assert r.status_code == 200, r.text
    assert r.json()["source"] == ("ledger" if env["books"] else "operations")
    return r.json()


async def _behind(env, day_from, day_to, **more) -> dict:
    r = await _call(env, "GET", "/reports/profit/shifts", params={"from_date": str(day_from), "to_date": str(day_to), **more})
    assert r.status_code == 200, r.text
    return r.json()


def _short(p: dict) -> D | None:
    """The shortage line: it is there once, under the same name with a ledger and without."""
    line = [e for e in p["expenses_detail"] if e["opens"] == "shift_shortage"]
    assert len(line) <= 1 and all((e["note"], e["note_en"]) == (LINE, "Shift shortages") for e in line)
    return D(line[0]["amount"]) if line else None


@contextmanager
def _on(moment):
    """The books post on this day: an entry's date can't be changed after."""
    with pytest.MonkeyPatch.context() as m:
        m.setattr(clock, "now", lambda: moment)
        yield


async def _close(env, shift, amount, who=None) -> None:
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        await pos_service.close_shift(s, shift, D(amount), None, None, who or env["cashier_id"])


@BOTH
async def test_a_shortage_charged_to_a_salary_and_corrected_a_month_later_is_the_same_on_every_line(accounting):
    """120 short and 70 of it off a salary of 4,000 in one month; in the next, 80 of it turns out to be a payment nobody took, so
    40 was short and 30 goes back."""
    env, customer = await _owing(accounting)
    env["books"], t = accounting, env["tenant_id"]
    if not accounting:
        await _hr_on(env)
    await hired(env, salary=4000)
    shift = await _shift(env)
    payment, _ = [await _paid(env, customer, amount=a) for a in ("80", "40")]
    first, last = _last_month()
    await _sql(env, "UPDATE hr_employees SET drawer_from = :d WHERE tenant_id = :t", d=first, t=t)
    noon = clock.day_start(first) + timedelta(hours=12)  # the shift, which the books start with, and then the salary
    with _on(noon):
        await _counted(env, shift, "0")
    await _sql(env, "UPDATE shifts SET started_at = :a, closed_at = :a WHERE tenant_id = :t AND id = :s", a=noon, t=t, s=shift)
    before, month = f"{first:%Y-%m}", clock.today().replace(day=1)
    await lines(env, before)
    await decide(env, shift, 70, 120, month=before)
    with _on(clock.day_start(last) + timedelta(hours=12)):
        await approved(env, before)
    p = await _profit(env, first, last)
    assert (D(p["net_profit"]), _short(p), D(p["total_expenses"]), D(p["other_income"]), p["gross_profit"]) == (-4050, 50, 4050, 0, "0.00")

    r = await _never(env, payment)
    assert r.status_code == 200, r.text
    today = clock.today()
    p = await _profit(env, month, today)
    assert D(p["net_profit"]) == 80 and _short(p) == -80, "a month with a correction and nothing else keeps the line, below zero"
    await lines(env)
    await approved(env)
    assert await net(env) == 4030
    p = await _profit(env, month, today)
    assert (D(p["net_profit"]), _short(p), D(p["total_expenses"]), D(p["other_income"])) == (-3950, -50, 3950, 0)
    behind = await _behind(env, month, today)
    assert {(x["kind"], x["value"], x["shift_id"]) for x in behind["items"]} == {("never_taken", "-80.00", str(shift)), ("salary", "30.00", None)}
    assert behind["total_value"] == "-50.00"


@BOTH
async def test_a_surplus_is_other_income_and_a_late_sale_takes_it_back_on_the_day_it_arrives(accounting):
    env = await _ws(accounting)
    env["books"], t, shift, today = accounting, env["tenant_id"], env["shift_id"], clock.today()
    yesterday, noon = today - timedelta(days=1), clock.day_start(today - timedelta(days=1)) + timedelta(hours=12)
    await _sql(env, "UPDATE shifts SET started_at = :a WHERE id = :s", a=noon - timedelta(hours=8), s=shift)
    with _on(noon):
        await _close(env, shift, 1150)
    await _sql(env, "UPDATE shifts SET closed_at = :a WHERE id = :s", a=noon, s=shift)
    p = await _profit(env, yesterday, yesterday)
    assert (p["other_income"], p["net_profit"], _short(p)) == ("150.00", "150.00", None) and (await _behind(env, yesterday, yesterday))["total"] == 0

    async with AsyncSessionLocal() as s:  # 200 in cash
        await bind_tenant(s, t)
        sale = await sales_service.create_sale(s, _sale(env, created_at=noon - timedelta(hours=1)), env["cashier_id"])
        invoice = sale.invoice_number
    p = await _profit(env, today, today)
    assert D(p["other_income"]) == -150 and _short(p) == 50
    assert (await _profit(env, yesterday, yesterday))["other_income"] == "150.00", "what it closed with stays on its day"
    [row] = (await _behind(env, today, today))["items"]
    assert (row["kind"], row["value"], row["ref"], bool(row["cashier"] and row["branch"])) == ("late_sale", "50.00", invoice, True)
    # In its own branch, and in no other.
    here, there = [await _profit(env, today, today, warehouse_id=str(w)) for w in (env["warehouse_id"], await _other(env))]
    assert (_short(here), D(here["other_income"]), _short(there), D(there["other_income"])) == (50, -150, None, 0)


async def _other(env) -> uuid.UUID:
    return (await _sql(env, "SELECT id FROM warehouses WHERE tenant_id = :t AND id <> :w", t=env["tenant_id"], w=env["warehouse_id"]))[0].id


@BOTH
async def test_a_shift_nobody_counted_is_short_on_the_day_it_is_counted(accounting):
    env = await _ws(accounting)
    env["books"], shift, today = accounting, env["shift_id"], clock.today()
    before = datetime.now(UTC) - timedelta(days=2)
    await _sql(env, "UPDATE shifts SET status = 'closed', started_at = :a, closed_at = :a, expected_balance = 1000 WHERE id = :s", a=before, s=shift)
    r = await _call(env, "POST", f"/shifts/{shift}/count", json={"closing_balance": "940"})
    assert r.status_code == 200, r.text
    p = await _profit(env, today, today)
    assert _short(p) == 60 and p["net_profit"] == "-60.00"
    assert [x["value"] for x in (await _behind(env, today, today))["items"]] == ["60.00"]


@BOTH
async def test_cash_somebody_never_got_is_short_on_the_day_the_owner_says_so(accounting):
    """100 written as with one person when the shift closed: 60 of it becomes a shortage and the rest goes in a safe."""
    env, shift, safe = await _held(accounting)
    env["books"], today = accounting, clock.today()
    p = await _profit(env, today, today)
    assert _short(p) is None and p["net_profit"] == "0.00"
    await _do(env, safes.settle_held, shift, env["users"]["cashier"], D(60), "shortage")
    await _do(env, safes.settle_held, shift, env["users"]["cashier"], D(40), "safe", safe_id=env["safe_id"])
    p = await _profit(env, today, today)
    assert _short(p) == 60 and p["net_profit"] == "-60.00"
    behind = await _behind(env, today, today)
    [[name]] = await _sql(env, "SELECT full_name FROM users WHERE id = :u", u=env["users"]["cashier"])
    assert [(x["kind"], x["value"], x["shift_id"], x["ref"]) for x in behind["items"]] == [("held", "60.00", shift, name)] and behind["total_value"] == "60.00"
    assert _short(await _profit(env, today, today, warehouse_id=str(await _other(env)))) is None


async def test_who_was_said_to_have_it_goes_by_the_name_they_have_now():
    env, shift, safe = await _held(False)
    env["books"], today = False, clock.today()
    await _do(env, safes.settle_held, shift, env["users"]["cashier"], D(60), "shortage")

    async def named():
        [x] = (await _behind(env, today, today))["items"]
        return x["ref"]
    await _sql(env, "UPDATE safes SET name = 'نادر' WHERE id = :s", s=uuid.UUID(safe))
    await _sql(env, "UPDATE users SET full_name = 'نادر سمير' WHERE id = :u", u=env["users"]["cashier"])
    assert await named() == "نادر سمير"
    await _sql(env, "UPDATE safes SET holder_id = NULL WHERE id = :s", s=uuid.UUID(safe))  # as when their account is deleted
    assert await named() == "نادر"
    await _sql(env, "UPDATE safes SET name = ' ' WHERE id = :s", s=uuid.UUID(safe))
    assert await named() is None


async def test_books_opened_midway_count_no_shift_twice():
    env = await _ws(False)
    env["books"], t, today = False, env["tenant_id"], clock.today()
    past = clock.day_start(today - timedelta(days=3)) + timedelta(hours=12)
    await _sql(env, "UPDATE shifts SET started_at = :a WHERE id = :s", a=past - timedelta(hours=8), s=env["shift_id"])
    await _close(env, env["shift_id"], 970)
    await _sql(env, "UPDATE shifts SET closed_at = :a WHERE id = :s", a=past, s=env["shift_id"])
    await _sql(env, "UPDATE tenants SET active_modules = active_modules || CAST('[\"accounting\"]' AS jsonb) WHERE id = :t", t=t)
    r = await _call(env, "POST", "/shifts/open", json={"warehouse_id": str(env["warehouse_id"]), "initial_amount": "500"})
    assert r.status_code in (200, 201), r.text
    await _close(env, uuid.UUID(r.json()["id"]), 490, env["users"]["admin"])
    whole, old = await _profit(env, today - timedelta(days=5), today), await _profit(env, today - timedelta(days=5), today - timedelta(days=1))
    new = await _profit({**env, "books": True}, today, today)
    assert (_short(old), _short(new), _short(whole)) == (30, 10, 40)
    assert D(old["net_profit"]) + D(new["net_profit"]) == D(whole["net_profit"]) == -40


async def test_who_may_open_the_shifts_behind_the_line():
    env = await _ws(False)
    day = {"from_date": str(clock.today()), "to_date": str(clock.today())}
    for who, ok in (("accountant", 200), ("doctor", 403), ("cashier", 403)):
        r = await _call({**env, "h": {"admin": env["h"][who]}}, "GET", "/reports/profit/shifts", params=day)
        assert r.status_code == ok, (who, r.text)
