"""Transfers between branches (inventory/transfers): the company's stock is worth the same at every step until
something is written off, each unit is in one place, and a count is never added to by goods it already had."""
import asyncio
import json
import uuid
from datetime import timedelta
from decimal import Decimal as D
from io import BytesIO

import pytest
from openpyxl import load_workbook

from app.activities.general.modules.accounting.services import opening, reports
from app.activities.general.modules.inventory.models.stock import MovementType
from app.activities.general.modules.inventory.services import stock
from app.activities.general.modules.reporting.service import inventory_print_report
from app.db.base import AsyncSessionLocal
from app.platform.tenancy import clock
from app.platform.tenancy.context import bind_tenant
from tests.test_c_stock_pur import cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_count_at_once import _open_books
from tests.test_product_counting import _account, _add, _arrive, _client, _count, _known, _sell, _shop, _sql
from tests.test_stocktake_approval import _approve, _enter, _line, _open

URL = "/inventory/transfers"


async def _call(c, env, method, path="", who="manager", ok=200, **body):
    r = await c.request(method, f"{URL}{path}", headers=env["h"][who], json=body or None)
    assert r.status_code == ok, r.text
    return r.json()


async def _send(c, env, items: dict, who="storekeeper", ok=201, **more) -> dict:
    return await _call(c, env, "POST", "", who, ok, **{"from_warehouse_id": str(env["a"]), "to_warehouse_id": str(env["b"]),
                                                       "items": [{"product_id": str(p), "qty": str(q)} for p, q in items.items()], **more})


async def _receive(c, env, t, *got, who="cashier", ok=200, more_coming=False, in_count=None) -> dict:
    """`got`: what arrived of each line; left out, all that was sent."""
    lines = [x for x in t["lines"] if D(x["on_the_way"])]
    return await _call(c, env, "POST", f"/{t['id']}/receive", who, ok, version=t["version"], more_coming=more_coming, lines=[
        {"line_id": x["id"], "qty": str(q), "in_count": in_count} for x, q in zip(lines, got or [x["on_the_way"] for x in lines], strict=True)])


async def _back(c, env, t, who="storekeeper", ok=200, in_count=None) -> dict:
    counted = [] if in_count is None else [{"line_id": x["id"], "in_count": in_count} for x in t["lines"]]
    return await _call(c, env, "POST", f"/{t['id']}/take-back", who, ok, version=t["version"], counted=counted)


async def _decide(c, env, t, decision, who="manager", ok=200, line=0, **more) -> dict:
    return await _call(c, env, "POST", f"/{t['id']}/decide", who, ok, version=t["version"], line_id=t["lines"][line]["id"], decision=decision, **more)


async def _have(env, pid=None) -> tuple:
    """What A and B claim of a product."""
    return await _known(env, pid or env["product"]), await _known(env, pid or env["product"], "b")


async def _value(env) -> D:
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        return await reports.stock_value(s, env["tenant_id"])


async def _books_agree(env) -> None:
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        books = await reports.reconciliation(s, env["tenant_id"])
    assert next(i for i in books["items"] if i["key"] == "inventory")["difference"] == 0


async def _ledger(env) -> dict:
    return {r: await _account(env, r) for r in ("inventory", "inventory_loss", "other_income", "opening_equity")}


@pytest.fixture
async def env():
    """10 of a product at cost 60 in A, 20 in B; the books are open. The storekeeper works in A, the cashier in both."""
    env = await _shop(accounting=True)
    await _open_books(env)
    return env


async def test_sent_then_received_changes_no_value_and_posts_nothing(env):
    before, books = await _value(env), await _ledger(env)
    async with _client() as c:
        t = await _send(c, env, {env["product"]: 4}, carrier="سيد السواق")
        assert (t["status"], t["number"][:4], t["carrier"], t["lines"][0]["on_the_way"]) == ("sent", "DSP-", "سيد السواق", "4.000")
        assert await _have(env) == (6, 20) and await _value(env) == before
        await _books_agree(env)
        await _sell(env, c, env["product"], 7, ok=False)  # what left can't be sold in A
        t = await _receive(c, env, t)
        assert (t["status"], t["lines"][0]["on_the_way"], [e["kind"] for e in t["events"]]) == ("received", "0.000", ["sent", "received"])
    assert await _have(env) == (6, 24) and await _value(env) == before and await _ledger(env) == books
    await _books_agree(env)


async def _worth(c, env) -> tuple:
    """Both branches' stock value: the stock page's, the overview's and the ledger's way of valuing it."""
    h = env["h"]["manager"]
    shown = [(await c.get("/stock/valuation", params={"warehouse_id": str(env[w])}, headers=h)).json() for w in "ab"]
    over = (await c.get("/admin/overview", headers=h)).json()["stock_per_warehouse"]
    return sum(D(str(v["total_cost_value"])) for v in shown), sum(D(r["stock_cost_value"]) for r in over), await _value(env)


