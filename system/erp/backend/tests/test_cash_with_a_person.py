"""Cash that somebody took from a drawer when its shift closed, by name: it is the shop's, with them, until it is put in a safe, spent, or
taken by the owner. Each of these is one step, and the safes' balances and the books say the same after it."""
import asyncio
import uuid
from decimal import Decimal as D

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.activities.general.modules.finance.services import safes
from app.activities.general.modules.pos.models import Shift
from app.db.base import AsyncSessionLocal
from app.platform.auth.models.user import User
from app.platform.tenancy import clock
from app.platform.tenancy.context import APP_ROLE, bind_tenant
from tests.test_ready_finance import _client, _sql, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_returns_in_a_closed_month import _shop


async def call(env, method: str, path: str, who: str = "admin", status: int = 200, **kw):
    async with _client() as c:
        r = await c.request(method, path, headers=env["h"][who], **kw)
    assert r.status_code == status, r.text
    return r.json() if r.content else None


async def _do(env, fn, shift: str, *args, **kw):
    """As the till calls it: with the shift, and whoever is closing it or settling it."""
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        out = await fn(s, await s.get(Shift, uuid.UUID(shift)), *args, user=await s.get(User, env["users"]["admin"]), **kw)
        await s.commit()
    return out


async def _closed(env, counted=100) -> str:
    """A shift that closed with this much counted, and nothing left in the drawer."""
    shift = str((await _sql(env, "SELECT id FROM shifts WHERE tenant_id = :t AND cashier_id = :u AND status = 'open'", t=env["tenant_id"], u=env["users"]["admin"]))[0].id)
    await call(env, "POST", f"/shifts/{shift}/transactions", json={"type": "deposit", "amount": str(counted), "note": "فكة"})
    await call(env, "POST", f"/shifts/{shift}/close", json={"closing_balance": str(counted), "next_day_drawer": "0"})
    return shift


async def _held(accounting: bool = True, amount=100, who: str = "cashier") -> tuple[dict, str, str]:
    """(the shop, the shift, the safe of who took its cash)"""
    env = await _shop(accounting)
    shift = await _closed(env)
    out = await _do(env, safes.hold, shift, D(amount), env["users"][who])
    return env, shift, str(out["safe_id"])


async def _has(env, safe) -> D:
    return (await _sql(env, "SELECT balance FROM safes WHERE id = :s", s=uuid.UUID(str(safe))))[0][0]


async def _books(env, *, safe=None, drawer: bool = False, role: str | None = None) -> D:
    where, ref = (("m.kind = 'safe' AND m.ref_id = :r", uuid.UUID(str(safe))) if safe else ("m.kind = 'drawer' AND m.ref_id = :r", env["warehouse_id"]) if drawer
                  else ("a.role = :r", role))
    return (await _sql(env, f"""SELECT COALESCE(SUM(l.debit - l.credit), 0) FROM acc_lines l JOIN acc_accounts a ON a.id = l.account_id
                                 LEFT JOIN acc_money_accounts m ON m.account_id = a.id WHERE l.tenant_id = :t AND {where}""", t=env["tenant_id"], r=ref))[0][0]


async def _open_the_books(env) -> dict:
    return await call(env, "POST", "/accounting/opening", "accountant", 201, json={"date": str(clock.today())})


async def _books_on(env) -> None:
    await _sql(env, "UPDATE tenants SET active_modules = active_modules || CAST('[\"accounting\"]' AS jsonb) WHERE id = :t", t=env["tenant_id"])


async def test_whoever_took_it_holds_it_and_it_is_no_expense_and_no_loss():
    env, _shift, person = await _held()
    assert (await _has(env, person), await _books(env, safe=person), await _books(env, drawer=True)) == (100, 100, 0)
    assert [await _books(env, role=r) for r in ("cash_shortage", "other_expenses")] == [0, 0]
    [account] = await _sql(env, "SELECT a.name, p.role FROM acc_accounts a JOIN acc_money_accounts m ON m.account_id = a.id JOIN acc_accounts p ON p.id = a.parent_id "
                                "WHERE m.ref_id = :r", r=uuid.UUID(person))
    [user] = await _sql(env, "SELECT full_name FROM users WHERE id = :u", u=env["users"]["cashier"])
    assert (account.name, account.role) == (f"نقدية مع — {user.full_name}", "cash_group")


async def test_one_account_for_each_whatever_the_number_of_closings():
    env, _shift, person = await _held(amount=60)
    await call(env, "POST", "/shifts/open", json={"warehouse_id": str(env["warehouse_id"]), "initial_amount": "0"})
    second = await _closed(env, 30)
    assert str((await _do(env, safes.hold, second, D(30), env["users"]["cashier"]))["safe_id"]) == person
    assert await _has(env, person) == await _books(env, safe=person) == 90


