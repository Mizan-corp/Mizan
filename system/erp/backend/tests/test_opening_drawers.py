"""The cash in the drawers when the books open: a shift that is open has it, and so has one that closed and left it there. Only open
shifts were counted, so the books of a shop that opened them after closing time began without it. What was taken out at a closing and
written in no safe is asked about, and nothing is counted for it."""
import random
import uuid
from collections import Counter
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from app.activities.general.modules.accounting.services import drawers
from app.activities.general.modules.pos.left_in_drawer import next_finds
from app.platform.tenancy import clock
from tests.shortage_steps import call
from tests.test_books_gap import _books, _catch_up, _missing, _on
from tests.test_opening_advances import _books_on, _opened
from tests.test_ready_finance import _client, _sql, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_returns_in_a_closed_month import _shop


async def _shift(env, who: str = "admin") -> str:
    return str((await _sql(env, "SELECT id FROM shifts WHERE tenant_id = :t AND cashier_id = :u AND status = 'open'", t=env["tenant_id"], u=env["users"][who]))[0].id)


async def _open(env, amount, who: str = "admin", branch: str = "warehouse_id") -> str:
    await call(env, "POST", "/shifts/open", who, json={"warehouse_id": str(env[branch]), "initial_amount": str(amount)})
    return await _shift(env, who)


async def _close(env, shift: str, counted, left=None, who: str = "admin") -> None:
    await call(env, "POST", f"/shifts/{shift}/close", who, json={"closing_balance": str(counted), **({} if left is None else {"next_day_drawer": str(left)})})


async def _put(env, shift: str, amount, who: str = "admin") -> None:
    await call(env, "POST", f"/shifts/{shift}/transactions", who, json={"type": "deposit", "amount": str(amount), "note": "فكة"})


def _manager(env) -> dict:
    return {"manager_id": str(env["users"]["admin"]), "manager_password": "Pass12345!"}


async def _start() -> tuple[dict, str]:
    """A shop whose only open shift is the admin's, with 100 in its drawer."""
    env = await _shop(False)
    await _sql(env, "DELETE FROM shifts WHERE tenant_id = :t AND cashier_id IS DISTINCT FROM :u", t=env["tenant_id"], u=env["users"]["admin"])
    shift = await _shift(env)
    await _put(env, shift, 100)
    return env, shift


async def _seen(env) -> dict:
    return await call(env, "GET", "/accounting/opening/preview", "accountant", params={"date": str(clock.today())})


def _cash(seen: dict) -> dict:
    """branch → the cash the opening entry has for its drawers."""
    return {x["warehouse_id"]: D(str(x["debit"])) - D(str(x["credit"])) for x in seen["lines"] if x["section"] == "drawers"}


async def _in_books(env) -> D:
    return (await _sql(env, """SELECT COALESCE(SUM(l.debit - l.credit), 0) AS n FROM acc_lines l JOIN acc_money_accounts m ON m.account_id = l.account_id
                                WHERE l.tenant_id = :t AND m.kind = 'drawer'""", t=env["tenant_id"]))[0].n


async def test_what_a_closed_shift_left_is_counted_and_the_next_shift_brings_it_to_nothing():
    env, shift = await _start()
    await _close(env, shift, 100)
    await _books_on(env)
    seen = await _seen(env)
    assert _cash(seen) == {str(env["warehouse_id"]): 100} and seen["taken_out"] is None
    await _opened(env)
    shift = await _open(env, 100)
    await _put(env, shift, 50)
    await call(env, "POST", f"/shifts/{shift}/revenue-delivery", json={"amount": "150", "safe_id": str(env["safe_id"]), **_manager(env)})
    await _close(env, shift, 0)
    assert await _in_books(env) == 0, "the 100 went below zero when it was delivered"


async def test_the_next_shift_opened_on_it_counts_the_same_money_once():
    env, shift = await _start()
    await _close(env, shift, 100)
    shift = await _open(env, 100)
    await _put(env, shift, 30)
    await _books_on(env)
    assert _cash(await _seen(env)) == {str(env["warehouse_id"]): 130}


