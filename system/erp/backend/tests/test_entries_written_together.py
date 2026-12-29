"""Many entries made first and written together (posting.holding, posting.write).

Every entry of a workspace takes its number from one row, and holds it to the commit: a transaction that posts a whole
day one entry at a time would keep the till waiting all along. These keep what one entry alone always had: numbers with
no gap and no repeat, none taken by an entry that fails, and a closed month that refuses.
"""
import asyncio
import os
import uuid
from datetime import timedelta
from decimal import Decimal as D

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.activities.general.modules.accounting.services import chart, posting
from app.activities.general.modules.sales.services import sales
from app.core.exceptions import BusinessError
from app.db.base import AsyncSessionLocal
from app.platform.tenancy import clock
from app.platform.tenancy.context import bind_tenant
from tests.test_accounting_ledger import _env, _sale, cleanup_db_connections  # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


async def _post(s, env: dict, source: uuid.UUID | None = None, on=None, role: str = "other_income"):
    t = env["tenant_id"]
    owed, other = [(await chart.account_by_role(s, t, r)).id for r in ("receivables", role)]
    return await posting.post(s, t, "test_paper", source or uuid.uuid4(), "confirm", on or clock.today(),
                              [posting.dr(owed, 10), posting.cr(other, 10)])


async def _session(env: dict):
    s = AsyncSessionLocal()
    await bind_tenant(s, env["tenant_id"])
    return s


async def _sell(env: dict) -> None:
    async with AsyncSessionLocal() as s:
        await sales.create_sale(s, _sale(env, qty="1"), env["cashier_id"])


async def _together(env: dict, many: int) -> list[str]:
    async with await _session(env) as s:
        with posting.holding(posting.Held()) as held:
            made = [await _post(s, env) for _ in range(many)]
        await posting.write(s, env["tenant_id"], held)
        numbers = [e.number for e in made]
        await s.commit()
    return numbers


async def _numbers(env: dict) -> list[int]:
    async with await _session(env) as s:
        rows = await s.execute(text("SELECT number FROM acc_entries WHERE tenant_id = :t ORDER BY number"), {"t": env["tenant_id"]})
        return [int(n.removeprefix("JE-")) for n in rows.scalars()]


async def test_two_sales_and_a_whole_day_at_once_leave_no_gap_and_repeat_no_number():
    env = await _env()
    days = []
    for _ in range(4):
        *_, day = await asyncio.gather(_sell(env), _sell(env), _together(env, 25))
        days.append([int(n.removeprefix("JE-")) for n in day])
    assert all(day == list(range(day[0], day[0] + 25)) for day in days)  # its own run of numbers, in the order made
    numbers = await _numbers(env)
    assert numbers == list(range(1, len(numbers) + 1)) and len(numbers) == 4 * 27


async def test_what_fails_takes_no_number():
    env = await _env()
    await _sell(env)
    before = await _numbers(env)
    async with await _session(env) as s:
        await s.execute(text("UPDATE acc_accounts SET active = false WHERE tenant_id = :t AND role = 'delivery_income'"), {"t": env["tenant_id"]})
        await s.commit()

    async with await _session(env) as s:  # one alone
        with pytest.raises(BusinessError):
            await _post(s, env, role="delivery_income")
        await s.commit()
    async with await _session(env) as s:  # one among others: none of them is written
        with pytest.raises(BusinessError), posting.holding(posting.Held()):
            await _post(s, env)
            await _post(s, env, role="delivery_income")
        await s.commit()
    assert await _numbers(env) == before

    async with await _session(env) as s:  # refused by the database itself, after the numbers were taken
        twice = uuid.uuid4()
        with posting.holding(posting.Held()) as held:
            await _post(s, env)
            await _post(s, env, twice)
        async with await _session(env) as other:
            await _post(other, env, twice)
            await other.commit()
        with pytest.raises(IntegrityError):
            await posting.write(s, env["tenant_id"], held)
        await s.rollback()
    await _sell(env)
    assert await _numbers(env) == list(range(1, len(before) + 3))


async def test_a_closed_month_refuses_an_entry_made_to_be_written_later():
    env = await _env()
    old = clock.today().replace(day=1) - timedelta(days=1)
    async with await _session(env) as s:
        await s.execute(text("INSERT INTO accounting_periods (id, tenant_id, month, status) VALUES (gen_random_uuid(), :t, :m, 'closed')"),
                        {"t": env["tenant_id"], "m": f"{old:%Y-%m}"})
        await s.commit()
    async with await _session(env) as s:
        with posting.holding(posting.Held()) as held:
            with pytest.raises(BusinessError, match="مغلقة"):
                await _post(s, env, on=old)
            await _post(s, env)
        assert [e.date for e, _ in held.entries.values()] == [clock.today()]
        with pytest.raises(BusinessError, match="مغلقة"):
            await _post(s, env, on=old)


async def test_the_till_can_take_a_number_until_the_day_is_written():
    env = await _env()
    await _sell(env)
    free = text("SELECT last_value FROM doc_counters WHERE tenant_id = :t AND doc_type = 'JE' FOR UPDATE NOWAIT")
    async with await _session(env) as s, await _session(env) as till:
        with posting.holding(posting.Held()) as held:
            for _ in range(3):
                await _post(s, env)
                assert await till.scalar(free, {"t": env["tenant_id"]}) == 1
                await till.rollback()
        await posting.write(s, env["tenant_id"], held)
        await s.commit()
    assert await _numbers(env) == [1, 2, 3, 4]


async def test_made_twice_is_one_entry_and_it_can_be_reversed_before_it_is_written():
    env = await _env()
    t, source, old = env["tenant_id"], uuid.uuid4(), uuid.uuid4()
    async with await _session(env) as s:
        await _post(s, env, old)
        await s.commit()
    async with await _session(env) as s:
        with posting.holding(posting.Held()) as held:
            entry = await _post(s, env, source)
            assert await _post(s, env, source) is entry
            for done in (source, old):  # made just now, and one that is in the books already
                await posting.reverse_source(s, t, "test_paper", done, "confirm")
                await posting.reverse_source(s, t, "test_paper", done, "confirm")
        assert len(held.entries) == 3
        await posting.write(s, t, held)
        await s.commit()
        rows = (await s.execute(text("""
            SELECT e.number, e.event, r.number, SUM(CASE WHEN a.role = 'receivables' THEN l.debit - l.credit ELSE 0 END) FROM acc_entries e
            JOIN acc_lines l ON l.entry_id = e.id JOIN acc_accounts a ON a.id = l.account_id LEFT JOIN acc_entries r ON r.id = e.reverses_id
            WHERE e.tenant_id = :t GROUP BY 1, 2, 3 ORDER BY 1"""), {"t": t})).all()
    assert [tuple(r) for r in rows] == [("JE-000001", "confirm", None, D("10.00")), ("JE-000002", "confirm", None, D("10.00")),
                                        ("JE-000003", "reverse", "JE-000002", D("-10.00")), ("JE-000004", "reverse", "JE-000001", D("-10.00"))]


async def test_nothing_held_writes_nothing():
    env = await _env()
    async with await _session(env) as s:
        await posting.write(s, env["tenant_id"], posting.Held())
        await s.commit()
    assert await _numbers(env) == []