async def test_only_who_sees_the_balances_and_asks_for_people_gets_them():
    env, _shift, person = await _held()
    ids = {who: {s["id"] for s in await call(env, "GET", "/safes", who, params={"people": "true"})} for who in ("admin", "cashier")}
    assert person in ids["admin"] and person not in ids["cashier"]
    assert person not in {s["id"] for s in await call(env, "GET", "/safes")}, "a list to choose a safe from"


async def test_put_in_a_safe_in_one_step_and_the_same_request_again_moves_nothing():
    env, _shift, person = await _held()
    safe, before = str(env["safe_id"]), await _has(env, env["safe_id"])
    body = {"to_safe_id": safe, "amount": "70", "client_id": str(uuid.uuid4())}
    for _ in range(2):
        await call(env, "POST", f"/safes/{person}/move", json=body)
    assert (await _has(env, person), await _has(env, safe) - before) == (30, 70)
    assert (await _books(env, safe=person), await _books(env, safe=safe)) == (30, 70)
    await call(env, "POST", f"/safes/{person}/move", status=400, json={"to_safe_id": safe, "amount": "31"})
    await call(env, "POST", f"/safes/{person}/move", status=400, json={"to_safe_id": person, "amount": "1"})
    await call(env, "POST", f"/safes/{person}/move", "cashier", 403, json={"to_safe_id": safe, "amount": "1"})
    assert await _has(env, person) == 30


async def test_the_wrong_name_is_put_right_by_moving_it_to_the_other():
    env, shift, person = await _held()
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        other = str(await safes.held_by(s, env["tenant_id"], env["users"]["admin"]))
        await s.commit()
    await call(env, "POST", f"/safes/{person}/move", json={"to_safe_id": other, "amount": "100"})
    assert (await _books(env, safe=person), await _books(env, safe=other), await _has(env, other)) == (0, 100, 100)


async def test_spent_is_an_expense_paid_from_them_and_taken_by_the_owner_is_a_withdrawal():
    env, _shift, person = await _held()
    e = await call(env, "POST", "/expenses", status=201, json={"amount": "25", "description": "صيانة"})
    await call(env, "POST", f"/expenses/{e['id']}/approve", json={"approved": True, "safe_id": person})
    assert (await _has(env, person), await _books(env, safe=person), await _books(env, role="other_expenses")) == (75, 75, 25)
    await call(env, "POST", f"/safes/{person}/withdraw", json={"amount": "75"})
    assert (await _has(env, person), await _books(env, safe=person), await _books(env, role="owner_current")) == (0, 0, 75 - 100)  # the 100 of change was his


@pytest.mark.parametrize("to", ["safe", "drawer", "shortage"])
async def test_what_they_say_they_never_received_is_settled_by_an_entry_of_its_day(to):
    env, shift, person = await _held()
    entries = "SELECT count(*) FROM acc_entries WHERE tenant_id = :t"
    [[before]] = await _sql(env, entries, t=env["tenant_id"])
    row = await _do(env, safes.settle_held, shift, env["users"]["cashier"], D(100), to, **({"safe_id": env["safe_id"]} if to == "safe" else {}))
    [[after]] = await _sql(env, entries, t=env["tenant_id"])
    where = {"safe": {"safe": env["safe_id"]}, "drawer": {"drawer": True}, "shortage": {"role": "cash_shortage"}}
    assert {k: await _books(env, **w) for k, w in where.items()} == {k: 100 if k == to else 0 for k in where}
    assert (await _has(env, person), await _books(env, safe=person), after - before) == (0, 0, 1), "one entry, and nothing is reversed"
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        [settled] = (await safes.held_settled(s, env["tenant_id"], [uuid.UUID(shift)]))[uuid.UUID(shift)]
        found = await safes.held_shortages(s, env["tenant_id"], [uuid.UUID(shift)])
    assert (settled["id"], settled["to"], settled["amount"], settled["holder_id"]) == (row, to, 100, env["users"]["cashier"])
    assert [(x["amount"], x["holder_id"]) for x in found.get(uuid.UUID(shift), [])] == ([(100, env["users"]["cashier"])] if to == "shortage" else [])


async def test_a_shift_is_settled_once_whatever_they_hold_from_another():
    env, first, person = await _held(amount=60)
    await call(env, "POST", "/shifts/open", json={"warehouse_id": str(env["warehouse_id"]), "initial_amount": "0"})
    await _do(env, safes.hold, await _closed(env, 100), D(100), env["users"]["cashier"])
    await _do(env, safes.settle_held, first, env["users"]["cashier"], D(60), "safe", safe_id=env["safe_id"])
    for to in ("shortage", "drawer"):
        with pytest.raises(Exception, match="من الوردية دي 0"):
            await _do(env, safes.settle_held, first, env["users"]["cashier"], D(1), to)
    assert await _has(env, person) == await _books(env, safe=person) == 100


