"""Closing a shift that leaves less than was counted: where the rest went (pos/rest.py)."""
import asyncio
import re
import uuid
from decimal import Decimal as D

import pytest

from app.activities.general.modules.pos import service
from tests.test_ready_sales_pos import PASSWORD, _client, _env, _grant, _sql, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_reporting import _token


async def _close(env, rest=None, expect=200, counted="90", left="0", manager=False, who="cashier") -> dict:
    body = {"closing_balance": counted, "next_day_drawer": left, **({"rest": rest} if rest else {})}
    path = "close"
    if manager:
        path, body = "close-with-manager", {**body, "manager_id": str(env["manager"]), "manager_password": PASSWORD}
    async with _client() as c:
        r = await c.post(f"/shifts/{env['shift']}/{path}", json=body, headers=env["h"][who])
    assert r.status_code == expect, r.text
    return r.json()


async def _get(env, path, who="manager", **params):
    async with _client() as c:
        r = await c.get(path, params=params, headers=env["h"][who])
    assert r.status_code == 200, r.text
    return r.json()


async def _rest(env) -> tuple:
    r = (await _get(env, f"/shifts/{env['shift']}/summary"))["rest"]
    return D(r["left"]), D(r["amount"]), r["to"], r["name"]


async def _paper(env) -> str:
    async with _client() as c:
        r = await c.get(f"/print/shift/{env['shift']}", params={"token": _token(env["manager"], env["tid"], scope="print")})
    assert r.status_code == 200, r.text
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", r.text))


async def _safe(env) -> D:
    return (await _sql(env, "SELECT balance FROM safes WHERE tenant_id = :t AND id = :i", t=env["tid"], i=env["safe"]))[0].balance


async def _with(env) -> tuple:
    """Whose safe this shift's cash went into, and what is in it."""
    row, = await _sql(env, "SELECT s.holder_id, s.balance FROM safe_deposits d JOIN safes s ON s.id = d.safe_id WHERE d.tenant_id = :t AND d.shift_id = :s", t=env["tid"], s=env["shift"])
    return row.holder_id, row.balance


async def _told(env) -> list:
    return await _sql(env, "SELECT user_id, body FROM notifications WHERE tenant_id = :t AND type = 'shift_rest'", t=env["tid"])


async def _names(env) -> dict:
    return {r.id: r.full_name for r in await _sql(env, "SELECT id, full_name FROM users WHERE tenant_id = :t", t=env["tid"])}


async def test_the_window_offers_names_and_no_balance():
    env = await _env()
    p = await _get(env, f"/shifts/{env['shift']}/people", "cashier")
    assert [set(s) for s in p["safes"]] == [{"id", "name"}] and p["safes"][0]["id"] == str(env["safe"])
    assert p["safe"] == str(env["safe"]) and [x["id"] for x in p["approvers"]] == [str(env["manager"])]  # not a colleague of the counter


async def test_a_cashier_alone_puts_the_rest_in_a_safe():
    env = await _env()
    before = await _safe(env)
    await _close(env, {"to": "safe", "id": str(env["safe"])}, left="20")
    name = (await _sql(env, "SELECT name FROM safes WHERE id = :i", i=env["safe"]))[0].name
    assert await _safe(env) == before + 70 and await _rest(env) == (20, 70, "safe", name)
    row, = await _sql(env, "SELECT deposited_by, received_by, amount FROM safe_deposits WHERE shift_id = :s", s=env["shift"])
    assert (row.deposited_by, row.received_by, row.amount) == (env["cashier"], None, 70)
    told, = await _told(env)
    assert told.user_id == env["manager"] and "70.00" in told.body and name in told.body
    shift, = await _sql(env, "SELECT deposit_received_by, deposit_amount FROM shifts WHERE id = :s", s=env["shift"])
    assert (shift.deposit_received_by, shift.deposit_amount) == (None, 70)  # nobody approved it
    paper = await _paper(env)
    assert "المعدود 90.00" in paper and "اتساب في الدرج 20.00" in paper and f"الباقي، في {name} 70.00" in paper


async def test_or_with_the_manager_by_name_who_is_told():
    env = await _env()
    name = (await _names(env))[env["manager"]]
    await _close(env, {"to": "person", "id": str(env["manager"])})
    assert await _with(env) == (env["manager"], 90) and await _rest(env) == (0, 90, "person", name)
    told, = await _told(env)
    assert told.user_id == env["manager"] and "90.00" in told.body
    paper = await _paper(env)
    assert f"الباقي، مع {name} 90.00" in paper and paper.count(name) == 2  # and he is the one who received


