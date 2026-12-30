"""The branches' page (Settings › Branches and stores): who works in each, what the plan has, and a branch's own
address and phone, which head its papers in place of the shop's."""
import json
import os
import uuid

import pytest

from app.db.base import AsyncSessionLocal
from app.platform.auth.services.branches import branches_of_users
from app.platform.tenancy.context import bind_tenant
from tests.test_c_stock_pur import _client, _env, _exec, _rows, cleanup_db_connections  # noqa: F401
from tests.test_print_receipt import _till

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


async def _all(env, sql: str) -> list[tuple]:
    return [tuple(row.values()) for row in await _rows(env, sql, t=env["tenant_id"])]


async def _branches(c, env, who="manager") -> dict:
    r = await c.get("/inventory/branches", headers=env["h"][who])
    assert r.status_code == 200, r.text
    return r.json()


async def _plan(env, plan):
    await _exec(env, "UPDATE tenants SET plan = :p WHERE id = :t", p=plan)


async def test_each_branch_says_who_works_there_and_what_it_holds():
    env = await _env()
    await _plan(env, "enterprise")
    names = dict(await _all(env, "SELECT id, COALESCE(NULLIF(full_name, ''), username) FROM users WHERE tenant_id = :t"))
    here = {row[0] for row in await _all(env, "SELECT uw.user_id FROM user_warehouses uw JOIN warehouses w ON w.id = uw.warehouse_id"
                                               " WHERE w.tenant_id = :t AND w.name = (SELECT min(name) FROM warehouses WHERE tenant_id = :t)")}
    async with _client() as c:
        got = await _branches(c, env)
        for who in ("cashier", "storekeeper"):
            assert (await c.get("/inventory/branches", headers=env["h"][who])).status_code == 403
        # Whoever was stopped doesn't work there any more.
        gone = next(iter(here))
        await _exec(env, "UPDATE users SET is_active = false WHERE id = :u", u=gone)
        left = [name for b in (await _branches(c, env))["branches"] for name in b["people"]]
    first, second = sorted(got["branches"], key=lambda b: b["name"])
    everywhere = {row[0] for row in await _all(env, "SELECT id FROM users WHERE tenant_id = :t AND all_branches")}
    assert set(first["people"]) == {names[i] for i in here | everywhere} and set(second["people"]) >= {names[i] for i in everywhere}
    held = dict(await _all(env, "SELECT warehouse_id, count(*) FROM stock_balances WHERE tenant_id = :t AND qty <> 0 GROUP BY 1"))
    assert {b["id"]: b["stock"] for b in got["branches"]} == {b["id"]: held.get(uuid.UUID(b["id"]), 0) for b in got["branches"]}
    assert names[gone] in first["people"] and names[gone] not in left and left
    assert got["limit"] is None and not any(b["open_shift"] for b in got["branches"])


async def test_a_branch_is_added_without_a_code_and_counts_in_the_plan():
    env = await _env()
    await _plan(env, "enterprise")
    async with _client() as c:
        made = [(await c.post("/stock/warehouses", headers=env["h"]["manager"], json={"name": name, "warehouse_type": "showroom", "phone": " 062 333 4444 "})).json()
                for name in ("فرع المنشية", "فرع الأربعين")]
        assert len({m["code"] for m in made}) == 2 and all(m["code"].startswith("WH") for m in made)
        got = next(b for b in (await _branches(c, env))["branches"] if b["id"] == made[0]["id"])
        assert (got["phone"], got["address"], got["is_active"]) == ("062 333 4444", "", True)
        # A code that is given is still kept, and still one of a kind.
        for status in (200, 409):
            assert (await c.post("/stock/warehouses", headers=env["h"]["manager"], json={"code": "X1", "name": "ب"})).status_code == status
        url = f"/stock/warehouses/{made[0]['id']}"
        wrong = await c.put(url, headers=env["h"]["manager"], json={"phone": "كلّمنا", "name": "غيره"})
        assert wrong.status_code == 422 and set(wrong.json()["problems"]["phone"]) == {"ar", "en"}
        assert (await c.put(url, headers=env["h"]["manager"], json={"address": "١٢ شارع الجيش", "is_active": False})).status_code == 200
        last = (await _branches(c, env))["branches"][-1]  # stopped ones are last
        assert (last["name"], last["address"], last["is_active"]) == ("فرع المنشية", "١٢ شارع الجيش", False)
        await _plan(env, "pro")
        assert (await _branches(c, env))["limit"] == 3