async def test_goods_that_reach_a_branch_that_never_counted_them_keep_their_value(env):
    """B sold the product before counting it: what arrives has a value there, and no quantity is claimed."""
    h = env["h"]["manager"]
    async with _client() as c:
        pid = await _add(env, c, "أرز", opening_qty="10", opening_warehouse_id=str(env["a"]))
        await _sell(env, c, pid, 1, "b")
        before = await _worth(c, env)
        assert len(set(before)) == 1 and await _have(env, pid) == (10, None)
        t = await _receive(c, env, await _send(c, env, {pid: 4, env["product"]: 1}))
        assert {x["name"]: x["known_there"] for x in t["lines"]}["أرز"] is False and sorted(x["known_there"] for x in t["lines"]) == [False, True]
        assert await _have(env, pid) == (6, None) and await _worth(c, env) == before
        await _arrive(env, pid, MovementType.purchase, 2, "b")  # bought: the same
        worth = await _worth(c, env)
        assert len(set(worth)) == 1 and worth[0] - before[0] == 120 and await _known(env, pid, "b") is None

        # What is printed and downloaded adds up to it, with no quantity beside the product.
        b = (await c.get("/stock/valuation", params={"warehouse_id": str(env["b"])}, headers=h)).json()
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, env["tenant_id"])
            sheet = await inventory_print_report(s, env["b"], True)
        row = next(i for i in sheet["items"] if i["name"] == "أرز")
        assert row["qty"] is None and D(row["cost_value"]) == 360 and D(sheet["summary"]["total_cost_value"]) == D(str(b["total_cost_value"]))
        for path in ("/inventory/stock/export", "/export/stock"):
            book = load_workbook(BytesIO((await c.get(path, params={"warehouse_id": str(env["b"])}, headers=h)).content)).active
            head, *rows = [r for r in book.iter_rows(values_only=True) if any(v is not None for v in r)]
            of = next(dict(zip(head, r, strict=True)) for r in rows if "أرز" in r)
            assert 360 in [float(v) for v in of.values() if isinstance(v, (int, float))] and of["الكمية"] is None, (path, of)

        await _count(env, c, {pid: 9}, branch="b")  # the first count adds only what wasn't recorded
        after = await _worth(c, env)
        assert len(set(after)) == 1 and after[0] - worth[0] == 180 and await _known(env, pid, "b") == 9


async def _stock_page(c, env, branch) -> tuple:
    """What the stock page's list adds up to in a branch, each row its quantity there times its cost and price as the
    page works them out; how many rows have stock, and the products with no quantity."""
    h, w = env["h"]["manager"], {"warehouse_id": str(env[branch])}
    rows = {p["id"]: p for p in (await c.get("/products", params={"page_size": 100}, headers=h)).json()["items"]}
    there = (await c.post("/stock/balance/bulk", params=w, json=list(rows), headers=h)).json()
    known = {k: D(str(v)) for k, v in there.items() if k != "__tracked__"}
    cost = {k: D(str(p["avg_cost"] or 0)) or D(str(p["cost_price"] or 0)) for k, p in rows.items()}
    return (sum((q * cost[k] for k, q in known.items()), D(0)), sum((q * D(str(rows[k]["retail_price"])) for k, q in known.items()), D(0)),
            sum(1 for q in known.values() if q > 0), rows.keys() - known.keys(), cost)


async def test_a_branchs_value_is_what_its_stock_page_lists_and_what_is_recorded_of_the_rest(env):
    """A has only counted products, C only ones it hasn't counted, B both; their costs differ, and one was bought at another."""
    h = env["h"]["manager"]
    env["c"] = uuid.uuid4()
    await _sql(env, "INSERT INTO warehouses (id, tenant_id, code, name, is_active) VALUES (:i, :t, 'C', 'فرع أكتوبر', true)", i=env["c"], t=env["tenant_id"])
    await _sql(env, "INSERT INTO user_warehouses (user_id, warehouse_id) VALUES (:u, :w)", u=env["users"]["cashier"], w=env["c"])
    async with _client() as c:
        rice, oil = await _add(env, c, "أرز", cost_price="30"), await _add(env, c, "زيت", cost_price="80")
        gone = await _add(env, c, "ملح", cost_price="5", retail_price="7")
        await _count(env, c, {rice: 12, oil: 5, gone: 0})
        for branch, pid in (("b", rice), ("c", rice), ("c", oil)):  # sold before anyone counted it there
            await _sell(env, c, pid, 1, branch)
        await _arrive(env, rice, MovementType.purchase, 4, "b", cost="40")
        await _arrive(env, rice, MovementType.purchase, 3, "c", cost="40")
        await _arrive(env, oil, MovementType.purchase, 2, "c", cost="80")
        other = {str(r.id) for r in await _sql(env, "SELECT id FROM products WHERE tenant_id = :t AND name = 'صنف آخر'", t=env["tenant_id"])}
        everything = {str(env["product"]), rice, oil, gone}  # and `other`, which no branch has counted
        for branch, listed, recorded in (("a", everything, {}), ("b", {str(env["product"])}, {rice: 4}), ("c", set(), {rice: 3, oil: 2})):
            r = await c.get("/stock/valuation", params={"warehouse_id": str(env[branch])}, headers=h)
            assert r.status_code == 200, (branch, r.text)
            value, (cost_value, retail_value, counted, silent, cost) = r.json(), await _stock_page(c, env, branch)
            assert silent == other | (everything - listed) and cost[rice] not in (30, 40), branch  # `gone`, counted at zero, is known
            assert D(str(value["total_cost_value"])).quantize(D("0.01")) == (cost_value + sum(q * cost[p] for p, q in recorded.items())).quantize(D("0.01")), branch
            assert D(str(value["total_retail_value"])) == retail_value + 100 * sum(recorded.values()), branch
            assert (value["product_count"], value["uncounted"]) == (counted, len(silent)), branch


