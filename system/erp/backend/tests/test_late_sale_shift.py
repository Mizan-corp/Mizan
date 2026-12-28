"""A sale made without a connection whose shift closed before it was sent (sales/services/checks.sale_shift).

It went into the cashier's next shift: the closed one stayed over by its cash, and the next one was short by it.
Now it goes on the shift it was made in, and that shift's difference is worked out again (pos/recount.py)."""
import asyncio
import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.db.base import AsyncSessionLocal
from app.platform.tenancy.clock import local_date
from tests import test_accounting_ledger as books
from tests.test_offline_sold_at import HOUR, _opened, _sell, _time, cleanup_db_connections  # noqa: F401  (a fixture)
from tests.test_plan_end import _ends, _synced
from tests.test_ready_sales_pos import _body, _client, _env, _sql
from tests.test_till_offline import _offer, _offline_sale, _sync

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
D = Decimal


async def _summary(c, env, shift=None) -> dict:
    return (await c.get(f"/shifts/{shift or env['shift']}/summary", headers=env["h"]["cashier"])).json()


async def test_it_goes_on_the_shift_it_was_made_in_and_the_surplus_goes():
    env = await _env()
    now = datetime.now(UTC)
    await _opened(env, now - 9 * HOUR)
    async with _client() as c:
        h, wallet = env["h"]["cashier"], {"method": "wallet", "amount": "100", "wallet_id": str(env["wallet"])}
        # The drawer held 1000 and the cash of two sales the server hadn't heard of.
        closed = (await c.post(f"/shifts/{env['shift']}/close", json={"closing_balance": "1200"}, headers=h)).json()
        assert D(str(closed["difference"])) == 200
        sale = await _sell(c, env, now - 2 * HOUR)  # no shift is open now: it needs none
        assert (_time(sale["created_at"]), sale["shift_id"]) == (now - 2 * HOUR, str(env["shift"]))
        new = (await c.post("/shifts/open", json={"warehouse_id": str(env["wh"]), "initial_amount": "0"}, headers=h)).json()
        for kw in ({}, {"payments": [wallet]}):
            assert (await _sell(c, env, now - HOUR, **kw))["shift_id"] == str(env["shift"])
        old, cur = await _summary(c, env), await _summary(c, env, new["id"])
        assert (D(old["expected_balance"]), D(old["closing_balance"]), D(old["variance"])) == (1200, 1200, 0)
        assert (old["late_count"], D(old["late_cash"])) == (3, 200) and (cur["late_count"], D(cur["expected_balance"])) == (0, 0)
        row = next(s for s in (await c.get("/shifts", headers=env["h"]["manager"])).json() if s["id"] == str(env["shift"]))
        assert (D(row["expected_balance"]), D(row["difference"])) == (1200, 0)


async def test_made_a_moment_before_the_shift_was_closed():
    env = await _env()
    now = datetime.now(UTC)
    await _opened(env, now - 9 * HOUR)
    async with _client() as c:
        await c.post(f"/shifts/{env['shift']}/close", json={"closing_balance": "1100"}, headers=env["h"]["cashier"])
        assert (await _sell(c, env, now - timedelta(seconds=5)))["shift_id"] == str(env["shift"])
        assert D((await _summary(c, env))["variance"]) == 0


async def test_made_after_the_shift_was_closed_elsewhere_its_cash_was_not_counted():
    env = await _env()
    now = datetime.now(UTC)
    await _opened(env, now - 9 * HOUR)
    async with _client() as c:
        h = env["h"]["cashier"]
        await c.post(f"/shifts/{env['shift']}/close", json={"closing_balance": "1000"}, headers=h)
        await _sql(env, "UPDATE shifts SET closed_at = :a WHERE id = :s", a=now - 3 * HOUR, s=env["shift"])
        body = {**_body(env), "shift_id": str(env["shift"]), "created_at": (now - 2 * HOUR).isoformat()}
        assert (await c.post("/sales", json=body, headers=h)).status_code == 400  # it waits for a shift
        new = (await c.post("/shifts/open", json={"warehouse_id": str(env["wh"]), "initial_amount": "0"}, headers=h)).json()
        assert (await _sell(c, env, now - 2 * HOUR))["shift_id"] == new["id"]
        old = await _summary(c, env)
        assert (D(old["variance"]), old["late_count"]) == (0, 0)


