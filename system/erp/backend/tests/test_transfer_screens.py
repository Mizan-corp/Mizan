"""What the transfers' screens read besides the transfer itself: its messages, its printed note, what a branch can
send, where a product is, and the menu's item, which comes with the second place."""
import json
import re

import pytest

from tests.test_c_stock_pur import cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_product_counting import _add, _client, _count, _shop, _sql
from tests.test_transfers import URL, _call, _decide, _receive, _send


@pytest.fixture
async def env():
    """10 of a product in A, 20 in B. The storekeeper works in A, the cashier in both."""
    return await _shop()


async def _told(c, env, who) -> list[dict]:
    items = (await c.get("/notifications", headers=env["h"][who])).json()["items"]
    return [n for n in items if n["type"].startswith("transfer_")]


async def test_who_receives_and_who_decides_get_one_message_for_each_event(env):
    async with _client() as c:
        other = await _add(env, c, "كيبورد")
        await _count(env, c, {other: 9})
        t = await _send(c, env, {env["product"]: 4, other: 2}, carrier="سيد")
        [coming] = await _told(c, env, "cashier")  # two products, one message
        assert (coming["type"], coming["link"]) == ("transfer_coming", f"{URL}/{t['id']}")
        assert "صنفين" in coming["body"] and "سيد" in coming["body"] and "2 products with" in coming["body_en"]
        # Not to who sent it, nor to a manager while the branch has someone to receive.
        assert not await _told(c, env, "storekeeper") and not await _told(c, env, "manager")
        t = await _receive(c, env, t, 3, 2)
        [short] = await _told(c, env, "manager")
        assert (short["type"], short["severity"], short["link"]) == ("transfer_difference", "warning", f"{URL}/{t['id']}")
        assert t["number"] in short["title"] and t["number"] in short["title_en"]
        assert len(await _told(c, env, "cashier")) == 1
        await _decide(c, env, t, "found")
        # With nobody named as taking them, the sentence has no gap; moved in one step, there is nothing to tell.
        await _send(c, env, {env["product"]: 1})
        assert "مع" not in (await _told(c, env, "cashier"))[0]["body"]
        await _send(c, env, {env["product"]: 1}, who="manager", arrived=True)
        assert len(await _told(c, env, "cashier")) == 2


async def test_the_note_that_goes_with_the_goods(env):
    async with _client() as c:
        mouse = await _add(env, c, "ماوس <b>", name_en="Mouse", cost_price="77.77")
        await _count(env, c, {mouse: 9})
        t = await _send(c, env, {mouse: 4}, carrier="سيد السواق")

        async def note(who="cashier", **more):
            token = (await c.post("/auth/print-token", headers=env["h"][who], json={})).json()["token"]
            return await c.get(f"{URL}/print/{t['id']}", params={"token": token, **more})
        ar, en, roll = await note(paper="A4"), await note(paper="A4", lang="en"), await note(paper="80mm")
        assert [r.status_code for r in (ar, en, roll)] == [200, 200, 200], ar.text + roll.text
        assert ar.headers["cache-control"] == "private, no-store"
        for page in (ar, roll):
            assert all(x in page.text for x in (t["number"], "ماوس &lt;b&gt;", "سيد السواق", "إذن تحويل بضاعة", "اتبعت", "وصل"))
        assert "Mouse" in en.text and "Transfer note" in en.text and "Arrived" in en.text
        assert "@page" in roll.text and "80mm" in roll.text and "80mm" not in ar.text
        # A driver carries it: no cost and no price on any of them.
        assert not any(x in page.text for page in (ar, en, roll) for x in ("77.77", "100.00"))
        # Of neither branch, it doesn't exist; without the permission, it is refused.
        await _sql(env, "DELETE FROM user_warehouses WHERE user_id = :u", u=env["users"]["cashier"])
        assert (await note()).status_code == 404
        await _sql(env, "UPDATE sys_roles SET grants = CAST(:g AS jsonb) WHERE id IN (SELECT role_id FROM user_role_assignments WHERE user_id = :u)",
                   g=json.dumps(["pos"]), u=env["users"]["cashier"])
        assert (await note()).status_code == 403