async def test_what_leaves_beyond_the_record_lowers_no_value(env):
    """A branch that never counted a product sells and is asked to send more than is recorded; then receives, and counts."""
    async with _client() as c:
        pid = await _add(env, c, "سكر", opening_qty="20", opening_warehouse_id=str(env["a"]))
        start = (await _worth(c, env))[0]

        async def worth(more):
            now = await _worth(c, env)
            assert [v - start for v in now] == [more] * 3, (now, start)

        await _sell(env, c, pid, 3, "b")  # nothing recorded: worth nothing, never less
        await worth(0)
        await _send(c, env, {pid: 2}, who="manager", ok=400, from_warehouse_id=str(env["b"]), to_warehouse_id=str(env["a"]))
        await worth(0)
        await _receive(c, env, await _send(c, env, {pid: 4}))
        await worth(0)
        await _sell(env, c, pid, 6, "b")  # the 4 recorded, and 2 more that were on the shelf
        await worth(-240)
        await _receive(c, env, await _send(c, env, {pid: 5}))
        await _arrive(env, pid, MovementType.purchase, 1, "b")
        await worth(-180)
        await _count(env, c, {pid: 7}, branch="b")  # 6 of them are recorded already
        await worth(-120)
        assert await _have(env, pid) == (11, 7)

        # Counted, sold below zero where that is allowed, then not counted any more: the record is below zero.
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, env["tenant_id"])
            await stock.apply_movement(s, product_id=uuid.UUID(pid), warehouse_id=env["b"], movement_type=MovementType.sale, qty=D(10), allow_negative=True)
            await stock.forget(s, uuid.UUID(pid))
            await s.commit()
        await worth(-540)  # B's 7, and not the 3 below
        await _arrive(env, pid, MovementType.purchase, 5, "b")
        await worth(-420)
        await _count(env, c, {pid: 4}, branch="b")
        await worth(-300)
        assert await _known(env, pid, "b") == 4


async def test_part_now_and_the_rest_later(env):
    before = await _value(env)
    async with _client() as c:
        t = await _receive(c, env, await _send(c, env, {env["product"]: 5}), 2, more_coming=True)
        assert t["status"] == "partly" and await _have(env) == (5, 22) and await _value(env) == before
        t = await _receive(c, env, t)
        assert t["status"] == "received" and await _have(env) == (5, 25) and await _value(env) == before
        await _receive(c, env, {**t, "lines": [{**t["lines"][0], "on_the_way": "1"}]}, ok=409)


async def test_cancelled_or_the_rest_taken_back(env):
    before = await _value(env)
    async with _client() as c:
        t = await _back(c, env, await _send(c, env, {env["product"]: 5}))
        assert t["status"] == "cancelled" and await _have(env) == (10, 20)
        t = await _receive(c, env, await _send(c, env, {env["product"]: 5}), 2, more_coming=True)
        t = await _back(c, env, t)
        assert (t["status"], t["lines"][0]["back"]) == ("received", "3.000") and await _have(env) == (8, 22)
        await _back(c, env, t, ok=409)
    assert await _value(env) == before
    await _books_agree(env)


async def test_lost_goods_are_the_sending_branchs_loss_with_who_answers_for_them(env):
    before, books = await _value(env), await _ledger(env)
    async with _client() as c:
        t = await _receive(c, env, await _send(c, env, {env["product"]: 5}, carrier="سيد السواق"), 3)
        assert t["status"] == "short" and await _have(env) == (5, 23) and await _value(env) == before  # not a loss until someone says so
        assert await _ledger(env) == books
        await _books_agree(env)
        await _receive(c, env, t, ok=409)
        await _back(c, env, t, ok=409)
        await _decide(c, env, t, "lost", ok=422)  # someone answers for it, or nobody: he says which
        t = await _decide(c, env, t, "lost", responsible="carrier", note="وقع في الطريق")
    assert (t["status"], t["events"][-1]["responsible"], t["events"][-1]["note"]) == ("less", "سيد السواق", "وقع في الطريق")
    assert await _have(env) == (5, 23) and before - await _value(env) == 120
    assert (await _ledger(env))["inventory_loss"] - books["inventory_loss"] == 120
    await _books_agree(env)
    where = await _sql(env, "SELECT l.warehouse_id FROM acc_lines l JOIN acc_accounts a ON a.id = l.account_id WHERE a.role = 'inventory_loss' AND l.debit = 120")
    assert [r.warehouse_id for r in where] == [env["a"]]


@pytest.mark.parametrize(("decision", "have"), [("found", (5, 25)), ("stayed", (7, 23))])
async def test_what_was_missing_turns_up(env, decision, have):
    before = await _value(env)
    async with _client() as c:
        t = await _decide(c, env, await _receive(c, env, await _send(c, env, {env["product"]: 5}), 3), decision)
    assert t["status"] == "received" and await _have(env) == have and await _value(env) == before
    await _books_agree(env)