async def test_another_cashier_and_another_branch_have_drawers_of_their_own():
    env, shift = await _start()
    other = await _open(env, 40, "boss", "warehouse2_id")
    await _close(env, shift, 100)
    await _close(env, other, 40, who="boss")
    await _open(env, 25, "boss")  # opened in the first branch, with less: what was left there is what they found
    await _books_on(env)
    assert _cash(await _seen(env)) == {str(env["warehouse_id"]): 25, str(env["warehouse2_id"]): 40}


async def test_a_shift_nobody_counted_has_what_its_drawer_should_hold():
    """The count, when it comes, posts only the difference."""
    env, shift = await _start()
    await _sql(env, "UPDATE shifts SET status = 'closed', closed_at = now(), closing_balance = NULL, next_day_drawer = NULL WHERE id = :s", s=uuid.UUID(shift))
    await _books_on(env)
    assert _cash(await _opened(env)) == {str(env["warehouse_id"]): 100}
    await call(env, "POST", f"/shifts/{shift}/count", json={"closing_balance": "90"})
    assert await _in_books(env) == 90


async def _uncounted(env, shift: str) -> None:
    """The nightly job closed it: it has what it should hold, and no count."""
    await _sql(env, "UPDATE shifts SET status = 'closed', closed_at = now(), closing_balance = NULL, next_day_drawer = NULL, "
                    "expected_balance = :n WHERE id = :s", s=uuid.UUID(shift), n=D(str((await call(env, "GET", f"/shifts/{shift}/summary"))["expected_balance"])))


async def _count(env, shift: str, counted) -> None:
    await call(env, "POST", f"/shifts/{shift}/count", json={"closing_balance": str(counted)})


@pytest.mark.parametrize("next_opened", ["100", "337.45", "400"])
@pytest.mark.parametrize("counted", ["100", "337.45", "350"])
async def test_a_drawer_nobody_counted_that_the_next_shift_opened_on_is_taken_off_once(counted, next_opened):
    """Its count posts the difference from all it should hold, so the books have to have all of it: what the next shift opened with,
    and the rest. They end as those of a shop whose books were open all along."""
    late, always = await _start(), await _start()
    await _books_on(always[0])
    await _opened(always[0])
    for env, shift in (late, always):
        await _put(env, shift, "237.45")
        await _uncounted(env, shift)
        await _put(env, await _open(env, next_opened), 5)
    env, shift = late
    await _books_on(env)
    waits = D("337.45") - D(next_opened)
    assert _cash(await _opened(env)) == {str(env["warehouse_id"]): D(next_opened) + 5 + waits}
    assert D(str((await call(env, "GET", "/shifts/uncounted"))["total"])) == max(waits, 0), "as the home page says it"
    await _count(env, shift, counted)
    await _count(*always, counted)
    in_the_drawer = D(next_opened) + 5
    assert await _in_books(env) == await _in_books(always[0]) == in_the_drawer + D(counted) - D(next_opened)


async def test_several_uncounted_in_a_row_and_a_hand_over_between_them():
    env, first = await _start()
    await _uncounted(env, first)  # 100
    second = await _open(env, 60, "boss")
    await _put(env, second, 20, "boss")
    await call(env, "POST", f"/shifts/{second}/transfer", "boss", json={"to_user_id": str(env["users"]["admin"]), "amount": "80"})
    third = await _shift(env)
    await _uncounted(env, third)  # 80
    fourth = await _open(env, 30, "boss")
    await _books_on(env)
    assert _cash(await _opened(env)) == {str(env["warehouse_id"]): 40 + 50 + 30}
    await _count(env, first, 60)
    await _count(env, third, 30)
    assert await _in_books(env) == 30
    await _close(env, fourth, 30, who="boss")
    assert await _in_books(env) == 30