@pytest.mark.parametrize("another_open", [False, True])
async def test_a_till_away_for_longer_than_a_week(another_open):
    """The sale is too old to be dated by the till, and still belongs to the drawer its cash was counted in."""
    env = await _env()
    now, day = datetime.now(UTC), 24 * HOUR
    await _opened(env, now - 9 * day - 5 * HOUR)
    async with _client() as c:
        h = env["h"]["cashier"]
        await c.post(f"/shifts/{env['shift']}/close", json={"closing_balance": "1100"}, headers=h)
        await _sql(env, "UPDATE shifts SET closed_at = :a WHERE id = :s", a=now - 9 * day, s=env["shift"])
        if another_open:
            new = (await c.post("/shifts/open", json={"warehouse_id": str(env["wh"]), "initial_amount": "0"}, headers=h)).json()
        sale = await _sell(c, env, now - 9 * day - HOUR)
        assert sale["shift_id"] == str(env["shift"]) and now - _time(sale["created_at"]) < HOUR
        old = await _summary(c, env)
        assert (D(old["variance"]), old["late_count"]) == (0, 1)
        if another_open:
            assert D((await _summary(c, env, new["id"]))["expected_balance"]) == 0


async def test_a_shift_nobody_counted_stays_without_a_difference():
    from app.platform.automation_worker.runner import auto_close_stale_shifts

    env = await _env()
    now = datetime.now(UTC)
    await _opened(env, now - 30 * HOUR)
    from app.platform.tenancy.context import bind_tenant, current_tenant_id
    current_tenant_id.set(env["tid"])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tid"])
        await auto_close_stale_shifts(s)
    current_tenant_id.set(None)
    async with _client() as c:
        assert (await _sell(c, env, now - 20 * HOUR))["shift_id"] == str(env["shift"])
        old = await _summary(c, env)
        assert (D(old["expected_balance"]), D(old["closing_balance"]), D(old["variance"])) == (1100, 1100, 0)


async def test_two_at_once_are_both_counted():
    env = await _env()
    now = datetime.now(UTC)
    await _opened(env, now - 9 * HOUR)
    async with _client() as c:
        await c.post(f"/shifts/{env['shift']}/close", json={"closing_balance": "1400"}, headers=env["h"]["cashier"])
        await asyncio.gather(*(_sell(c, env, now - timedelta(minutes=60 + i)) for i in range(4)))
        old = await _summary(c, env)
        assert (D(old["variance"]), old["late_count"]) == (0, 4)


DAY = timedelta(days=1)


@pytest.mark.parametrize("ended,made,closed,another_open", [
    (HOUR, 2 * HOUR, HOUR / 2, False), (HOUR, 2 * HOUR, HOUR / 2, True), (6 * DAY, 6 * DAY + HOUR, 6 * DAY - HOUR, False),
], ids=["no shift open", "another shift open", "six days later"])
async def test_made_before_the_plan_ended_in_a_shift_closed_after_it(ended, made, closed, another_open):
    """The sale passes the plan's end by its signed offer (pos/offline.saved_at), and still goes on its own shift."""
    env = await _env()
    now = datetime.now(UTC)
    await _opened(env, now - made - 5 * HOUR)
    async with _client() as c:
        h = env["h"]["cashier"]
        offer = _offer(await _sync(c, env))
        await _ends(env, ended)
        shut = (await c.post(f"/shifts/{env['shift']}/close", json={"closing_balance": "1100"}, headers=h)).json()
        assert D(str(shut["variance"])) == 100
        await _sql(env, "UPDATE shifts SET closed_at = :a WHERE id = :s", a=now - closed, s=env["shift"])
        if another_open:
            other = (await c.post("/shifts/open", json={"warehouse_id": str(env["wh"]), "initial_amount": "0"}, headers=h)).json()["id"]
        body = {**_offline_sale(env, _synced(env, offer, made + HOUR), shift_id=str(env["shift"])),
                "created_at": (now - made).isoformat(), "saved_seconds_ago": int(made.total_seconds())}
        r = await c.post("/sales", json=body, headers=h)
        assert r.status_code == 200 and r.json()["shift_id"] == str(env["shift"]), r.text
        assert D((await _summary(c, env))["variance"]) == 0
        if another_open:
            assert D((await _summary(c, env, other))["expected_balance"]) == 0