async def test_more_arrived_than_was_written(env):
    before = await _value(env)
    async with _client() as c:
        t = await _receive(c, env, await _send(c, env, {env["product"]: 5}), 7)
        assert (t["status"], t["lines"][0]["extra"]) == ("short", "2.000") and await _have(env) == (5, 25)
        t = await _decide(c, env, t, "sent_more")
        assert t["status"] == "received" and await _have(env) == (3, 27)
        t = await _decide(c, env, await _receive(c, env, await _send(c, env, {env["product"]: 1}), 2), "miscounted")
        assert t["status"] == "received" and await _have(env) == (2, 28)
        t = await _receive(c, env, await _send(c, env, {env["product"]: 1}), 9)
        await _decide(c, env, t, "sent_more", ok=400)  # A has only 1 left
    assert await _value(env) == before


async def test_one_tap_for_who_works_in_both(env):
    async with _client() as c:
        t = await _send(c, env, {env["product"]: 4}, who="manager", arrived=True)
        assert (t["status"], [e["kind"] for e in t["events"]]) == ("received", ["moved"]) and await _have(env) == (6, 24)
        await _send(c, env, {env["product"]: 1}, arrived=True, ok=403)  # the storekeeper doesn't work in B
        here = {b["id"]: b for b in await _call(c, env, "GET", "/branches", "storekeeper")}
        assert (here[str(env["a"])]["mine"], here[str(env["b"])]["mine"], here[str(env["b"])]["others_receive"]) == (True, False, True)


async def test_who_may_do_what(env):
    async with _client() as c:
        await _send(c, env, {env["product"]: 1}, who="cashier", ok=403)
        await _send(c, env, {env["product"]: 1}, who="accountant", ok=403)
        await _send(c, env, {env["product"]: 1}, ok=403, from_warehouse_id=str(env["b"]), to_warehouse_id=str(env["a"]))
        t = await _send(c, env, {env["product"]: 5})
        await _receive(c, env, t, who="storekeeper", ok=403)
        await _back(c, env, t, who="cashier", ok=403)
        seen = await _call(c, env, "GET", f"/{t['id']}", "cashier")
        assert seen["may"] == {"receive": True, "take_back": False, "decide": False} and seen["value"] is None and seen["lines"][0]["value"] is None
        t = await _receive(c, env, t, 4)
        await _decide(c, env, t, "found", who="cashier", ok=403)
        row = (await _call(c, env, "GET", "?state=open"))
        assert row["value"] == "60.00" and row["items"][0]["may"]["decide"]
        assert (await _call(c, env, "GET", "?state=past"))["total"] == 0
        # Another workspace, and a person of neither branch, see nothing of it.
        other = await _shop()
        assert (await c.get(f"{URL}/{t['id']}", headers=other["h"]["manager"])).status_code == 404
        await _sql(env, "DELETE FROM user_warehouses WHERE user_id = :u", u=env["users"]["cashier"])
        await _call(c, env, "GET", f"/{t['id']}", "cashier", 404)
        assert (await _call(c, env, "GET", "", "cashier"))["total"] == 0


async def test_who_reads_and_who_changes_follow_the_one_rule_of_branches(env):
    async def paper(c, who):
        docs = (await c.get("/operations/", params={"doc_type": "dispatch_order"}, headers=env["h"][who])).json()
        return [d["doc_number"] for d in docs["items"]]

    async with _client() as c:
        t = await _send(c, env, {env["product"]: 5})
        # Both ends read it and its paper from the day it is sent; the end that can't act is told which branch does.
        await _sql(env, "UPDATE sys_roles SET grants = CAST(:g AS jsonb) WHERE id IN (SELECT role_id FROM user_role_assignments WHERE user_id = :u)",
                   g=json.dumps(["operations"]), u=env["users"]["cashier"])
        assert t["number"] in await paper(c, "cashier") and t["number"] in await paper(c, "storekeeper")
        said = await _call(c, env, "POST", f"/{t['id']}/receive", "storekeeper", 403, version=t["version"],
                           lines=[{"line_id": t["lines"][0]["id"], "qty": "5"}])
        assert "استلام التحويل ده على" in said["detail"] and "اطلب من المدير يضيفك" in said["detail"]
        await _call(c, env, "GET", f"?warehouse_id={env['b']}", "storekeeper", 403)
        assert (await _call(c, env, "GET", f"?warehouse_id={env['b']}", "cashier"))["total"] == 1
        # Of neither branch: it doesn't exist, whatever he asks of it.
        await _sql(env, "DELETE FROM user_warehouses WHERE user_id = :u", u=env["users"]["cashier"])
        await _receive(c, env, t, ok=404)
        await _back(c, env, t, who="cashier", ok=404)
        assert t["number"] not in await paper(c, "cashier")
        # The company's figures open every branch to read, and none to change.
        await _sql(env, "UPDATE sys_roles SET grants = CAST(:g AS jsonb) WHERE id IN (SELECT role_id FROM user_role_assignments WHERE user_id = :u)",
                   g=json.dumps(["operations", "reports:finance"]), u=env["users"]["cashier"])
        seen = await _call(c, env, "GET", f"/{t['id']}", "cashier")
        assert seen["may"] == {"receive": False, "take_back": False, "decide": False}
        await _receive(c, env, t, ok=403)