async def test_two_drawers_in_a_branch_and_one_was_not_counted():
    env, mine = await _start()
    theirs = await _open(env, 40, "boss")
    await _uncounted(env, mine)
    await _close(env, theirs, 40, who="boss")
    await _open(env, 25)
    await _books_on(env)
    assert _cash(await _seen(env)) == {str(env["warehouse_id"]): 75 + 25 + 40}
    await _open(env, 40, "boss")
    assert _cash(await _opened(env)) == {str(env["warehouse_id"]): 75 + 25 + 40}
    await _count(env, mine, 25)
    assert await _in_books(env) == 25 + 40


@pytest.mark.parametrize("counted", ["while it is off", "before the missing days are posted", "after them"])
@pytest.mark.parametrize("opened", ["before that drawer closed", "after the next shift opened on it"])
async def test_accounting_off_and_on_again_around_such_a_drawer(opened, counted):
    """The days it was off are posted later, so the books end as those of a shop that never turned it off."""
    kept, off = await _start(), await _start()

    async def closed_and_opened(env, shift):
        await _uncounted(env, shift)
        await _open(env, 100)

    async def both(step, *more):
        for env, shift in (kept, off):
            await step(env, shift, *more)

    await both(_put, "237.45")
    if opened.startswith("after"):
        await both(closed_and_opened)
    for env, _shift_ in (kept, off):
        await _books_on(env)
        await _opened(env)
    await _on(off[0], False)
    if opened.startswith("before"):
        await both(closed_and_opened)
    for env, _shift_ in (kept, off):
        await _put(env, await _shift(env), 5)
    if counted.startswith("while"):
        await both(_count, 100)
    await _on(off[0], True)
    if counted.startswith("before"):
        await both(_count, 100)
    await _catch_up(off[0])
    if counted.startswith("after"):
        await both(_count, 100)
    assert await _missing(off[0]) == Counter()
    assert await _books(off[0]) == await _books(kept[0])
    assert await _in_books(off[0]) == 105


async def test_one_nobody_counted_is_found_however_many_shifts_ago():
    env, shift = await _start()
    await _uncounted(env, shift)
    await _sql(env, "UPDATE shifts SET started_at = now() - interval '90 days', closed_at = now() - interval '89 days' WHERE id = :s", s=uuid.UUID(shift))
    await _sql(env, """INSERT INTO shifts (id, tenant_id, cashier_id, warehouse_id, status, initial_amount, closing_balance, next_day_drawer, started_at, closed_at)
                       SELECT gen_random_uuid(), :t, :u, :w, 'closed', 10, 15, 10, now() - n * interval '1 day', now() - n * interval '1 day' + interval '8 hours'
                         FROM generate_series(1, 70) n""", t=env["tenant_id"], u=env["users"]["admin"], w=env["warehouse_id"])
    await _books_on(env)
    seen = await _seen(env)
    assert _cash(seen) == _cash(await _opened(env)) == {str(env["warehouse_id"]): 90 + 10}
    assert seen["taken_out"]["count"] == drawers.FOLLOWED, "the last shifts only, as in a shop that counted them all"
    await _count(env, shift, 10)
    assert await _in_books(env) == 10


async def test_what_was_taken_out_at_a_closing_is_asked_about_and_not_counted():
    env, shift = await _start()
    await _close(env, shift, 100, 30)
    await _books_on(env)
    seen = await _seen(env)
    assert _cash(seen) == {str(env["warehouse_id"]): 30}
    out = seen["taken_out"]
    assert (out["count"], out["total"], [(r["shift_id"], r["amount"], r["received"]) for r in out["rows"]]) == (1, 70.0, [(shift, 70.0, False)])
    assert out["rows"][0]["who"] == "admin" and out["rows"][0]["branch"]


@pytest.mark.parametrize("opened, asked", [(100, None), (60, 40)])
async def test_what_the_next_shift_opened_with_is_not_asked_about(opened, asked):
    """The cashier wrote that nothing was left, and the money was still in the drawer."""
    env, shift = await _start()
    await _close(env, shift, 100, 0)
    await _open(env, opened)
    await _books_on(env)
    seen = await _seen(env)
    assert _cash(seen) == {str(env["warehouse_id"]): opened}
    assert (seen["taken_out"] and seen["taken_out"]["total"]) == asked


