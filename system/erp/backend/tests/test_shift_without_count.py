"""A shift left open for over 24 hours is closed by the nightly job, and nobody counted its drawer.

It was closed at its expected cash with a difference of zero, as if someone had counted it and found it right. Now
it has no counted figure and no difference until a manager enters the count (pos/uncounted.py)."""
import os
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from app.activities.general.modules.pos import models as pos
from app.db.base import AsyncSessionLocal
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from tests import test_accounting_ledger as books
from tests.test_late_sale_shift import _summary, _told
from tests.test_offline_sold_at import HOUR, _opened, _sell, cleanup_db_connections  # noqa: F401  (a fixture)
from tests.test_ready_sales_pos import _client, _env, _sql

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
D = Decimal


async def _night(tid):
    from app.platform.automation_worker.runner import auto_close_stale_shifts

    current_tenant_id.set(tid)
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, tid)
        out = await auto_close_stale_shifts(s)
    current_tenant_id.set(None)
    return out


async def test_it_has_no_count_until_a_manager_enters_one():
    env = await _env()
    now = datetime.now(UTC)
    await _opened(env, now - 30 * HOUR)
    cashier, manager = env["h"]["cashier"], env["h"]["manager"]
    async with _client() as c:
        async def row() -> dict:
            return next(s for s in (await c.get("/shifts", headers=manager)).json() if s["id"] == str(env["shift"]))

        async def left() -> str | None:
            return (await c.get("/shifts/last-drawer", params={"warehouse_id": str(env["wh"])}, headers=cashier)).json()["amount"]

        async def count(amount: str, h=manager):
            return await c.post(f"/shifts/{env['shift']}/count", json={"closing_balance": amount}, headers=h)

        assert (await count("1000")).status_code == 400  # still open
        # An older shift left 700: that isn't what the drawer holds after this one.
        await _sql(env, "INSERT INTO shifts (id, tenant_id, cashier_id, warehouse_id, status, initial_amount, next_day_drawer, started_at, closed_at) "
                        "SELECT gen_random_uuid(), tenant_id, cashier_id, warehouse_id, 'closed', 0, 700, started_at - interval '9 hours', "
                        "started_at - interval '1 hour' FROM shifts WHERE id = :s", s=env["shift"])
        assert (await _night(env["tid"]))["items_processed"] == 1
        s = await row()
        assert (s["status"], s["closing_balance"], s["difference"], s["next_day_drawer"]) == ("closed", None, None, None)
        assert D(s["expected_balance"]) == 1000 and await left() is None
        assert (await _sell(c, env, now - 20 * HOUR))["shift_id"] == str(env["shift"])  # late: only the expected cash changes
        s, z = await row(), await _summary(c, env)
        assert (D(s["expected_balance"]), s["closing_balance"], s["difference"]) == (1100, None, None)
        assert (z["variance"], z["closing_balance"], z["late_count"]) == (None, None, 1) and await _told(c, env, "manager") == []

        assert (await count("1090", cashier)).status_code == 403
        assert (await count("-1")).status_code == 422
        s = (await count("1090")).json()
        assert (D(s["closing_balance"]), D(s["expected_balance"]), D(s["difference"])) == (1090, 1100, -10) and await left() == "1090.00"
        z = await _summary(c, env)
        assert z["counted_at"] and z["counted_by_name"] and z["late_count"] == 0  # it was there when the count was entered
        assert (await count("1100")).status_code == 400  # once
        await _sell(c, env, now - 21 * HOUR)  # and one that arrives after the count corrects it like any other
        assert D((await _summary(c, env))["variance"]) == -110 and len(await _told(c, env, "manager")) == 1


async def test_two_counts_at_once_keep_one():
    import asyncio

    env = await _env()
    await _opened(env, datetime.now(UTC) - 30 * HOUR)
    await _night(env["tid"])
    async with _client() as c:
        done = await asyncio.gather(*(c.post(f"/shifts/{env['shift']}/count", json={"closing_balance": n}, headers=env["h"]["manager"])
                                      for n in ("900", "950")))
        assert sorted(r.status_code for r in done) == [200, 400]