async def test_a_shops_own_roles_receive_when_they_already_move_stock(env):
    async def grants(who, *held):
        await _sql(env, "UPDATE sys_roles SET grants = CAST(:g AS jsonb) WHERE id IN (SELECT role_id FROM user_role_assignments WHERE user_id = :u)",
                   g=json.dumps(held), u=env["users"][who])

    async def confirmed_in_b(c):
        return next(b for b in await _call(c, env, "GET", "/branches", "storekeeper") if b["id"] == str(env["b"]))["others_receive"]

    async with _client() as c:
        t = await _send(c, env, {env["product"]: 5})
        await grants("cashier", "pos")  # only sells: nobody in B may confirm, and the screen can say so
        assert not await confirmed_in_b(c)
        await _receive(c, env, t, ok=403)
        t = await _receive(c, env, t, 2, who="manager", more_coming=True)  # who manages both still can
        await grants("cashier", "operations")
        assert await confirmed_in_b(c)
        assert (await _receive(c, env, t))["status"] == "received"


async def test_the_stock_permission_alone_moves_goods_between_ones_own_branches(env):
    async def works_in(*places):
        await _sql(env, "DELETE FROM user_warehouses WHERE user_id = :u", u=env["users"]["cashier"])
        for place in places:
            await _sql(env, "INSERT INTO user_warehouses (user_id, warehouse_id) VALUES (:u, :w)", u=env["users"]["cashier"], w=env[place])

    async with _client() as c:
        await _sql(env, "UPDATE sys_roles SET grants = '[\"inventory\"]' WHERE id IN (SELECT role_id FROM user_role_assignments WHERE user_id = :u)",
                   u=env["users"]["cashier"])
        await works_in("b")
        await _send(c, env, {env["product"]: 1}, who="cashier", ok=403)  # from a branch that isn't his
        t = await _send(c, env, {env["product"]: 3})
        assert (await _call(c, env, "GET", f"/{t['id']}", "cashier"))["may"] == {"receive": False, "take_back": False, "decide": False}
        await _receive(c, env, t, ok=403)
        await works_in("a")
        await _send(c, env, {env["product"]: 1}, who="cashier", ok=403)  # to one that isn't
        await _back(c, env, t, who="cashier", ok=403)
        await works_in("a", "b")
        assert (await _call(c, env, "GET", f"/{t['id']}", "cashier"))["may"] == {"receive": True, "take_back": True, "decide": False}
        assert (await _receive(c, env, t))["status"] == "received" and await _have(env) == (7, 23)
        assert (await _send(c, env, {env["product"]: 2}, who="cashier", arrived=True))["status"] == "received" and await _have(env) == (5, 25)
        assert (await _back(c, env, await _send(c, env, {env["product"]: 1}, who="cashier"), who="cashier"))["status"] == "cancelled"
        # Asking a branch for goods, and a manager's word on a difference, stay with who has those.
        r = await c.get("/operations/", headers=env["h"]["cashier"])
        t = await _receive(c, env, await _send(c, env, {env["product"]: 2}, who="cashier"), 1)
        assert r.status_code == 403 and t["status"] == "short"
        await _decide(c, env, t, "found", who="cashier", ok=403)


async def test_a_page_left_open_with_the_old_form_moves_nothing(env):
    """The one-step routes are gone. A page opened before that is told so (404: «refresh the page») and no stock moves."""
    a, b = str(env["a"]), str(env["b"])
    async with _client() as c:
        for path, body in (("/stock/transfer", {"product_id": str(env["product"]), "qty": "3"}),
                           ("/operations/dispatch", {"items": [{"product_id": str(env["product"]), "qty": "3"}]})):
            r = await c.post(path, headers=env["h"]["manager"], json={"from_warehouse_id": a, "to_warehouse_id": b, **body})
            assert r.status_code == 404, (path, r.text)
    assert await _have(env) == (10, 20)


async def test_two_people_at_once_and_a_repeated_request(env):
    async with _client() as c:
        t = await _send(c, env, {env["product"]: 4})
        lines = [{"line_id": t["lines"][0]["id"], "qty": "4"}]
        got, back = await asyncio.gather(
            c.post(f"{URL}/{t['id']}/receive", headers=env["h"]["cashier"], json={"version": t["version"], "lines": lines}),
            c.post(f"{URL}/{t['id']}/take-back", headers=env["h"]["storekeeper"], json={"version": t["version"]}))
        assert sorted((got.status_code, back.status_code)) == [200, 409]
        assert await _have(env) == ((6, 24) if got.status_code == 200 else (10, 20))

        start, key = await _have(env), str(uuid.uuid4())
        first, again = await asyncio.gather(*(_send(c, env, {env["product"]: 2}, client_id=key) for _ in range(2)))
        assert first == again and await _have(env) == (start[0] - 2, start[1])
        body = {"version": first["version"], "client_id": str(uuid.uuid4()), "lines": [{"line_id": first["lines"][0]["id"], "qty": "2"}]}
        for _ in range(2):  # the second carries an old version, and still gets the first one's answer
            assert (await c.post(f"{URL}/{first['id']}/receive", headers=env["h"]["cashier"], json=body)).json()["status"] == "received"
        assert await _have(env) == (start[0] - 2, start[1] + 2)


