"""Asking another branch for goods: approved with less or refused with a reason, whoever asked is told, and nobody
learns another branch's stock from it."""
import uuid

import pytest

from tests.test_c_stock_pur import cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_product_counting import _add, _client, _count, _known, _shop, _sql

URL = "/operations/stock-requests"


@pytest.fixture
async def env():
    """The cashier works in both branches, the storekeeper in A only; here he asks B, which has 20, for goods."""
    return await _shop()


async def _ask(c, env, items: dict, who="storekeeper") -> str:
    r = await c.post("/operations/stock-request", headers=env["h"][who], json={"from_warehouse_id": str(env["b"]), "to_warehouse_id": str(env["a"]),
                     "items": [{"product_id": str(p), "qty": str(q)} for p, q in items.items()]})
    assert r.status_code == 200, r.text
    return r.json()["id"]


async def _do(c, env, doc, action="", who="manager", ok=200, **body):
    r = await c.request("POST" if action else "GET", f"{URL}/{doc}{action}", headers=env["h"][who], json=body or None)
    assert r.status_code == ok, r.text
    return r.json()


async def _told(c, env, who="storekeeper") -> list[dict]:
    return [n for n in (await c.get("/notifications", headers=env["h"][who])).json()["items"] if n["type"].startswith("request_")]


async def test_approved_with_less_is_the_most_that_can_be_sent_and_the_asker_is_told(env):
    pid = str(env["product"])
    async with _client() as c:
        other = await _add(env, c, "كيبورد")
        await _count(env, c, {other: 9}, branch="b")
        doc = await _ask(c, env, {pid: 12, other: 3})
        await _do(c, env, doc, "/approve", ok=400, items=[{"product_id": pid, "qty": "13"}])
        await _do(c, env, doc, "/approve", ok=400, items=[{"product_id": str(uuid.uuid4()), "qty": "1"}])
        await _do(c, env, doc, "/approve", ok=400, items=[{"product_id": pid, "qty": "0"}])  # nothing at all is a refusal
        await _do(c, env, doc, "/approve", items=[{"product_id": pid, "qty": "5"}, {"product_id": other, "qty": "0"}])
        [told] = await _told(c, env)
        assert (told["type"], told["link"]) == ("request_lowered", f"/inventory/transfers/requests/{doc}")
        assert "صنفين" in told["body"] and "2 products" in told["body_en"]
        seen = await _do(c, env, doc, who="storekeeper")
        assert [(float(x["asked"]), float(x["approved"])) for x in seen["lines"]] == [(12, 5), (3, 0)]
        await _do(c, env, doc, "/fulfil", ok=400, items=[{"product_id": pid, "qty": "6"}])
        await _do(c, env, doc, "/fulfil")
        assert (await _known(env, env["product"]), await _known(env, env["product"], "b")) == (15, 15)
        whole = await _ask(c, env, {pid: 2})
        await _do(c, env, whole, "/approve")
        assert len(await _told(c, env)) == 1  # approved as asked: nothing to tell


async def test_refused_with_a_reason_the_asker_reads(env):
    async with _client() as c:
        doc = await _ask(c, env, {env["product"]: 4})
        await _do(c, env, doc, "/cancel", ok=400)
        await _do(c, env, doc, "/cancel", ok=400, reason="  ")
        await _do(c, env, doc, "/cancel", reason="محجوزة لحد يوم الحد")
        [told] = await _told(c, env)
        assert told["type"] == "request_refused" and "محجوزة لحد يوم الحد" in told["body"]
        seen = await _do(c, env, doc, who="storekeeper")
        assert (seen["refused"], seen["reason"], seen["answered_by"], seen["may"]["cancel"]) == (True, "محجوزة لحد يوم الحد", "manager", False)
        # Taken back by who made it, also once approved: no reason, no message, and not a refusal.
        mine = await _ask(c, env, {env["product"]: 1})
        await _do(c, env, mine, "/approve")
        await _do(c, env, mine, "/cancel", who="storekeeper")
        assert (await _do(c, env, mine))["refused"] is False and len(await _told(c, env)) == 1


async def test_nobody_learns_another_branchs_stock(env):
    pid = str(env["product"])

    async def enough(c, who, qty, product=pid):
        r = await c.post(f"{URL}/enough", headers=env["h"][who], json={"warehouse_id": str(env["b"]), "items": [{"product_id": product, "qty": qty}]})
        assert r.status_code == 200, r.text
        return r.json()

    async with _client() as c:
        assert await enough(c, "storekeeper", 5) == []  # he doesn't read B
        assert await enough(c, "manager", 20) == [{"product_id": pid, "enough": True}]  # yes or no, never how many
        assert await enough(c, "manager", 21) == [{"product_id": pid, "enough": False}]
        assert await enough(c, "manager", 1, await _add(env, c, "سماعة")) == []  # not counted there: nobody knows
        doc = await _ask(c, env, {pid: 4})
        his, boss = await _do(c, env, doc, who="storekeeper"), await _do(c, env, doc)
        assert his["lines"][0]["available"] is None and his["may"] == {"answer": False, "cancel": True, "prepare": False}
        assert float(boss["lines"][0]["available"]) == 20 and boss["may"]["answer"] is True
        await _sql(env, "DELETE FROM user_warehouses WHERE user_id = :u", u=env["users"]["storekeeper"])
        await _do(c, env, doc, who="storekeeper", ok=404)
