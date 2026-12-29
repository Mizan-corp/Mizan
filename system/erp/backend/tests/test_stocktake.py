"""A stocktake while it is open: entries from several devices, at the same time, sent again or late."""
import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from pathlib import Path

import pytest
from sqlalchemy.exc import DBAPIError

from tests.test_c_stock_pur import _balance, _client, _env, _exec, _rows, _scalar, cleanup_db_connections, pytestmark  # noqa: F401

URL = "/inventory/stocktakes"


async def _shop() -> dict:
    env = await _env()
    await _exec(env, "UPDATE sys_roles SET grants = grants || CAST('[\"inventory:approve_count\"]' AS jsonb) "
                     "WHERE tenant_id = :t AND code LIKE 'manager%'")
    return env


def _entry(env, qty="1", op="add", product="product", at=None, **more) -> dict:
    return {"id": str(uuid.uuid4()), "product_id": str(env[product]), "op": op, "qty": qty,
            "counted_at": (at or datetime.now(UTC)).isoformat(), **more}


async def _start(c, env, warehouse="a", **more):
    return await c.post(URL, headers=env["h"]["manager"],
                        json={"warehouse_id": str(env[warehouse]), "scope": "all", **more})


async def _open(c, env) -> str:
    r = await _start(c, env)
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def _send(c, env, st, *entries, who="storekeeper", sent_at=None):
    r = await c.post(f"{URL}/{st}/entries", headers=env["h"][who],
                     json={"sent_at": (sent_at or datetime.now(UTC)).isoformat(), "entries": list(entries)})
    assert r.status_code == 200, r.text
    return r.json()


async def _counted(c, env, st, product="product", who="storekeeper") -> dict:
    r = await c.get(f"{URL}/{st}/products", headers=env["h"][who])
    assert r.status_code == 200, r.text
    row = next(p for p in r.json()["products"] if p["id"] == str(env[product]))
    assert not {"cost_price", "retail_price", "current_qty", "qty", "expected"} & set(row)
    names = {str(u): k for k, u in env["users"].items()}
    return {names[u]: D(q) for u, q in row["counted"].items()}


async def test_entries_from_two_people_add_up_and_one_sent_twice_counts_once():
    env = await _shop()
    async with _client() as c:
        st = await _open(c, env)
        scan = _entry(env)
        first = await _send(c, env, st, scan, _entry(env))
        assert scan["id"] in first["saved"] and not first["refused"]
        assert scan["id"] in (await _send(c, env, st, scan))["saved"]  # the answer was lost, so it came again
        await _send(c, env, st, _entry(env, "7.5", "set"), who="manager")
        assert await _counted(c, env, st) == {"storekeeper": D(2), "manager": D("7.5")}
        await _send(c, env, st, _entry(env, "5", "set"))
        assert await _counted(c, env, st) == {"storekeeper": D(5), "manager": D("7.5")}
    assert await _balance(env, env["a"]) == D(10)  # counting changes no stock


async def test_the_same_entries_from_two_requests_at_once_are_kept_once():
    env = await _shop()
    async with _client() as c:
        st = await _open(c, env)
        batch = [_entry(env) for _ in range(20)]
        await asyncio.gather(*(_send(c, env, st, *batch) for _ in range(4)))
        assert await _counted(c, env, st) == {"storekeeper": D(20)}


async def test_one_open_stocktake_a_branch_even_when_two_start_at_once():
    env = await _shop()
    async with _client() as c:
        answers = await asyncio.gather(*(_start(c, env) for _ in range(3)), _start(c, env, "b"))
        assert sorted(r.status_code for r in answers) == [201, 201, 409, 409]
        assert sorted(r["number"] for r in await _rows(env, "SELECT number FROM stocktakes")) == [1, 2]


async def test_a_devices_wrong_clock_is_corrected():
    env = await _shop()
    async with _client() as c:
        st = await _open(c, env)
        behind = datetime.now(UTC) - timedelta(days=3)
        await _send(c, env, st, _entry(env, at=behind - timedelta(seconds=5)), sent_at=behind)
        started, at = (await _rows(env, "SELECT s.started_at, e.counted_at FROM stocktakes s JOIN stocktake_entries e "
                                        "ON e.stocktake_id = s.id"))[0].values()
        assert at == started  # five seconds before it was sent is before the stocktake began
        ahead = datetime.now(UTC) + timedelta(hours=2)
        late = _entry(env, at=ahead + timedelta(minutes=9))
        await _send(c, env, st, late, sent_at=ahead)
        assert await _scalar(env, "SELECT counted_at <= now() FROM stocktake_entries WHERE id = :i", i=late["id"])


async def test_a_recount_leaves_out_the_old_round_also_when_it_arrives_later():
    env = await _shop()
    async with _client() as c:
        st = await _open(c, env)
        await _send(c, env, st, _entry(env, "9", "set"))
        r = await c.post(f"{URL}/{st}/recount/{env['product']}", headers=env["h"]["manager"])
        assert r.json() == {"round": 1}
        await _send(c, env, st, _entry(env))  # still held by a phone that had no connection
        assert await _counted(c, env, st) == {}
        await _send(c, env, st, _entry(env, "4", "set", round=1))
        assert await _counted(c, env, st) == {"storekeeper": D(4)}
        assert await _scalar(env, "SELECT count(*) FROM stocktake_entries") == 3