async def test_opposite_transfers_at_once_do_not_block_each_other(env):
    async with _client() as c:
        pid = await _add(env, c, "سماعة")
        for branch in ("a", "b"):
            await _count(env, c, {pid: 50}, branch=branch)
        there = {"from_warehouse_id": str(env["b"]), "to_warehouse_id": str(env["a"])}
        both = {env["product"]: 1, pid: 1}
        await asyncio.gather(*(_send(c, env, dict(reversed(both.items())) if i % 2 else both, who="manager", arrived=True, **(there if i % 2 else {}))
                               for i in range(8)))
        assert await _have(env) == (10, 20) and await _have(env, pid) == (50, 50)


async def test_a_purchase_while_goods_are_on_the_way_costs_as_if_they_were_not(env):
    async with _client() as c:
        await _send(c, env, {env["product"]: 10})
        await _arrive(env, env["product"], MovementType.purchase, 30, cost="90")
    avg = (await _sql(env, "SELECT avg_cost FROM products WHERE id = :p", p=env["product"]))[0].avg_cost
    assert avg == 75  # (30 × 60 + 30 × 90) / 60, the 10 on the way among them


async def test_the_books_open_and_a_first_cost_is_found_while_goods_are_on_the_way():
    env = await _shop(accounting=True)
    async with _client() as c:
        free = await _add(env, c, "من غير تكلفة", cost_price="0")
        await _count(env, c, {free: 10})
        await _send(c, env, {env["product"]: 4, free: 6})
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, env["tenant_id"])
            await opening.create(s, env["tenant_id"], clock.today() - timedelta(days=1), env["users"]["manager"])
            await s.commit()
        await _books_agree(env)
        before = await _account(env, "inventory")
        r = await c.put(f"/products/{free}", headers=env["h"]["manager"], json={"cost_price": "5"})
        assert r.status_code == 200, r.text
    assert await _account(env, "inventory") - before == 50  # 4 on the shelf and 6 on the way
    await _books_agree(env)


@pytest.mark.parametrize("counts", [1, 2])
async def test_goods_counted_before_anyone_received_them_are_not_added_again(env, counts):
    """The first count of a product posts to opening equity and a later one to other income: receiving goods it
    already had takes them off the same account, and nothing reads as a loss."""
    async with _client() as c:
        pid = await _add(env, c, "سماعة")
        await _count(env, c, {pid: 10})
        if counts == 2:
            await _count(env, c, {pid: 7}, branch="b")
        books = await _ledger(env)
        t = await _send(c, env, {pid: 4})
        await _count(env, c, {pid: 11}, branch="b")  # 7 and the 4 that came
        t = await _call(c, env, "GET", f"/{t['id']}", "cashier")
        assert t["lines"][0]["counted_there_at"] and t["lines"][0]["counted_at_source_at"] is None
        assert "اتجرد" in (await _receive(c, env, t, ok=409))["detail"]  # he must say
        t = await _receive(c, env, t, in_count=True)
        assert t["status"] == "received" and await _have(env, pid) == (6, 11)
        after = await _ledger(env)
        assert after["inventory_loss"] == books["inventory_loss"] and after["other_income"] == books["other_income"]
        await _books_agree(env)
        # And goods that came after the count are added to it.
        t = await _send(c, env, {pid: 2})
        await _count(env, c, {pid: 11}, branch="b")
        await _receive(c, env, t, in_count=False)
        assert await _have(env, pid) == (4, 13)
        await _books_agree(env)


async def test_a_count_that_had_goods_with_no_cost_is_no_loss_when_the_cost_is_found(env):
    async with _client() as c:
        pid = await _add(env, c, "من غير تكلفة", cost_price="0")
        await _count(env, c, {pid: 10})
        await _count(env, c, {pid: 7}, branch="b")
        t = await _send(c, env, {pid: 4})
        await _count(env, c, {pid: 11}, branch="b")
        await _receive(c, env, t, in_count=True)
        before = await _ledger(env)
        assert (await c.put(f"/products/{pid}", headers=env["h"]["manager"], json={"cost_price": "5"})).status_code == 200
    after = await _ledger(env)
    assert (after["inventory"] - before["inventory"], after["inventory_loss"], after["other_income"]) == (85, before["inventory_loss"], before["other_income"])
    await _books_agree(env)


async def test_a_stocktake_approved_while_goods_are_on_the_way(env):
    """They belong to neither branch's count: the source isn't short of them, and the destination gets them after."""
    before = await _value(env)
    async with _client() as c:
        pid = str(env["product"])
        t = await _send(c, env, {pid: 4})
        st = await _open(c, env)
        await _enter(c, env, st, {pid: 6}, who="manager")
        await _approve(c, env, st)
        there = await _open(c, env, warehouse_id=str(env["b"]))
        await _enter(c, env, there, {pid: 20}, who="manager")
        await _approve(c, env, there)
        assert await _have(env) == (6, 20) and await _value(env) == before
        await _receive(c, env, t, in_count=False)
    assert await _have(env) == (6, 24) and await _value(env) == before
    await _books_agree(env)


