"""When something was counted, on a phone whose clock can't be trusted (#798). A sale after a count comes off it and a
sale before it doesn't, so a count placed at the wrong time is a wrong stock, and nobody was told."""
import asyncio
import time
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest

from tests.test_c_stock_pur import cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_product_counting import _add, _client, _count, _known, _sell, _shop, _sql
from tests.test_stocktake_approval import _approve, _decide, _line, _open, _post

TWO_HOURS = timedelta(hours=2)


class Phone:
    """`wrong`: how far its clock is ahead. `hears` is any answer of the server: its time, and this clock's then."""

    def __init__(self, wrong=timedelta(0)):
        self.wrong, self.page, self.heard, self.waiting = wrong, time.monotonic(), None, []

    def clock(self) -> datetime:
        return datetime.now(UTC) + self.wrong

    def hears(self):
        self.heard = {"heard_at": datetime.now(UTC).isoformat(), "heard_by": self.clock().isoformat()}

    def counts(self, product, qty, ago=timedelta(0)):
        entry = {"id": str(uuid.uuid4()), "product_id": str(product), "op": "set", "qty": str(qty), "counted_at": (self.clock() - ago).isoformat()}
        self.waiting.append((entry | (self.heard or {}), time.monotonic()))

    async def later(self):
        """More than a request takes: the server can't tell a sale in the same moment."""
        await asyncio.sleep(2)

    def reloads(self):
        """What it kept is still there; how long ago it was isn't."""
        self.waiting = [(e, None) for e, _ in self.waiting]

    async def sends(self, c, env, st):
        await _post(c, env, f"/{st}/entries", {"sent_at": self.clock().isoformat(), "entries": [
            e | ({} if at is None else {"age": time.monotonic() - at}) for e, at in self.waiting]}, "storekeeper")


async def _twenty(env, c) -> tuple[str, str]:
    pid = await _add(env, c, "ماوس")
    await _count(env, c, {pid: 20})
    return pid, await _open(c, env)


async def _ends_at(env, c, st, pid, on_hand):
    x = await _line(c, env, st, pid)
    assert (x["ask"], D(x["difference"]), D(x["on_hand"])) == (None, D(0), D(on_hand))
    await _approve(c, env, st)
    assert await _known(env, pid) == D(on_hand)


@pytest.mark.parametrize("wrong", [timedelta(0), TWO_HOURS, -TWO_HOURS])
@pytest.mark.parametrize("put_right", [False, True])
async def test_a_sale_after_the_count_comes_off_it_whatever_the_clock_says(wrong, put_right):
    """Users & Audit's replay: 20 counted, one sold, the clock put right, then sent. It ended at 20 with +1."""
    env = await _shop()
    async with _client() as c:
        pid, st = await _twenty(env, c)
        phone = Phone(wrong)
        phone.hears()
        phone.counts(pid, 20)
        await phone.later()
        await _sell(env, c, pid)
        if put_right:
            phone.wrong = timedelta(0)
        await phone.sends(c, env, st)
        await _ends_at(env, c, st, pid, 19)


@pytest.mark.parametrize("wrong", [TWO_HOURS, -TWO_HOURS])
async def test_a_sale_before_the_count_isnt_taken_off_it_again(wrong):
    env = await _shop()
    async with _client() as c:
        pid, st = await _twenty(env, c)
        phone = Phone(wrong)
        await _sell(env, c, pid)
        await phone.later()
        phone.hears()
        phone.counts(pid, 19)
        phone.wrong = timedelta(0)
        await phone.sends(c, env, st)
        await _ends_at(env, c, st, pid, 19)


async def test_a_phone_that_slept_is_believed_when_its_clock_never_changed():
    """The page's own timer stands still in a sleeping phone: ten minutes ago looks like none."""
    env = await _shop()
    async with _client() as c:
        pid, st = await _twenty(env, c)
        await _sell(env, c, pid)
        for table, column, ago in (("stocktakes", "started_at", 30), ("warehouse_product_status", "counted_at", 40), ("warehouse_product_status", "known_since", 40)):
            await _sql(env, f"UPDATE {table} SET {column} = now() - make_interval(mins => {ago}) WHERE tenant_id = :t", t=env["tenant_id"])
        await _sql(env, "UPDATE stock_movements SET created_at = now() - make_interval(mins => CASE WHEN movement_type::text = 'sale' THEN 5 ELSE 40 END) WHERE tenant_id = :t", t=env["tenant_id"])
        phone = Phone(TWO_HOURS)
        phone.hears()
        phone.counts(pid, 20, ago=timedelta(minutes=10))
        await phone.sends(c, env, st)
        await _ends_at(env, c, st, pid, 19)


@pytest.mark.parametrize("wrong", [TWO_HOURS, -TWO_HOURS])
@pytest.mark.parametrize("sold", [True, False])
async def test_after_a_reload_a_changed_clock_is_asked_about_only_if_something_moved(wrong, sold):
    env = await _shop()
    async with _client() as c:
        pid, st = await _twenty(env, c)
        phone = Phone(wrong)
        phone.hears()
        phone.counts(pid, 20)
        if sold:
            await _sell(env, c, pid)
        phone.reloads()
        phone.wrong = timedelta(0)
        await phone.sends(c, env, st)
        if not sold:
            return await _ends_at(env, c, st, pid, 20)
        x = await _line(c, env, st, pid)
        assert (x["status"], x["ask"]) == ("look", "sold_while_counting")
        await _decide(c, env, st, {pid: "keep"})
        assert (await _line(c, env, st, pid))["status"] != "look"


async def test_what_was_counted_in_order_stays_in_order_after_a_changed_clock():
    """A typed number replaces the scans before it, so their order is the count."""
    env = await _shop()
    async with _client() as c:
        pid, st = await _twenty(env, c)
        phone = Phone(TWO_HOURS)
        phone.hears()
        phone.counts(pid, 7)
        phone.wrong = timedelta(0)
        phone.counts(pid, 20)  # by its clock, two hours before the first
        phone.reloads()
        await phone.sends(c, env, st)
        assert D((await _line(c, env, st, pid))["counted"]) == D(20)


async def test_a_page_that_says_neither_is_taken_as_before():
    env = await _shop()
    async with _client() as c:
        pid, st = await _twenty(env, c)
        phone = Phone(TWO_HOURS)
        phone.counts(pid, 20)
        phone.reloads()
        await phone.later()
        await _sell(env, c, pid)
        await phone.sends(c, env, st)
        await _ends_at(env, c, st, pid, 19)