async def test_the_ledger_and_pay_hear_of_a_difference_only_from_a_count():
    from app.activities.general.modules.pos.uncounted import enter_count
    from app.platform.auth.models.user import User
    from app.platform.automation_worker.runner import auto_close_stale_shifts
    from app.platform.permissions.access import load_acting
    from tests.test_accounting_postings_2 import _approver

    env = await books._env()
    await _approver(env)
    async with AsyncSessionLocal() as s:
        await s.execute(books.text("UPDATE shifts SET started_at = now() - interval '30 hours' WHERE id = :i"), {"i": env["shift_id"]})
        await s.execute(books.text("INSERT INTO hr_employees (name, monthly_salary, user_id) VALUES ('كاشير', 3000, :u)"), {"u": env["cashier_id"]})
        await s.execute(books.text("UPDATE users SET is_manager = true WHERE id = :u"), {"u": env["cashier_id"]})
        await s.commit()
    async with AsyncSessionLocal() as s:
        await auto_close_stale_shifts(s)
    entries = "SELECT count(*) FROM acc_entries WHERE source_type = 'shift' AND source_id = :i"
    async with AsyncSessionLocal() as s:
        assert await s.scalar(books.text(entries), {"i": env["shift_id"]}) == 0
    async with AsyncSessionLocal() as s:
        user = await s.get(User, env["cashier_id"])
        await load_acting(s, user)
        await enter_count(s, env["shift_id"], D("980"), user)
    assert (await books._balances())["cash_shortage"] == 20
    async with AsyncSessionLocal() as s:
        assert await s.scalar(books.text(entries), {"i": env["shift_id"]}) == 1
        assert await s.scalar(books.text("SELECT count(*) FROM hr_advances")) == 0


async def test_its_cash_is_said_until_the_count_and_stays_cash_in_the_books():
    from app.activities.general.modules.accounting.posting.common import drawer_account
    from app.activities.general.modules.pos.uncounted import enter_count, waiting
    from app.activities.general.modules.reporting.routes.admin_overview import company_overview
    from app.activities.general.modules.sales.services.sales import create_sale
    from app.platform.automation_worker.runner import auto_close_stale_shifts
    from app.platform.permissions.access import load_acting
    from app.platform.permissions.branches import Branches
    from tests.test_accounting_postings_2 import _approver

    env = await books._env()
    await _approver(env)

    async def now() -> tuple:
        """What is said to be waiting, what the overview has in the drawers, and what the books have there."""
        async with AsyncSessionLocal() as s:
            said = await waiting(s, Branches(None))
            overview = await company_overview(db=s, user=await books._user(s, env))
            drawer = await drawer_account(s, env["tenant_id"], env["warehouse_id"])
            booked = await s.scalar(books.text("SELECT COALESCE(SUM(debit - credit), 0) FROM acc_lines WHERE account_id = :a"), {"a": drawer})
            return said.count, said.total, D(overview["summary"]["total_cash_in_drawers"]), booked

    async with AsyncSessionLocal() as s:
        await create_sale(s, books._sale(env), env["cashier_id"])
        await s.execute(books.text("UPDATE shifts SET started_at = now() - interval '30 hours' WHERE id = :i"), {"i": env["shift_id"]})
        await s.commit()
    assert await now() == (0, 0, 1200, 200)  # it opened with 1000, which no entry has yet
    async with AsyncSessionLocal() as s:
        await auto_close_stale_shifts(s)
    assert await now() == (1, 1200, 0, 200)
    async with AsyncSessionLocal() as s:
        manager = await books._user(s, env)
        await load_acting(s, manager)
        await enter_count(s, env["shift_id"], D("1180"), manager)
    assert await now() == (0, 0, 0, 180)