@pytest.mark.parametrize(("counted", "in_count"), [(24, True), (20, False)])
async def test_received_while_a_stocktake_is_open(env, counted, in_count):
    async with _client() as c:
        pid = str(env["product"])
        t = await _send(c, env, {pid: 4})
        st = await _open(c, env, warehouse_id=str(env["b"]))
        await _enter(c, env, st, {pid: counted}, who="manager")
        await _receive(c, env, t, ok=409)
        books = await _ledger(env)
        await _receive(c, env, t, in_count=in_count)
        await _approve(c, env, st)
    after = await _ledger(env)
    assert await _have(env) == (6, 24)
    assert (after["inventory_loss"], after["other_income"]) == (books["inventory_loss"], books["other_income"])
    await _books_agree(env)


async def test_the_review_says_which_of_a_surplus_is_a_transfers_goods(env):
    """B has 20 recorded. What is on the way, more than was sent, or received since and said to be in the count."""
    async with _client() as c:
        pid, first = str(env["product"]), await _add(env, c, "أول مرة", opening_qty="9", opening_warehouse_id=str(env["a"]))
        t = await _send(c, env, {pid: 4, first: 2})
        st = await _open(c, env, warehouse_id=str(env["b"]))

        async def said(counted, of=pid) -> list:
            await _enter(c, env, st, {of: counted}, who="manager")
            return [(x["number"], D(x["qty"]), x["received"]) for x in (await _line(c, env, st, of))["coming"]]

        assert await said(24) == [(t["number"], 4, False)] and await said(2, first) == [(t["number"], 2, False)]
        assert await said(20) == [] and await said(19) == []  # as recorded, or short: nothing to explain
        await said(24)
        late = await _send(c, env, {pid: 1})  # sent after the count: it can't be in it
        assert [x["number"] for x in (await _line(c, env, st, pid))["coming"]] == [t["number"]]
        t = await _receive(c, env, t, in_count=True)
        assert [(x["number"], D(x["qty"]), x["received"]) for x in (await _line(c, env, st, pid))["coming"]] == [(t["number"], 4, True)]
        assert (await _approve(c, env, st))["status"] == "approved"
        assert await _have(env, pid) == (5, 24)

        # 3 came of 1: 2 wait for a decision, and a count of the shelf has them.
        late = await _receive(c, env, late, 3, in_count=False)
        st = await _open(c, env, warehouse_id=str(env["b"]))
        assert late["status"] == "short" and await said(27) == [(late["number"], 2, False)]
    await _books_agree(env)


async def test_taken_back_after_the_source_counted_them_on_its_shelf(env):
    async with _client() as c:
        t = await _send(c, env, {env["product"]: 4})
        await _count(env, c, {env["product"]: 10})  # they never left
        await _back(c, env, t, ok=409)
        await _back(c, env, t, in_count=True)
    assert await _have(env) == (10, 20)
    await _books_agree(env)


async def test_products_not_counted_yet_and_services(env):
    async with _client() as c:
        pid = await _add(env, c, "كابل")
        await _sell(env, c, pid, 1)  # sold before anyone counted it, so what is left isn't known
        await _arrive(env, pid, MovementType.purchase, 5)
        assert await _known(env, pid) is None
        await _send(c, env, {pid: 6}, ok=400)  # more than what is recorded there; up to it may go
        t = await _send(c, env, {pid: 1})
        await _back(c, env, t)
        service = await _add(env, c, "تركيب", kind="service")
        await _send(c, env, {service: 1}, ok=400)
        # A selling branch that never counted it receives it, and still doesn't know how many it has.
        await _sell(env, c, pid, 1, branch="b")
        await _count(env, c, {pid: 5})
        await _receive(c, env, await _send(c, env, {pid: 2}))
        assert await _have(env, pid) == (3, None)


async def test_a_product_in_batches_arrives_in_the_same_ones(env, monkeypatch):
    from app.framework import hooks

    came, real = [], hooks.emit

    async def emit(event, db, *, movement=None, inbound=False, lot=None, **more):
        if event != "inventory.after_movement":
            return await real(event, db, **more)
        if not inbound and lot is None:  # goes out of two batches, the first to expire first
            return [[{"batch_number": "L-1", "expiry_date": "2027-01-31", "unit_cost": 60.0, "qty": D(3)},
                     {"batch_number": "L-2", "expiry_date": None, "unit_cost": None, "qty": movement.qty - 3}]]
        came.append((str(movement.movement_type).split(".")[-1], (lot or {}).get("batch_number"), movement.qty))
        return []

    monkeypatch.setattr(hooks, "emit", emit)
    async with _client() as c:
        t = await _send(c, env, {env["product"]: 5})
        assert [(x["batch_number"], x["expiry_date"], x["sent"]) for x in t["lines"]] == [("L-1", "2027-01-31", "3.000"), ("L-2", None, "2.000")]
        t = await _receive(c, env, t, 3, 1)
        await _decide(c, env, t, "lost", line=1, responsible="nobody")
    assert came == [("transfer_in", "L-1", 3), ("transfer_in", "L-2", 1), ("transfer_in", "L-2", 1), ("adjustment_out", "L-2", 1)]