async def _told(c, env, who: str) -> list[dict]:
    rows = (await c.get("/notifications", headers=env["h"][who])).json()
    return [n for n in (rows["items"] if isinstance(rows, dict) else rows) if n["type"] == "shift_alert"]


async def test_whoever_closed_it_and_the_managers_get_one_notice():
    env = await _env()
    now = datetime.now(UTC)
    await _opened(env, now - 9 * HOUR)
    async with _client() as c:
        await c.post(f"/shifts/{env['shift']}/close", json={"closing_balance": "1200"}, headers=env["h"]["cashier"])
        assert await _told(c, env, "manager") == []
        first, second = [(await _sell(c, env, now - n * HOUR))["invoice_number"] for n in (3, 2)]
        for who in ("cashier", "manager"):
            (one,) = await _told(c, env, who)  # two invoices, one notice
            assert "زيادة 200.00 ج.م، وأصبح مطابق" in one["body"] and first in one["body"] and second in one["body"]
            assert "200.00 EGP over and is now none" in one["body_en"] and "للتسوية" not in one["body"]
        await c.post(f"/notifications/{one['id']}/read", headers=env["h"]["manager"])
        third = (await _sell(c, env, now - HOUR))["invoice_number"]
        new = next(n for n in await _told(c, env, "manager") if n["id"] != one["id"])  # the one that was read stays as it was
        assert "مطابق، وأصبح عجز 100.00 ج.م" in new["body"] and third in new["body"] and first not in new["body"]


@pytest.mark.parametrize("status", ["approved", "paid"])
async def test_a_month_whose_pay_is_closed_is_left_to_settle(status):
    env, made = await _over_with_a_manager()
    async with AsyncSessionLocal() as s:
        await s.execute(books.text("INSERT INTO hr_payroll_periods (month, status) VALUES (:m, :s)"),
                        {"m": f"{local_date(datetime.now(UTC)):%Y-%m}", "s": status})
        await s.commit()
    async with AsyncSessionLocal() as s:
        await books.sales_service.create_sale(s, books._sale(env, created_at=made), env["cashier_id"])
    assert (await books._balances())["cash_shortage"] == 50  # the books follow the drawer all the same
    async with AsyncSessionLocal() as s:
        pay = (await s.execute(books.text("SELECT record_type, amount FROM hr_advances"))).all()
        assert [(r.record_type, D(str(r.amount))) for r in pay] == [("مكافأة", 150)]
        assert await s.scalar(books.text("SELECT pay_to_settle FROM shifts WHERE id = :i"), {"i": env["shift_id"]}) == -200
        body = await s.scalar(books.text("SELECT body FROM notifications WHERE type = 'shift_alert' AND user_id = :u"), {"u": env["cashier_id"]})
    assert "وعلى الكاشير 200.00 ج.م للتسوية" in body


async def _over_with_a_manager():
    """A shift closed 150 over with a manager, which puts that on the cashier's pay; and a time before the closing."""
    from tests.test_accounting_postings_2 import _approver

    env = await books._env()
    await _approver(env)
    made = datetime.now(UTC) - 2 * HOUR
    async with AsyncSessionLocal() as s:
        await s.execute(books.text("UPDATE shifts SET started_at = :a WHERE id = :i"), {"a": made - HOUR, "i": env["shift_id"]})
        await s.execute(books.text("UPDATE users SET is_manager = true WHERE id = :u"), {"u": env["cashier_id"]})
        await s.execute(books.text("INSERT INTO hr_employees (name, monthly_salary, user_id) VALUES ('كاشير', 3000, :u)"), {"u": env["cashier_id"]})
        await s.commit()
    async with AsyncSessionLocal() as s:  # 150 over, with a manager: it goes on the cashier's pay
        await books.pos_service.close_shift_with_manager(s, env["shift_id"], SimpleNamespace(
            manager_id=env["cashier_id"], manager_password="Pass123!", closing_balance=D("1150"), next_day_drawer=None, notes=None), env["cashier_id"])
    return env, made