async def test_what_the_next_shift_opened_with_is_said_once_and_each_branch_to_its_own():
    env = await _env()
    at = datetime.now(UTC)
    await _sql(env, "UPDATE shifts SET status = 'closed', expected_balance = initial_amount, started_at = :a, closed_at = :b WHERE id = ANY(:s)",
               a=at - 40 * HOUR, b=at - 10 * HOUR, s=[env["shift"], env["shift2"]])  # 1000 and 500
    await _sql(env, "INSERT INTO shifts (id, tenant_id, cashier_id, warehouse_id, status, initial_amount, expected_balance, started_at, closed_at) "
                    "VALUES (gen_random_uuid(), :t, :c, :w, 'closed', 70, 70, :a, :b)",
               t=env["tid"], c=env["cashier"], w=env["wh2"], a=at - 30 * HOUR, b=at - 5 * HOUR)

    async def said(who="manager", **asked) -> tuple:
        r = await c.get("/shifts/uncounted", params={k: str(v) for k, v in asked.items()}, headers=env["h"][who])
        assert r.status_code == 200, r.text
        r = r.json()
        return r["count"], D(r["total"]), r["oldest"] and r["oldest"]["cashier_name"]

    async def opens(who, amount):
        r = await c.post("/shifts/open", json={"warehouse_id": str(env["wh"]), "initial_amount": amount}, headers=env["h"][who])
        assert r.status_code == 200, r.text

    async with _client() as c:
        first = await said()
        assert first[:2] == (3, 1570) and first[2] in ("cashier", "cashier2")
        assert await said(warehouse_id=env["wh2"]) == (1, 70, "cashier")
        await opens("cashier2", "500")  # the same money, counted again by whoever opened on it
        assert await said() == (2, 1070, "cashier")
        await opens("cashier", "300")  # and nobody has said yet where the other 700 are
        assert await said() == (2, 770, "cashier")
        await _sql(env, "UPDATE users SET all_branches = false WHERE id = :u", u=env["manager"])
        await _sql(env, "INSERT INTO user_warehouses (user_id, warehouse_id) VALUES (:u, :w)", u=env["manager"], w=env["wh2"])
        assert await said() == (1, 70, "cashier")
        r = await c.get("/shifts/uncounted", params={"warehouse_id": str(env["wh"])}, headers=env["h"]["manager"])
        assert r.status_code == 403, r.text


async def test_the_migration_takes_back_only_what_the_job_made_up():
    env = await _env()
    mark = "إغلاق آلي بواسطة محرك الأتمتة (Z-Report Auto Cutover) — مبيعات: 0 ج.م (0 فاتورة)"
    #        its note            closed by a person  counted  difference
    shifts = {"job": (mark, False, 500, 0), "typed": (mark, True, 500, 0), "person": ("أُغلقت بعد العدّ", True, 500, 0),
              "unmarked": ("", False, 500, 0), "short": ("", False, 480, -20)}
    ids = {}
    for name, (note, person, counted, difference) in shifts.items():
        ids[name] = (await _sql(env, "INSERT INTO shifts (id, tenant_id, cashier_id, warehouse_id, status, initial_amount, closing_balance, "
                                     "expected_balance, difference, next_day_drawer, notes, closed_by, closed_at) SELECT gen_random_uuid(), "
                                     "tenant_id, cashier_id, warehouse_id, 'closed', 0, :c, 500, :d, :c, :n, CASE WHEN :p THEN cashier_id END, "
                                     "now() FROM shifts WHERE id = :s RETURNING id", c=counted, d=difference, n=note, p=person, s=env["shift"]))[0].id
    await _sql(env, "UPDATE shifts SET initial_amount = 500 WHERE id = :s", s=env["shift"])  # the next one, opened on the made-up 500
    file = Path(pos.__file__).parent / "migrations" / "20261228_02_closed_without_count.sql"
    update = file.read_text(encoding="utf-8").split("ON DELETE SET NULL;")[1]
    for _ in range(2):  # running it again changes nothing
        async with AsyncSessionLocal() as s:  # as migrations run: in no workspace
            await s.execute(books.text(update))
            await s.commit()
    now = {r.id: r for r in await _sql(env, "SELECT * FROM shifts")}
    job = now[ids["job"]]
    assert (job.closing_balance, job.difference, job.next_day_drawer, job.expected_balance) == (None, None, None, 500)
    assert job.notes.startswith(mark) and job.notes.count("كأنه معدود: 500.00 ج.م") == 1
    for name in ("typed", "person", "unmarked", "short"):
        note, _, counted, difference = shifts[name]
        assert (now[ids[name]].closing_balance, now[ids[name]].difference, now[ids[name]].notes) == (counted, difference, note), name
    assert now[env["shift"]].initial_amount == 500
    (row,) = await _sql(env, "SELECT entity_id, details, user_name FROM audit_log WHERE action_type = 'count_taken_back'")
    assert row.entity_id == ids["job"] and '"closing_balance": "500.00"' in row.details and row.user_name == "Mizan"