async def test_with_a_manager_the_answer_wins_and_the_page_the_paper_and_the_row_say_the_same():
    """In a shop with two safes, closed with one manager's password: the other safe, another manager, the drawer, or nobody said."""
    from app.db.base import AsyncSessionLocal

    for to in ("safe", "person", "drawer", None):
        env = await _env()
        second = uuid.uuid4()
        await _sql(env, "INSERT INTO safes SELECT (jsonb_populate_record(NULL::safes, to_jsonb(s) || jsonb_build_object('id', CAST(:n AS text), 'name', 'خزنة المكتب', 'balance', 0))).* "
                        "FROM safes s WHERE s.id = :i", n=str(second), i=env["safe"])
        async with AsyncSessionLocal() as s:
            await _grant(s, env["cashier2"], env["tid"], "manager")
            await s.commit()
        names, before = await _names(env), await _safe(env)
        await _close(env, {"safe": {"to": to, "id": str(second)}, "person": {"to": to, "id": str(env["cashier2"])}, "drawer": {"to": to}}.get(to), manager=True)

        name = {"safe": "خزنة المكتب", "person": names[env["cashier2"]], None: names[env["manager"]]}.get(to)
        has = "safe" if to == "safe" else "person"
        assert await _rest(env) == ((90, 0, None, None) if to == "drawer" else (0, 90, has, name)), to
        paper = await _paper(env)
        assert (f"الباقي، {'في' if has == 'safe' else 'مع'} {name} 90.00" in paper) == (to != "drawer") == ("الباقي، " in paper), to
        receiver = re.search(r"إلى \(المستلم\) (\S+)", paper).group(1)
        assert receiver == {"safe": names[env["manager"]], "drawer": "_________________"}.get(to, name), to
        row, = [x for x in (await _get(env, "/audit/activity", when="today"))["items"] if x["what"].startswith("قفل الوردية بحضور")]
        assert "الباقي" not in [d["name"] for d in row["details"]]  # «اتسلّم من الدرج» says it already
        assert [d["now"]["text"] for d in row["details"] if d["name"] == "الباقي راح فين"] == ([] if to == "drawer" else [name]), (to, row["details"])
        assert await _safe(env) == before, to  # the safe nobody named


@pytest.mark.parametrize(("started", "said", "shown"), [
    ("90", "قفل الوردية، وما اتقالش باقي الدرج راح فين", "90"), ("100", "قفل الوردية", "عجز 10.00")])  # a drawer that is short is told by its shortage
async def test_with_no_answer_it_closes_and_says_so(started, said, shown):
    env = await _env()
    await _sql(env, "UPDATE shifts SET initial_amount = :a WHERE id = :s AND tenant_id = :t", a=D(started), s=env["shift"], t=env["tid"])
    before = await _safe(env)
    await _close(env)
    assert (await _safe(env), await _rest(env), await _told(env)) == (before, (0, 90, None, None), [])
    assert "ما اتقالش راح فين 90.00" in await _paper(env)
    looks = (await _get(env, "/audit/activity", kind="look", when="today"))["items"]
    row, = [x for x in looks if x["what"].startswith("قفل الوردية")]
    assert (row["what"], row["change"]["now"]["text"]) == (said, shown)
    assert "الباقي، وما اتقالش راح فين" in [d["name"] for d in row["details"]]


async def test_still_in_the_drawer_is_what_is_left():
    env = await _env()
    await _close(env, {"to": "drawer"})
    assert await _rest(env) == (90, 0, None, None)
    assert not await _sql(env, "SELECT 1 FROM safe_deposits WHERE shift_id = :s", s=env["shift"])
    left = await _get(env, "/shifts/last-drawer", "cashier", warehouse_id=str(env["wh"]))
    assert D(left["amount"]) == 90


async def test_only_a_cash_safe_or_a_manager_can_be_named():
    env = await _env()
    await _sql(env, "UPDATE safes SET safe_type = 'bank' WHERE id = :i", i=env["safe"])
    for rest in ({"to": "person", "id": str(env["cashier2"])}, {"to": "safe", "id": str(env["safe"])}, {"to": "safe", "id": str(env["tid"])}):
        assert "من غير ما تختار" in (await _close(env, rest, 400))["detail"]
    await _close(env, {"to": "safe"}, 422)
    assert (await _sql(env, "SELECT status::text AS s FROM shifts WHERE id = :i", i=env["shift"]))[0].s == "open"
    await _close(env)