async def test_what_is_refused_while_goods_are_on_the_way(env):
    async with _client() as c:
        h = env["h"]["manager"]
        t = await _send(c, env, {env["product"]: 10})
        await _count(env, c, {env["product"]: 0}, branch="b")
        for branch in ("a", "b"):
            r = await c.put(f"/stock/warehouses/{env[branch]}", headers=h, json={"is_active": False})
            assert r.status_code == 409 and "في الطريق" in r.json()["detail"], r.text
        r = await c.put(f"/products/{env['product']}", headers=h, json={"kind": "service"})
        assert r.status_code == 409, r.text
        value = (await c.get("/stock/valuation", params={"warehouse_id": str(env["a"])}, headers=h)).json()
        assert (D(value["on_the_way"]), D(value["total_cost_value"])) == (600, 0)
        r = await c.get("/export/stock", headers=h)
        rows = list(load_workbook(BytesIO(r.content)).active.iter_rows(values_only=True))
        head = next(i for i, x in enumerate(rows) if "في الطريق لفرع تاني" in x)
        names = {x[rows[head].index("الفرع")]: x[rows[head].index("في الطريق لفرع تاني")] for x in rows[head + 1:] if x[0] == "صنف مخزن"}
        assert names == {"المخزن أ": 10, "المخزن ب": 0}
        low = (await c.get("/stock/low-stock", params={"warehouse_id": str(env["a"])}, headers=h)).json()
        assert {r["state"] for r in low if r["product_id"] == str(env["product"])} <= {"out_here"}  # the shop isn't out of it
        await _back(c, env, t)


async def test_every_step_is_in_the_audit_trail_named_and_with_its_branch(env):
    from app.activities.general.modules.inventory.transfers import service as s
    from app.platform.audit.actions import action_of

    kinds = (s.SENT_ALL, s.MOVED, s.ARRIVED_ALL, s.ARRIVED_PART, s.ARRIVED_SHORT, s.TOOK_BACK, s.FOUND, s.STAYED, s.LOST, s.SENT_MORE, s.MISCOUNTED)
    assert [k for k in kinds if action_of("transfer", k) is None] == []
    async with _client() as c:
        t = await _receive(c, env, await _send(c, env, {env["product"]: 1}))
        rows = await _sql(env, "SELECT action_type, branch_id FROM audit_log WHERE entity_type = 'transfer' AND entity_id = :t ORDER BY created_at", t=uuid.UUID(t["id"]))
        assert [tuple(r) for r in rows] == [("sent", env["a"]), ("received", env["b"])]


async def test_one_step_can_be_cancelled_and_one_that_was_received_is_sent_back(env):
    async with _client() as c:
        h = env["h"]["manager"]

        async def paper(t):
            return (await _sql(env, "SELECT id FROM archived_documents WHERE ref_id = :r", r=uuid.UUID(t["id"])))[0].id

        moved = await _send(c, env, {env["product"]: 3}, who="manager", arrived=True)
        assert moved["status"] == "received" and await _have(env) == (7, 23)
        r = await c.post(f"/operations/{await paper(moved)}/cancel", headers=h, json={"reason": "غلط"})
        assert r.status_code == 200 and await _have(env) == (10, 20), r.text
        assert (await _call(c, env, "GET", f"/{moved['id']}"))["status"] == "cancelled"
        # One that someone received there is sent back as a new transfer, not cancelled.
        t = await _receive(c, env, await _send(c, env, {env["product"]: 1}))
        assert (await c.post(f"/operations/{await paper(t)}/cancel", headers=h, json={})).status_code == 409


async def test_a_branchs_request_is_sent_and_then_received(env):
    async with _client() as c:
        h = env["h"]["manager"]
        r = await c.post("/operations/stock-request", headers=h, json={"from_warehouse_id": str(env["a"]), "to_warehouse_id": str(env["b"]),
                                                                       "items": [{"product_id": str(env["product"]), "qty": "4"}]})
        doc = r.json()
        assert (await c.post(f"/operations/stock-requests/{doc['id']}/approve", headers=h)).status_code == 200
        r = await c.post(f"/operations/stock-requests/{doc['id']}/fulfil", headers=env["h"]["storekeeper"], json={"arrived": False, "carrier": "سيد"})
        assert r.status_code == 200 and await _have(env) == (6, 20), r.text
        t = (await _call(c, env, "GET", "?state=open", "cashier"))["items"][0]
        assert (t["request_number"], t["carrier"]) == (doc["doc_number"], "سيد")
        await _receive(c, env, await _call(c, env, "GET", f"/{t['id']}", "cashier"))
        assert await _have(env) == (6, 24)


async def test_a_movement_says_which_transfer_it_belongs_to(env):
    """For the screen to write its note in the reader's language; a note someone typed on another movement names none."""
    h, a = env["h"]["manager"], str(env["product"])
    async with _client() as c:
        await _count(env, c, {env["product"]: 9})
        t = await _receive(c, env, await _send(c, env, {env["product"]: 2}))
        for path in ("/stock/movements", f"/products/{a}/movements"):
            rows = (await c.get(path, params={"product_id": a}, headers=h)).json()["items"]
            said = {m["movement_type"]: m["transfer_number"] for m in rows if m["ref_type"] == "dispatch"}
            assert said == {"transfer_out": t["number"], "transfer_in": t["number"]}, path
            assert {m["transfer_number"] for m in rows if m["ref_type"] != "dispatch"} == {None}, path