@pytest.mark.parametrize("safes", [1, 2])
async def test_a_manager_who_took_it_put_it_in_the_only_safe_and_else_is_asked(safes):
    env, shift = await _start()
    if safes == 2:
        await _sql(env, "INSERT INTO safes (id, tenant_id, name, balance, is_active) VALUES (gen_random_uuid(), :t, 'خزنة البيت', 0, true)", t=env["tenant_id"])
    await call(env, "POST", f"/shifts/{shift}/close-with-manager", json={"closing_balance": "100", "next_day_drawer": "10", **_manager(env)})
    await _books_on(env)
    seen = await _seen(env)
    assert _cash(seen) == {str(env["warehouse_id"]): 10}
    if safes == 1:
        assert seen["taken_out"] is None, "it is in the safe, and counted there"
    else:
        assert [(r["amount"], r["received"]) for r in seen["taken_out"]["rows"]] == [(90.0, True)]


async def test_what_was_delivered_before_the_closing_does_not_answer_for_it():
    """60 went to the safe in the middle of the shift. What left the drawer at its closing is another 30."""
    env, shift = await _start()
    await call(env, "POST", f"/shifts/{shift}/revenue-delivery", json={"amount": "60", "safe_id": str(env["safe_id"]), **_manager(env)})
    await _close(env, shift, 40, 10)
    await _books_on(env)
    seen = await _seen(env)
    assert _cash(seen) == {str(env["warehouse_id"]): 10}
    assert [r["amount"] for r in seen["taken_out"]["rows"]] == [30.0]


async def test_only_the_last_of_them_are_listed():
    env, shift = await _start()
    await _close(env, shift, 100, 0)
    await _sql(env, """INSERT INTO shifts (id, tenant_id, warehouse_id, status, initial_amount, closing_balance, next_day_drawer, started_at, closed_at)
                       SELECT gen_random_uuid(), :t, :w, 'closed', 0, 5, 0, now() - n * interval '1 day', now() - n * interval '1 day' + interval '8 hours'
                         FROM generate_series(1, 30) n""", t=env["tenant_id"], w=env["warehouse_id"])
    await _books_on(env)
    out = (await _seen(env))["taken_out"]
    assert (out["count"], out["total"], len(out["rows"]), out["rows"][0]["amount"]) == (31, 250.0, drawers.LISTED, 100.0)


def test_the_rule_is_the_counters_own():
    """accounting can't import the counter's module (docs/MODULE_STANDARD.md), so the rule is here twice: over many histories of a
    branch, what is still in its drawers is what the counter would offer, one cashier after another, until nothing is left."""
    pick, start = random.Random(7), datetime(2026, 12, 1, tzinfo=UTC)
    people = [uuid.uuid4() for _ in range(3)]
    for _history in range(400):
        shifts, at = [], start
        for _ in range(pick.randint(1, 12)):
            at += timedelta(hours=pick.randint(0, 3))
            busy = [s for s in shifts if s.closed_at is None]
            if busy and pick.random() < 0.5:
                s = pick.choice(busy)
                s.closed_at, s.next_day_drawer = at, pick.choice([None, D(0), D(10), D(20)])
            else:
                shifts.append(SimpleNamespace(id=len(shifts), cashier_id=pick.choice(people), started_at=at, closed_at=None, next_day_drawer=None,
                                              initial_amount=pick.choice([D(0), D(10), D(20)])))
        mine = {s.id for s in drawers.followed(shifts)[0]}
        theirs = {found.id for who in people if (found := next_finds(shifts, who))}
        assert theirs <= mine and bool(theirs) == bool(mine), _history
        assert len(mine) == max(0, len([s for s in shifts if s.closed_at]) - _taken(shifts)), _history


def _taken(shifts: list) -> int:
    """How many openings found a drawer an earlier closing had left."""
    waiting = taken = 0
    for _at, opens in sorted([(s.started_at, 1) for s in shifts] + [(s.closed_at, 0) for s in shifts if s.closed_at]):
        if not opens:
            waiting += 1
        elif waiting:
            waiting, taken = waiting - 1, taken + 1
    return taken