async def test_after_cancelling_entries_are_kept_as_late_and_a_new_one_can_start():
    env = await _shop()
    async with _client() as c:
        st = await _open(c, env)
        await _send(c, env, st, _entry(env))
        assert (await c.post(f"{URL}/{st}/cancel", headers=env["h"]["manager"])).json()["status"] == "cancelled"
        late = _entry(env)
        answer = await _send(c, env, st, late)
        assert answer["late"] and answer["saved"] == [late["id"]]
        assert await _counted(c, env, st) == {"storekeeper": D(1)}
        assert (await c.post(f"{URL}/{st}/done", headers=env["h"]["storekeeper"])).status_code == 409
        assert (await _start(c, env)).status_code == 201


async def test_a_product_that_is_gone_is_refused_by_name_of_its_entry_and_the_rest_are_kept():
    env = await _shop()
    async with _client() as c:
        st = await _open(c, env)
        gone, kept = {**_entry(env), "product_id": str(uuid.uuid4())}, _entry(env)
        answer = await _send(c, env, st, gone, kept)
        assert answer["saved"] == [kept["id"]] and [x["id"] for x in answer["refused"]] == [gone["id"]]


async def test_who_said_they_are_done_and_counting_again_takes_it_back():
    env = await _shop()
    async with _client() as c:
        st = await _open(c, env)

        async def person():
            r = await c.get(f"{URL}/{st}", headers=env["h"]["manager"])
            return r.json()["people"][0]
        await _send(c, env, st, _entry(env))
        assert (await person())["done_at"] is None and (await person())["full_name"] == "storekeeper"
        assert (await c.post(f"{URL}/{st}/done", headers=env["h"]["storekeeper"])).status_code == 204
        assert (await person())["done_at"]
        await _send(c, env, st, _entry(env))
        assert (await person())["done_at"] is None


async def test_who_may_do_what():
    env = await _shop()
    async with _client() as c:
        st = await _open(c, env)
        body = {"warehouse_id": str(env["a"]), "scope": "all"}
        for who, start, look in (("storekeeper", 403, 200), ("cashier", 403, 403)):
            h = env["h"][who]
            assert (await c.post(URL, headers=h, json=body)).status_code == start
            assert (await c.get(f"{URL}/{st}/products", headers=h)).status_code == look
        for path in ("cancel", f"recount/{env['product']}"):
            assert (await c.post(f"{URL}/{st}/{path}", headers=env["h"]["storekeeper"])).status_code == 403
        other = (await _start(c, env, "b")).json()["id"]  # the storekeeper works in A only
        assert (await c.get(f"{URL}/{other}/products", headers=env["h"]["storekeeper"])).status_code == 403


async def test_another_workspace_sees_none_of_it():
    mine, theirs = await _shop(), await _shop()
    async with _client() as c:
        st = await _open(c, mine)
        assert (await c.get(f"{URL}/{st}", headers=theirs["h"]["manager"])).status_code == 404
    for table in ("stocktakes", "stocktake_entries", "stocktake_lines", "stocktake_people", "stocktake_products"):
        assert await _scalar(theirs, "SELECT relforcerowsecurity FROM pg_class WHERE relname = :n", n=table)


async def test_a_first_count_can_hold_no_difference():
    env = await _shop()
    async with _client() as c:
        st = await _open(c, env)
    with pytest.raises(DBAPIError):
        await _exec(env, "INSERT INTO stocktake_lines (stocktake_id, product_id, tenant_id, first, expected) "
                         "VALUES (:s, :p, :t, true, 0)", s=st, p=env["product"])


async def test_a_shops_own_role_gets_only_counting_and_only_when_it_could_correct_stock():
    from app.activities.general.modules.inventory import stocktake

    file = Path(stocktake.__file__).parents[1] / "migrations/20261228_01_stocktakes.sql"
    grant = "UPDATE sys_roles" + file.read_text().split("UPDATE sys_roles")[1]
    env = await _env()
    before = {"stock": ["inventory", "pos"], "sells": ["pos", "sales"], "moves": ["operations"], "counts": ["inventory", "inventory:count"]}
    for code, grants in before.items():
        await _exec(env, "INSERT INTO sys_roles (id, tenant_id, code, name, name_en, is_system, is_clinical, grants) "
                         "VALUES (gen_random_uuid(), :t, :c, :c, :c, false, false, CAST(:g AS jsonb))", c=code, g=json.dumps(grants))
    for _ in range(2):
        await _exec(env, grant)
        after = {r["code"]: r["grants"] for r in await _rows(env, "SELECT code, grants FROM sys_roles WHERE tenant_id = :t", t=env["tenant_id"])}
        assert {k: after[k] for k in before} == {**before, "stock": ["inventory", "pos", "inventory:count"]}