async def test_the_note_names_who_sent_and_everyone_who_received(env):
    async with _client() as c:
        async def signed(t, who="manager"):
            """The names over the note's sender and receiver, on A4 and on the roll."""
            token = (await c.post("/auth/print-token", headers=env["h"][who], json={})).json()["token"]
            a4, roll = [(await c.get(f"{URL}/print/{t['id']}", params={"token": token, "paper": p})).text for p in ("A4", "80mm")]
            names = [re.search(label + r'<b dir="auto">([^<]*)</b>', a4)[1] for label in ("اللي بعت", "اللي استلم في الفرع")]
            for label, name in zip(("اللي بعت", "اللي استلم في الفرع"), names, strict=True):
                assert (f"{label}: <bdi>{name}</bdi>" if name != "&nbsp;" else f"{label}</p>") in roll
            return names

        boss, clerk, keeper = [(await _sql(env, "SELECT full_name FROM users WHERE id = :u", u=env["users"][w]))[0][0] for w in ("manager", "cashier", "storekeeper")]
        t = await _send(c, env, {env["product"]: 4})
        assert await signed(t) == [keeper, "&nbsp;"]  # on the way: left for a pen
        t = await _receive(c, env, t, 1, who="cashier", more_coming=True)
        t = await _receive(c, env, t, who="manager")
        assert await signed(t) == [keeper, f"{clerk}، {boss}"]
        # The same person at both ends is named at both, in one step or in two.
        t = await _send(c, env, {env["product"]: 1}, who="manager", arrived=True)
        assert await signed(t) == [boss, boss] and [(e["kind"], e["by"]) for e in t["events"]] == [("moved", boss)]
        t = await _receive(c, env, await _send(c, env, {env["product"]: 1}, who="manager"), who="manager")
        assert await signed(t) == [boss, boss] and [(e["kind"], e["by"]) for e in t["events"]] == [("sent", boss), ("received", boss)]


async def test_what_a_branch_can_send_and_where_a_product_is(env):
    pid = str(env["product"])
    async with _client() as c:
        new = await _add(env, c, "سماعة")
        got = {x["product_id"]: x for x in await _call(c, env, "POST", "/stock", "storekeeper", warehouse_id=str(env["a"]), product_ids=[pid, new])}
        assert (got[pid]["counted"], float(got[pid]["free"]), got[new]["counted"]) == (True, 10, False)
        await _call(c, env, "POST", "/stock", "storekeeper", 403, warehouse_id=str(env["b"]), product_ids=[pid])
        await _call(c, env, "POST", "/stock", "manager", 404, warehouse_id=pid, product_ids=[pid])  # no branch of this shop
        await _send(c, env, {pid: 4})
        whole = await _call(c, env, "GET", f"/where/{pid}")
        assert sorted(float(p["qty"]) for p in whole["places"]) == [6, 20] and float(whole["on_the_way"]) == 4 and float(whole["total"]) == 30
        # Who reads one branch learns nothing of the other, and is given no total to work it out from.
        his = await _call(c, env, "GET", f"/where/{pid}", "storekeeper")
        assert [p["id"] for p in his["places"]] == [str(env["a"])] and his["total"] is None
        assert (await _call(c, env, "GET", f"/where/{new}"))["places"][0]["qty"] is None  # not counted isn't zero
        await _call(c, env, "GET", f"/where/{env['a']}", ok=404)  # no product of this shop


async def test_the_list_says_what_is_missing(env):
    async with _client() as c:
        t = await _receive(c, env, await _send(c, env, {env["product"]: 4}), 3)
        [row] = (await _call(c, env, "GET", "?state=open"))["items"]
        assert row["id"] == t["id"] and float(row["gap"]["qty"]) == 1 and row["gap"]["extra"] is False


async def test_the_menu_has_transfers_from_the_second_place_on(env):
    async def paths(c, who):
        out = (await c.get("/settings/screens", headers=env["h"][who])).json()
        return {i["path"] for g in out["menu"] for i in g["items"]}

    async with _client() as c:
        assert URL in await paths(c, "manager") and URL in await paths(c, "storekeeper")
        await _sql(env, "UPDATE warehouses SET is_active = false WHERE id = :b", b=env["b"])
        assert URL not in await paths(c, "manager") and "/operations" in await paths(c, "manager")