async def test_the_ledger_and_the_cashiers_pay_take_back_the_same_amount():
    env, made = await _over_with_a_manager()
    assert (await books._balances())["cash_surplus"] == -150
    for surplus, shortage in ((0, 50), (0, 250)):  # each sale is 200
        async with AsyncSessionLocal() as s:
            await books.sales_service.create_sale(s, books._sale(env, created_at=made), env["cashier_id"])
        bal = await books._balances()
        assert (bal.get("cash_surplus", 0), bal.get("cash_shortage", 0)) == (-surplus, shortage)
        assert bal["درج كاشير — فرع وسط البلد"] == 150  # what was counted, over the 1000 it opened with
    async with AsyncSessionLocal() as s:
        pay = (await s.execute(books.text("SELECT record_type, amount FROM hr_advances ORDER BY amount, record_type"))).all()
    assert [(r.record_type, D(str(r.amount))) for r in pay] == [("مكافأة", 150), ("خصم", 200), ("خصم", 200)]
    from tests.test_accounting_postings_2 import _approver

    env = await books._env()
    await _approver(env)
    made = datetime.now(UTC) - 2 * HOUR
    async with AsyncSessionLocal() as s:
        await s.execute(books.text("UPDATE shifts SET started_at = :a WHERE id = :i"), {"a": made - HOUR, "i": env["shift_id"]})
        await s.execute(books.text("UPDATE users SET is_manager = true WHERE id = :u"), {"u": env["cashier_id"]})
        await s.execute(books.text("INSERT INTO hr_employees (name, monthly_salary, user_id) VALUES ('كاشير', 3000, :u)"), {"u": env["cashier_id"]})
        await s.commit()
    async with AsyncSessionLocal() as s:  # 150 over, with a manager: it goes on the cashier's pay
        await books.pos_service.close_shift_with_manager(s, env["shift_id"], SimpleNamespace(
            manager_id=env["cashier_id"], manager_password="Pass123!", closing_balance=D("1150"), next_day_drawer=None, notes=None), env["cashier_id"])
    assert (await books._balances())["cash_surplus"] == -150
    for surplus, shortage in ((0, 50), (0, 250)):  # each sale is 200
        async with AsyncSessionLocal() as s:
            await books.sales_service.create_sale(s, books._sale(env, created_at=made), env["cashier_id"])
        bal = await books._balances()
        assert (bal.get("cash_surplus", 0), bal.get("cash_shortage", 0)) == (-surplus, shortage)
        assert bal["درج كاشير — فرع وسط البلد"] == 150  # what was counted, over the 1000 it opened with
    async with AsyncSessionLocal() as s:
        pay = (await s.execute(books.text("SELECT record_type, amount FROM hr_advances ORDER BY amount, record_type"))).all()
    assert [(r.record_type, D(str(r.amount))) for r in pay] == [("مكافأة", 150), ("خصم", 200), ("خصم", 200)]


async def test_whoever_closes_it_is_told_when_its_till_was_last_heard_from():
    env = await _env()
    h, seen = env["h"]["cashier"], datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=11)
    async with _client() as c:
        assert (await _summary(c, env))["till_away_since"] is None  # no till has sold on it
        await c.get("/pos/offline", params={"warehouse_id": str(env["wh"])}, headers=h)
        assert (await _summary(c, env))["till_away_since"] is None  # heard from just now
        await _sql(env, "UPDATE shifts SET till_seen_at = till_seen_at - interval '11 minutes' WHERE id = :s", s=env["shift"])
        assert abs(_time((await _summary(c, env))["till_away_since"]) - seen) < timedelta(seconds=30)
        await c.get("/pos/offline", params={"warehouse_id": str(env["wh"])}, headers=env["h"]["manager"])
        assert (await _summary(c, env))["till_away_since"]  # someone else's till isn't this one
        await c.post(f"/shifts/{env['shift']}/close", json={"closing_balance": "1000"}, headers=h)
        assert (await _summary(c, env))["till_away_since"] is None
