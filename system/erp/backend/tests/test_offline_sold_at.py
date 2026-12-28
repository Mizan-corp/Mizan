"""A sale made without a connection keeps the time it was made (sales/services/sold_at.py).

It used to be dated when it was sent: an outage across midnight put yesterday's money in today's report, and
sales made at 8:11 were listed at 10:20 (28 Dec 2026). The till's time is taken only where it can be true."""
import os
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.activities.general.modules.pos.offline import within
from app.activities.general.modules.sales.services import sold_at
from app.db.base import AsyncSessionLocal
from app.platform.tenancy.clock import day_start, today
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from tests.test_ready_sales_pos import _body, _client, _env, _sql

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
D = Decimal
HOUR = timedelta(hours=1)


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


def _time(value) -> datetime:
    return value if isinstance(value, datetime) else datetime.fromisoformat(value.replace("Z", "+00:00"))


async def _opened(env, at: datetime, shift="shift"):
    await _sql(env, "UPDATE shifts SET started_at = :a WHERE id = :s", a=at, s=env[shift])


async def _sell(c, env, at: datetime | None, **kw) -> dict:
    body = _body(env, **{"local_id": str(uuid.uuid4()), "shift_id": str(env["shift"]), **kw})
    r = await c.post("/sales", json={**body, **({"created_at": at.isoformat()} if at else {})}, headers=env["h"]["cashier"])
    assert r.status_code == 200, r.text
    return r.json()


async def test_an_outage_across_midnight_leaves_yesterdays_money_in_yesterday():
    env = await _env()
    midnight = day_start(today()).astimezone(UTC)
    night = midnight - timedelta(minutes=20)
    await _opened(env, night - 8 * HOUR)
    async with _client() as c:
        key = str(uuid.uuid4())
        cash = {"method": "cash", "amount": "60"}
        sale = await _sell(c, env, night, local_id=key, payments=[cash, {"method": "wallet", "amount": "40", "wallet_id": str(env["wallet"])}])
        assert _time(sale["created_at"]) == night and _time(sale["received_at"]) > midnight
        # Every row made with it says the same: the stock too, for a count made in between.
        for table, ref in (("sale_payments", "sale_id"), ("drawer_transactions", "ref_id"), ("wallet_transactions", "ref_id"), ("stock_movements", "ref_id")):
            times = {r.created_at for r in await _sql(env, f"SELECT created_at FROM {table} WHERE {ref} = :i", i=uuid.UUID(sale["id"]))}
            assert times == {night}, table
        online = await _sell(c, env, None)
        assert _time(online["created_at"]) > midnight
        for day in (today() - timedelta(days=1), today()):
            report = (await c.get("/reports/sales/daily", params={"target_date": day.isoformat()}, headers=env["h"]["manager"])).json()
            assert (report["invoice_count"], D(report["total_sales"])) == (1, D("100")), day
        # Sent again after a lost answer: the same sale, at the same time.
        again = await _sell(c, env, datetime.now(UTC), local_id=key)
        assert (again["id"], again["created_at"]) == (sale["id"], sale["created_at"])


async def test_a_time_that_cannot_be_true_is_not_taken_and_the_sale_still_is():
    env = await _env()
    now = datetime.now(UTC)
    await _opened(env, now - 5 * HOUR)
    async with _client() as c:
        for why, at in (("in the future", now + 2 * HOUR), ("before its shift opened", now - 6 * HOUR), ("too old", now - timedelta(days=8)),
                        ("just now, by the server's own clock", now - timedelta(seconds=20))):
            sale = await _sell(c, env, at)
            assert _time(sale["created_at"]) >= now, why
            assert _time(sale["received_at"]) - _time(sale["created_at"]) < timedelta(seconds=30), why
        assert _time((await _sell(c, env, now - 3 * HOUR))["created_at"]) == now - 3 * HOUR
        # Without a time zone it is no moment at all.
        r = await c.post("/sales", json={**_body(env), "created_at": "2026-12-28T10:00:00"}, headers=env["h"]["cashier"])
        assert r.status_code == 422


def test_a_clock_a_little_off_is_moved_to_the_limit_it_crossed():
    opened, now = datetime(2026, 12, 28, 9, tzinfo=UTC), datetime(2026, 12, 28, 21, tzinfo=UTC)
    minute = timedelta(minutes=1)
    for claimed, taken in ((opened + minute, opened + minute), (opened - 4 * minute, opened), (opened - 6 * minute, None),
                           (now - 2 * minute, now - 2 * minute), (now - minute, None), (now + minute, None), (None, None)):
        assert within(claimed, opened, now) == taken
    assert within(now - timedelta(days=6), None, now) == now - timedelta(days=6)
    assert within(now - timedelta(days=8), None, now) is None


async def test_a_sale_of_a_closed_month_is_dated_when_it_arrives():
    env = await _env()
    now, sold = datetime(2027, 1, 2, 8, tzinfo=UTC), datetime(2026, 12, 31, 20, tzinfo=UTC)
    for status, taken in (("open", sold), ("closed", None)):
        await _sql(env, "INSERT INTO accounting_periods (id, tenant_id, month, status) VALUES (gen_random_uuid(), :t, '2026-12', :s) "
                        "ON CONFLICT (tenant_id, month) DO UPDATE SET status = :s", t=env["tid"], s=status)
        current_tenant_id.set(env["tid"])
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, env["tid"])
            assert await sold_at.sold_time(s, sold, None, now) == taken, status
        current_tenant_id.set(None)