async def test_a_branch_has_its_own_safe_and_the_companys_and_no_other_branchs():
    env = await _env()
    ids = {}
    for name, branch in (("خزنة الفرع", env["wh"]), ("خزنة الفرع التاني", env["wh2"])):
        ids[name] = uuid.uuid4()
        await _sql(env, "INSERT INTO safes (id, tenant_id, name, safe_type, balance, is_active, warehouse_id) VALUES (:i, :t, :n, 'permanent', 0, true, :w)",
                   i=ids[name], t=env["tid"], n=name, w=branch)
    p = await _get(env, f"/shifts/{env['shift']}/people", "cashier")
    assert [s["id"] for s in p["safes"]] == [str(ids["خزنة الفرع"]), str(env["safe"])] and p["safe"] == str(ids["خزنة الفرع"])
    assert "من غير ما تختار" in (await _close(env, {"to": "safe", "id": str(ids["خزنة الفرع التاني"])}, 400))["detail"]
    # With a manager and nothing said, the branch's own.
    await _close(env, manager=True)
    assert (await _rest(env))[2:] == ("safe", "خزنة الفرع")


async def test_a_revenue_delivery_of_the_same_shift_isnt_the_rest():
    env = await _env()
    await _sql(env, "UPDATE shifts SET initial_amount = 100 WHERE id = :s", s=env["shift"])
    async with _client() as c:
        r = await c.post(f"/shifts/{env['shift']}/revenue-delivery", headers=env["h"]["cashier"],
                         json={"amount": "10", "safe_id": str(env["safe"]), "manager_id": str(env["manager"]), "manager_password": PASSWORD})
    assert r.status_code == 200, r.text
    await _close(env)
    assert await _rest(env) == (0, 90, None, None)


async def test_a_shift_closed_before_it_was_asked_stays_as_it_was():
    env = await _env()
    await _close(env)
    await _sql(env, "UPDATE shifts SET deposit_amount = NULL WHERE id = :s", s=env["shift"])
    assert (await _get(env, f"/shifts/{env['shift']}/summary"))["rest"] is None
    assert "المعدود" not in await _paper(env)


@pytest.mark.parametrize("managers", [(True, True), (True, False), (False, True), (False, False)])
async def test_closed_twice_at_the_same_moment(monkeypatch, managers):
    """Both have found the shift open before either closes it, each with its own count and its own place for the cash. One closes
    it, whole; the other is told, and nothing of it stays."""
    env, both = await _env(), asyncio.Barrier(2)
    for name in ("verify_approver", "close_shift"):  # after the route has read the shift, before its lock
        async def together(*args, real=getattr(service, name)):
            await both.wait()
            return await real(*args)
        monkeypatch.setattr(service, name, together)
    name = (await _names(env))[env["manager"]]
    ways = [("90", {"to": "safe", "id": str(env["safe"])}, "safe", "في"), ("80", {"to": "person", "id": str(env["manager"])}, "person", "مع")]
    total = "SELECT COALESCE(SUM(balance), 0) AS n FROM safes WHERE tenant_id = :t"
    before = (await _sql(env, total, t=env["tid"]))[0].n, await _safe(env)

    async def close(manager, counted, rest):
        body = {"closing_balance": counted, "next_day_drawer": "0", "rest": rest, **({"manager_id": str(env["manager"]), "manager_password": PASSWORD} if manager else {})}
        async with _client() as c:
            return await c.post(f"/shifts/{env['shift']}/close{'-with-manager' if manager else ''}", json=body, headers=env["h"]["cashier"])

    said = await asyncio.wait_for(asyncio.gather(*(close(m, counted, rest) for m, (counted, rest, *_) in zip(managers, ways, strict=True))), 60)
    assert sorted(r.status_code for r in said) == [200, 400], [r.text for r in said]
    assert "مغلقة بالفعل" in next(r.text for r in said if r.status_code == 400)
    counted, _, to, word = ways[[r.status_code for r in said].index(200)]
    where = name if to == "person" else (await _sql(env, "SELECT name FROM safes WHERE id = :i AND tenant_id = :t", i=env["safe"], t=env["tid"]))[0].name

    kept = await _sql(env, "SELECT amount FROM safe_deposits WHERE tenant_id = :t AND shift_id = :s", t=env["tid"], s=env["shift"])
    assert [d.amount for d in kept] == [D(counted)]
    assert (await _sql(env, total, t=env["tid"]))[0].n - before[0] == D(counted) and await _safe(env) - before[1] == (D(counted) if to == "safe" else 0)
    shift, = await _sql(env, "SELECT closing_balance, deposit_amount, next_day_drawer FROM shifts WHERE id = :s AND tenant_id = :t", s=env["shift"], t=env["tid"])
    assert tuple(shift) == (D(counted), D(counted), 0) and await _rest(env) == (0, D(counted), to, where)
    paper = await _paper(env)
    assert f"المعدود {counted}.00" in paper and f"الباقي، {word} {where} {counted}.00" in paper
    rows = await _sql(env, "SELECT action_type FROM audit_log WHERE tenant_id = :t AND entity_id = :s AND action_type IN ('close', 'close_with_manager')", t=env["tid"], s=env["shift"])
    assert len(rows) == 1