async def test_a_branchs_own_address_heads_its_papers():
    env = await _till()
    headers = env["headers"]
    await _exec(env, "INSERT INTO store_settings (id, tenant_id, key, value) VALUES (:i, :t, 'store_address', 'عنوان المحل')", i=uuid.uuid4())
    await _exec(env, "UPDATE tenants SET active_modules = :m WHERE id = :t", m=json.dumps(["core", "inventory", "sales", "pos", "finance", "contacts"]))
    async with _client() as c:
        async def papers() -> list[str]:
            """The till's receipt and the A4 document, of the sale and of its return, in either language."""
            out = []
            for sale in (env["sale"], env["return"]):
                for paper, lang in (("receipt", "ar"), ("receipt", "en"), ("document", "ar"), ("document", "en")):
                    r = await c.get(f"/sales/{sale}/{paper}", params={"token": env["print"], "lang": lang})
                    assert r.status_code == 200, r.text
                    out.append(r.text)
            return out

        for page in await papers():
            assert "عنوان المحل" in page and "01000000000" in page
        for change, there, gone in (
                ({"address": "فرع: ميدان الأربعين"}, ("فرع: ميدان الأربعين", "01000000000"), ("عنوان المحل",)),
                ({"phone": "062 333 4444"}, ("فرع: ميدان الأربعين", "062 333 4444"), ("عنوان المحل", "01000000000")),
                ({"address": "", "phone": ""}, ("عنوان المحل", "01000000000"), ("ميدان الأربعين", "062 333 4444"))):
            r = await c.put(f"/stock/warehouses/{env['warehouse2_id']}", headers=headers, json=change)
            assert r.status_code == 200, r.text
            for page in await papers():
                assert all(x in page for x in there) and not any(x in page for x in gone), change
        # Another branch's papers are none of its business.
        await c.put(f"/stock/warehouses/{env['warehouse_id']}", headers=headers, json={"address": "فرع تاني"})
        assert not any("فرع تاني" in page for page in await papers())


async def test_every_list_of_branches_is_in_the_order_of_their_numbers():
    """Twenty branches came as 1, 10, 11, 2: a list nobody could find a branch in."""
    env = await _env()
    await _plan(env, "enterprise")
    await _exec(env, "DELETE FROM user_warehouses WHERE user_id = :u", u=env["users"]["cashier"])
    for n in (10, 2, 1):
        w = uuid.uuid4()
        await _exec(env, "INSERT INTO warehouses (id, tenant_id, code, name, warehouse_type, is_active) VALUES (:w, :t, :c, :n, 'showroom', true)",
                    w=w, c=f"BR{n}", n=f"فرع {n}")
        await _exec(env, "INSERT INTO user_warehouses (user_id, warehouse_id) VALUES (:u, :w)", u=env["users"]["cashier"], w=w)
    want = ["فرع 1", "فرع 2", "فرع 10"]
    ours = lambda rows: [b["name"] for b in rows if b["name"] in want]  # noqa: E731
    async with _client() as c:
        for who in ("manager", "cashier"):
            r = await c.get("/stock/warehouses", headers=env["h"][who])
            assert r.status_code == 200 and ours(r.json()) == want, r.text
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        assert ours((await branches_of_users(s))[env["users"]["cashier"]]["branches"]) == want