async def test_its_shift_closed_since_the_open_one_takes_it_and_the_closed_count_stays():
    env = await _env()
    now = datetime.now(UTC)
    await _opened(env, now - 9 * HOUR)
    async with _client() as c:
        h = env["h"]["cashier"]
        await c.post(f"/shifts/{env['shift']}/close", json={"closing_balance": "1100"}, headers=h)
        before = (await c.get(f"/shifts/{env['shift']}/summary", headers=h)).json()
        new = (await c.post("/shifts/open", json={"warehouse_id": str(env["wh"]), "initial_amount": "0"}, headers=h)).json()
        sale = await _sell(c, env, now - 2 * HOUR)  # it still names the shift it was made in
        assert (_time(sale["created_at"]), sale["shift_id"]) == (now - 2 * HOUR, new["id"])
        assert (await c.get(f"/shifts/{env['shift']}/summary", headers=h)).json() == before
        assert D((await c.get(f"/shifts/{new['id']}/summary", headers=h)).json()["expected_balance"]) == D("100")


async def test_a_shift_opened_without_a_connection_starts_when_it_was_opened():
    env = await _env()
    now = datetime.now(UTC)
    async with _client() as c:
        h, where = env["h"]["cashier"], {"warehouse_id": str(env["wh2"]), "initial_amount": "0"}

        async def opened(at: datetime) -> dict:
            r = await c.post("/shifts/open", json={**where, "opened_at": at.isoformat()}, headers=h)
            assert r.status_code == 200, r.text
            return r.json()

        first = await opened(now - 10 * HOUR)
        assert _time(first["started_at"]) == now - 10 * HOUR
        await _sql(env, "UPDATE products SET stock_status = 'untracked' WHERE id = :p", p=env["product"])
        # The till didn't know its shift's id yet.
        sale = await _sell(c, env, now - 9 * HOUR, shift_id=None, warehouse_id=where["warehouse_id"])
        assert (_time(sale["created_at"]), sale["shift_id"]) == (now - 9 * HOUR, first["id"])
        assert (await c.post(f"/shifts/{first['id']}/close", json={"closing_balance": "100"}, headers=h)).status_code == 200
        await _sql(env, "UPDATE shifts SET closed_at = :a WHERE id = :s", a=now - 4 * HOUR, s=first["id"])
        # Before the last one there closed, or in the future: opened when it arrived.
        second = await opened(now - 6 * HOUR)
        assert _time(second["started_at"]) >= now
        assert (await c.post(f"/shifts/{second['id']}/close", json={"closing_balance": "0"}, headers=h)).status_code == 200
        assert _time((await opened(now + 3 * HOUR))["started_at"]) < now + timedelta(minutes=5)


async def test_the_ledger_enters_it_on_the_day_it_was_made():
    from tests import test_accounting_ledger as books

    env = await books._env()
    made = datetime.now(UTC) - timedelta(days=1)
    async with AsyncSessionLocal() as s:
        await s.execute(books.text("UPDATE shifts SET started_at = :a WHERE id = :i"), {"a": made - HOUR, "i": env["shift_id"]})
        await s.commit()
    async with AsyncSessionLocal() as s:
        sale = await books.sales_service.create_sale(s, books._sale(env, created_at=made), env["cashier_id"])
        on = (await s.execute(books.text("SELECT date FROM acc_entries WHERE source_id = :i"), {"i": sale.id})).scalar_one()
    assert on == today() - timedelta(days=1)


async def test_in_a_closed_month_it_is_entered_when_it_arrives_and_its_notes_keep_the_time(monkeypatch):
    from tests import test_accounting_ledger as books

    env = await books._env()
    made, note = datetime.now(UTC) - 2 * HOUR, "بيع دون اتصال 30 نوفمبر، 8:11 م"
    monkeypatch.setattr(sold_at, "local_date", lambda at: today().replace(day=1) - timedelta(days=1))  # sold last month
    async with AsyncSessionLocal() as s:
        await s.execute(books.text("UPDATE shifts SET started_at = :a WHERE id = :i"), {"a": made - HOUR, "i": env["shift_id"]})
        await s.execute(books.text("INSERT INTO accounting_periods (id, tenant_id, month, status) SELECT gen_random_uuid(), tenant_id, :m, 'closed' FROM shifts WHERE id = :i"),
                        {"m": f"{sold_at.local_date(made):%Y-%m}", "i": env["shift_id"]})
        await s.commit()
    async with AsyncSessionLocal() as s:
        sale = await books.sales_service.create_sale(s, books._sale(env, created_at=made, notes=note), env["cashier_id"])
        on = (await s.execute(books.text("SELECT date FROM acc_entries WHERE source_id = :i"), {"i": sale.id})).scalar_one()
    assert (sale.created_at, sale.notes, on) == (sale.received_at, note, today()) and sale.received_at - made > HOUR
