"""Discounts at the till: who may give one (`sales:discount`), how much (a maximum per role), and that
it reaches the invoice, the drawer, the receipt, the shift and the reports.

On the old code any cashier could take anything off, up to the whole sale, while the setting
`allow_manual_discount` was on (the default); the till only didn't offer it."""
import os
import re
import uuid
from decimal import Decimal

import pytest

from app.platform.auth.security import create_access_token
from app.platform.tenancy.context import current_tenant_id
from tests.test_ready_sales_pos import _body, _client, _env, _setting, _sql
from tests.test_reporting import _range

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
D = Decimal


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


def _sale(env, qty="1", price="100", line="0", whole="0", **kw) -> dict:
    body = _body(env, qty=qty, price=price, discount_amount=whole, **kw)
    body["items"][0]["discount"] = line
    return body


async def _admin(env) -> dict:
    """The owner: a standard admin (their user is made here; the fixture has a manager and cashiers)."""
    uid = uuid.uuid4()
    await _sql(env, "INSERT INTO users (id, tenant_id, username, full_name, role, password_hash, is_active, is_manager, all_branches) "
                    "VALUES (:i, :t, :n, 'المالك', 'admin', 'x', true, true, true)", i=uid, t=env["tid"], n=f"own{uid.hex[:6]}")
    await _sql(env, "INSERT INTO user_role_assignments (id, user_id, role_id, is_active, tenant_id) "
                    "SELECT gen_random_uuid(), :u, id, true, :t FROM sys_roles WHERE code = 'admin' AND tenant_id IS NULL",
               u=uid, t=env["tid"])
    return {"Authorization": "Bearer " + create_access_token({"sub": str(uid), "tid": str(env["tid"])})}


async def _set(c, headers, limits: dict):
    return await c.put("/settings/values", json={"values": {f"sales.discount_limits@{code}": v for code, v in limits.items()}}, headers=headers)


async def _limits(c, env, **limits):
    r = await _set(c, await _admin(env), limits)
    assert r.status_code == 200, r.text
    return {name.partition("@")[2]: v for name, v in r.json()["values"].items() if name.startswith("sales.discount_limits@")}


async def _post(c, env, who="cashier", **kw):
    return await c.post("/sales", json=_sale(env, **kw), headers=env["h"][who])


async def test_a_cashier_gives_no_discount_until_the_shop_sets_a_maximum():
    env = await _env()
    async with _client() as c:
        h = env["h"]["cashier"]
        assert (await c.get("/sales/discount-limit", headers=h)).json() == {"percent": "0"}
        for kw in ({"line": "1"}, {"whole": "1"}):
            r = await _post(c, env, **kw)
            assert r.status_code == 400 and "دورك لا يسمح بالخصم" in r.json()["detail"], r.text
        assert (await c.get("/sales/discount-limit", headers=env["h"]["manager"])).json() == {"percent": "100"}
        assert (await _limits(c, env, cashier=10))["cashier"] == 10
        assert (await c.get("/sales/discount-limit", headers=h)).json() == {"percent": "10"}


async def test_the_maximum_holds_for_a_line_and_for_the_whole_sale():
    env = await _env()
    async with _client() as c:
        await _limits(c, env, cashier=10)
        for kw, ok in (({"line": "10"}, True), ({"line": "10.01"}, False), ({"whole": "10"}, True), ({"whole": "10.01"}, False),
                       ({"line": "5", "whole": "5"}, True), ({"line": "10", "whole": "0.01"}, False)):
            r = await _post(c, env, **kw)
            assert r.status_code == (200 if ok else 400), (kw, r.text)
        # 10% of 89.8975 is 8.99 to the piastre: never refused for a fraction of one.
        await _sql(env, "UPDATE products SET retail_price = 38.50 WHERE id = :p", p=env["product"])
        assert (await _post(c, env, qty="2.335", price="38.50", line="8.99")).status_code == 200
        assert (await _post(c, env, qty="2.335", price="38.50", line="9.00")).status_code == 400


async def test_a_manager_may_give_a_whole_line_away():
    env = await _env()
    await _sql(env, "UPDATE products SET retail_price = 38.50 WHERE id = :p", p=env["product"])
    async with _client() as c:
        boss = env["h"]["manager"]
        await c.post("/shifts/open", json={"warehouse_id": str(env["wh"]), "initial_amount": "0"}, headers=boss)
        r = await _post(c, env, who="manager", qty="2.335", price="38.50", line="89.90")
        assert r.status_code == 200 and D(r.json()["net_total"]) == 0, r.text
        assert (await _post(c, env, who="manager", line="38.51", price="38.50")).status_code == 422