async def test_a_shift_is_settled_from_the_safe_its_cash_went_into():
    """Somebody with two safes, as when the index that keeps them to one isn't there (a release before or after this one)."""
    env, first, later = await _held(amount=60)
    await call(env, "POST", "/shifts/open", json={"warehouse_id": str(env["warehouse_id"]), "initial_amount": "0"})
    second, holder, earlier = await _closed(env, 100), env["users"]["cashier"], uuid.uuid4()
    async with AsyncSessionLocal() as s:  # never committed: the index is back when it ends
        await bind_tenant(s, env["tenant_id"])
        for step in ("RESET ROLE", "DROP INDEX uq_safes_holder", f'SET LOCAL ROLE "{APP_ROLE}"'):  # the owner's to drop, not the app's
            await s.execute(text(step))
        await s.execute(text("INSERT INTO safes (id, tenant_id, name, safe_type, holder_id, balance, is_active, created_at) "
                             "VALUES (:i, :t, '-', 'person', :u, 0, true, now() - interval '1 day')"), {"i": earlier, "t": env["tenant_id"], "u": holder})
        user = await s.get(User, env["users"]["admin"])
        shifts = {x: await s.get(Shift, uuid.UUID(x)) for x in (first, second)}
        assert (await safes.hold(s, shifts[second], D(100), holder, user))["safe_id"] == earlier
        await safes.settle_held(s, shifts[first], holder, D(60), "shortage", user)
        await safes.settle_held(s, shifts[second], holder, D(70), "drawer", user)
        left = {r.id: r.balance for r in await s.execute(text("SELECT id, balance FROM safes WHERE tenant_id = :t AND holder_id = :u"), {"t": env["tenant_id"], "u": holder})}
    assert left == {uuid.UUID(later): 0, earlier: 30}


async def test_two_closings_name_the_same_person_at_once():
    env = await _shop(False)
    async with AsyncSessionLocal() as one, AsyncSessionLocal() as two:
        for s in (one, two):
            await bind_tenant(s, env["tenant_id"])
        safe = await safes.held_by(one, env["tenant_id"], env["users"]["cashier"])
        waiting = asyncio.create_task(safes.held_by(two, env["tenant_id"], env["users"]["cashier"]))
        await asyncio.sleep(0.5)
        assert not waiting.done()
        await one.commit()
        assert await waiting == safe


async def test_a_shortage_is_decided_on_and_settled_one_after_the_other():
    """Whoever decides on a shift's shortage locks it: what is settled meanwhile waits for them, and they for it."""
    env, shift, _person = await _held()
    async with AsyncSessionLocal() as s, AsyncSessionLocal() as other:
        for x in (s, other):
            await bind_tenant(x, env["tenant_id"])
        await safes.settle_held(s, await s.get(Shift, uuid.UUID(shift)), env["users"]["cashier"], D(10), "shortage", await s.get(User, env["users"]["admin"]))
        with pytest.raises(DBAPIError, match="could not obtain lock"):
            await other.execute(text("SELECT 1 FROM shifts WHERE id = :s FOR UPDATE NOWAIT"), {"s": uuid.UUID(shift)})


async def test_no_more_is_settled_than_they_still_hold():
    env, shift, person = await _held()
    await call(env, "POST", f"/safes/{person}/withdraw", json={"amount": "40"})
    with pytest.raises(Exception, match="60"):
        await _do(env, safes.settle_held, shift, env["users"]["cashier"], D(100), "shortage")
    assert await _has(env, person) == await _books(env, safe=person) == 60


async def test_the_opening_entry_counts_it_with_them_and_only_there():
    env, _shift, person = await _held(accounting=False)
    await _books_on(env)
    opening = await _open_the_books(env)
    assert [D(str(x["debit"])) for x in opening["lines"] if x["ref"] and x["ref"]["id"] == person] == [100]
    assert (await _books(env, safe=person), await _books(env, drawer=True)) == (100, 1000), "the 1000 is in the other drawer, still open"


async def test_nobody_else_s_name_and_no_other_type_for_their_safe():
    env, shift, person = await _held()
    other = await _shop(False)
    with pytest.raises(Exception, match="فريق المتجر"):
        await _do(env, safes.hold, shift, D(1), other["users"]["cashier"])
    await call(env, "PUT", f"/safes/{person}", status=409, json={"name": "خزنة", "safe_type": "bank"})