async def test_the_permission_and_the_setting_both_stop_it():
    env = await _env()
    async with _client() as c:
        await _limits(c, env, cashier=10)
        await _setting(env, "sales", allow_manual_discount=False)
        assert (await _post(c, env, line="5")).status_code == 400
        await _setting(env, "sales", allow_manual_discount=True)
        # A cashier whose permissions were edited has a role of their own: it follows the cashiers' maximum
        # until it has one, and none without the permission.
        rid = uuid.uuid4()
        code = f"cashier-{str(env['cashier'])[:8]}"
        await _sql(env, "INSERT INTO sys_roles (id, tenant_id, code, name, name_en, is_system, is_clinical, grants) VALUES "
                        "(:r, :t, :c, 'كاشير', 'Cashier', false, false, '[\"pos\", \"sales\", \"shifts\", \"sales:discount\"]')",
                   r=rid, t=env["tid"], c=code)
        await _sql(env, "UPDATE user_role_assignments SET role_id = :r WHERE tenant_id = :t AND user_id = :u",
                   r=rid, t=env["tid"], u=env["cashier"])
        await _sql(env, "UPDATE users SET active_role_id = :r WHERE id = :u", r=rid, u=env["cashier"])
        assert (await _post(c, env, line="10")).status_code == 200
        await _limits(c, env, **{code: 2.5})
        assert (await _post(c, env, line="2.50")).status_code == 200
        assert (await _post(c, env, line="2.51")).status_code == 400
        await _sql(env, "UPDATE sys_roles SET grants = '[\"pos\", \"sales\", \"shifts\"]' WHERE id = :r", r=rid)
        assert (await _post(c, env, line="1")).status_code == 400


async def test_a_quotations_discount_follows_the_same_rule():
    env = await _env()
    async with _client() as c:
        h = env["h"]["cashier"]
        await _limits(c, env, cashier=10)
        q = await c.post("/sales/quotations", json=_sale(env, line="10"), headers=h)
        assert q.status_code == 200, q.text
        sid = q.json()["id"]
        assert (await c.put(f"/sales/{sid}", json={"discount_amount": "1"}, headers=h)).status_code == 400
        assert (await c.put(f"/sales/{sid}", json={"discount_amount": "40"}, headers=env["h"]["manager"])).status_code == 200
        # What the manager agreed is sold as agreed, by the cashier.
        done = await c.post(f"/sales/{sid}/confirm-quotation", json={"destination": "drawer"}, headers=h)
        assert done.status_code == 200 and D(done.json()["net_total"]) == D("50"), done.text


async def test_only_who_manages_users_sets_maximums_and_never_above_their_own():
    env, other = await _env(), await _env()
    async with _client() as c:
        for who in ("cashier", "manager"):  # changing settings isn't enough: a limit is part of a role
            assert (await _set(c, env["h"][who], {"cashier": 5})).status_code == 403
        boss = await _admin(env)
        # Only a role that may give discounts has a limit: a storekeeper has no field, nor has a role that isn't there.
        limits = await _limits(c, env)
        assert {"admin", "manager", "cashier"} <= limits.keys() and "storekeeper" not in limits
        for nobody in ("nobody", "storekeeper"):
            assert (await _set(c, boss, {nobody: 5})).status_code == 403
        for bad in (-1, 101, "abc", 1.234):
            r = await _set(c, boss, {"cashier": bad})
            assert r.status_code == 422 and "sales.discount_limits@cashier" in r.json()["problems"], r.text
        assert (await _set(c, boss, {"admin": 20})).status_code == 200
        r = await _set(c, boss, {"cashier": 30, "manager": 10})
        assert r.status_code == 422 and list(r.json()["problems"]) == ["sales.discount_limits@cashier"], r.text
        assert (await _set(c, boss, {"cashier": 5})).status_code == 200
        limits = await _limits(c, env)
        assert (limits["cashier"], limits["admin"], limits["manager"]) == (5, 20, 100)
        assert (await c.get("/sales/discount-limit", headers=other["h"]["cashier"])).json() == {"percent": "0"}
        log = await _sql(env, "SELECT details FROM audit_log WHERE entity_type = 'settings' ORDER BY created_at")
        assert len(log) == 2 and "sales.discount_limits@cashier" in str(log[1])


async def test_the_receipts_words_and_the_limits_are_saved_apart():
    # Two things sales keeps elsewhere: changing one leaves the other as it was.
    env = await _env()
    async with _client() as c:
        boss = await _admin(env)
        assert (await c.put("/settings/values", json={"values": {"sales.header_note": "أهلاً"}}, headers=boss)).status_code == 200
        await _limits(c, env, cashier=10)
        values = (await c.get("/settings/pages", headers=boss)).json()["values"]
        assert values["sales.header_note"] == "أهلاً" and values["sales.discount_limits@cashier"] == 10


async def test_it_reaches_the_drawer_the_shift_the_reports_and_comes_back_with_a_return():
    env = await _env()
    async with _client() as c:
        h, boss = env["h"]["cashier"], env["h"]["manager"]
        await _limits(c, env, cashier=20)
        sale = (await _post(c, env, qty="2", line="20", whole="10", shift_id=str(env["shift"]))).json()  # 200 - 20 - 10
        assert D(sale["net_total"]) == D("170") and D(sale["items"][0]["discount"]) == D("20")
        shift = (await c.get(f"/shifts/{env['shift']}/summary", headers=h)).json()
        assert D(shift["discounts_total"]) == D("30") and D(shift["sales_total"]) == D("170")
        assert D(shift["expected_balance"]) == D("1170")  # what is really in the drawer
        day = (await c.get("/reports/sales/daily", headers=boss)).json()
        assert D(day["discounts_total"]) == D("30") and D(day["total_sales"]) == D("170")
        by = (await c.get("/reports/sales/by-cashier", params=_range(), headers=boss)).json()
        assert [D(x["discounts_total"]) for x in by] == [D("30")]
        # Half comes back: half the money, and half the discount is no longer given.
        half = {"items": [{"product_id": str(env["product"]), "qty": "1"}]}
        assert (await c.post(f"/sales/{sale['id']}/partial-return", json=half, headers=h)).status_code == 200
        day = (await c.get("/reports/sales/daily", headers=boss)).json()
        assert D(day["discounts_total"]) == D("15") and D(day["total_sales"]) == D("85")
        token = (await c.post("/auth/print-token", json={}, headers=h)).json()["token"]
        for path in ("receipt", "sale"):
            page = await c.get(f"/print/{path}/{sale['id']}", params={"token": token})
            assert page.status_code == 200, path
            text = page.text.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
            said = " ".join(re.sub(r"<[^>]+>", " ", text[text.index("<body"):]).split())
            # A roll says the line's share beside its price and takes both discounts off in one row; A4 has a row for each.
            for part in ("خصم 10% 180.00", "قبل الخصم 200.00 الخصم −30.00") if path == "receipt" else ("−20.00 10% 180.00", "خصم على الأصناف −20.00 خصم على الفاتورة −10.00"):
                assert part in said, (path, said)
            assert "الإجمالي 170.00" in said, (path, said)


async def test_the_migration_gives_the_permission_to_roles_that_sell_and_to_no_other():
    from sqlalchemy import text

    from app.db.base import AsyncSessionLocal
    from app.db.migrations import MIGRATIONS

    env = await _env()
    for code, grants in (("ws-till", '["pos"]'), ("ws-desk", '["customers"]')):
        await _sql(env, "INSERT INTO sys_roles (id, tenant_id, code, name, name_en, is_system, is_clinical, grants) "
                        "VALUES (gen_random_uuid(), :t, :c, :c, :c, false, false, CAST(:g AS jsonb))", t=env["tid"], c=code, g=grants)
    async with AsyncSessionLocal() as s:
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        for _ in range(2):  # a second run changes nothing
            await s.execute(text(dict(MIGRATIONS)["v182_sales_discount"]))
        await s.commit()
    rows = dict(tuple(r) for r in await _sql(env, "SELECT code, grants FROM sys_roles WHERE tenant_id = :t AND code LIKE 'ws-%'", t=env["tid"]))
    assert rows == {"ws-till": ["pos", "sales:discount"], "ws-desk": ["customers"]}
