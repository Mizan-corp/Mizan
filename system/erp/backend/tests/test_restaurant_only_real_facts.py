"""The restaurant: only what the shop recorded, and only to whoever may see it.

Old code: opening a screen wrote six tables with 2,620 of open bills, four recipes, three waste
records and two kitchen orders into the shop's data; a printed bill listed three dishes nobody had
ordered, 12% service and a waiter who doesn't exist; a dish without a price was costed as if it sold
for 1; waste was signed by "the kitchen chef"; and any employee could do all of it.
"""
import os
import uuid

import pytest
from sqlalchemy import text

from app.db.base import AsyncSessionLocal
from app.platform.tenancy.context import current_tenant_id
from tests.test_route_security_sweep import _client, _user, _workspace

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")

R = "/modules/restaurant"
READS = ("/tables", "/recipes", "/waste", "/summary", "/kitchen-orders")
TABLES = ("restaurant_tables", "restaurant_recipes", "restaurant_recipe_items", "restaurant_waste_logs", "kitchen_tickets")


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


async def _sql(sql: str, **p):
    async with AsyncSessionLocal() as s:
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        r = await s.execute(text(sql), p)
        out = r.all() if r.returns_rows else None
        await s.commit()
        return out


async def _table(tid, **p) -> str:
    row = {"id": str(uuid.uuid4()), "t": tid, "status": "available", "total": 0, "guests": 0, "opened": None, **p}
    await _sql("""INSERT INTO restaurant_tables (id, tenant_id, number, capacity, section, status, order_total, guests, opened_at)
                  VALUES (:id, :t, '7', 4, 'الصالة', :status, :total, :guests, :opened)""", **row)
    return row["id"]


async def test_reading_the_screens_writes_nothing():
    tid = await _workspace()
    admin = await _user(tid, "admin")
    async with _client() as c:
        for path in READS:
            assert (await c.get(R + path, headers=admin)).status_code == 200, path
        assert (await c.get(R + "/tables", headers=admin)).json() == []
    for name in TABLES:
        assert await _sql(f"SELECT count(*) FROM {name} WHERE tenant_id = :t", t=tid) == [(0,)], name  # noqa: S608


async def test_a_table_opens_with_no_bill_and_only_a_recorded_total_is_printed():
    tid = await _workspace()
    cashier = await _user(tid, "cashier")
    table = await _table(tid)
    async with _client() as c:
        opened = await c.post(f"{R}/tables/{table}/status", headers=cashier, json={"status": "occupied", "guests": 3, "opened_at": "8:15 م"})
        assert opened.status_code == 200, opened.text
        assert await _sql("SELECT order_total, guests FROM restaurant_tables WHERE id = :i", i=table) == [(0, 3)]
        assert (await c.get(f"{R}/tables/{table}/check", headers=cashier)).status_code == 409  # nothing to print yet
        await c.post(f"{R}/tables/{table}/status", headers=cashier, json={"status": "occupied", "order_total": 500})
        bill = (await c.get(f"{R}/tables/{table}/check", headers=cashier)).json()
        assert bill == {"number": "7", "section": "الصالة", "guests": 3, "opened_at": "8:15 م",
                        "subtotal": 500, "service_percent": 0, "service_amount": 0}
        assert (await c.post(f"{R}/tables/{table}/status", headers=cashier, json={"status": "occupied", "guests": 0})).status_code == 422


async def test_service_is_added_only_at_the_shops_own_percentage():
    tid = await _workspace()
    admin = await _user(tid, "admin")
    table = await _table(tid, status="occupied", total=500)
    async with _client() as c:
        saved = await c.post("/modules/restaurant/settings", headers=admin, json={"settings": {"default_service_charge": 10}})
        assert saved.status_code == 200, saved.text
        bill = (await c.get(f"{R}/tables/{table}/check", headers=admin)).json()
    assert (bill["service_percent"], bill["service_amount"], bill["guests"], bill["opened_at"]) == (10, 50, None, None)


async def test_a_dish_without_a_price_has_no_margin():
    tid = await _workspace()
    admin = await _user(tid, "admin")
    dish = {"menu_item_name": "كشري", "category": "أطباق", "sale_price": 50, "prep_time_minutes": 5, "station": "المطبخ",
            "ingredients": [{"raw_item_name": "أرز", "qty_per_portion": 0.5, "unit": "كجم", "unit_cost": 40}]}
    async with _client() as c:
        assert (await c.post(R + "/recipes", headers=admin, json={**dish, "sale_price": 0})).status_code == 422
        for missing in ("category", "prep_time_minutes", "station"):
            assert (await c.post(R + "/recipes", headers=admin, json={k: v for k, v in dish.items() if k != missing})).status_code == 422
        made = await c.post(R + "/recipes", headers=admin, json=dish)
        assert made.status_code == 200, made.text
        read = (await c.get(R + "/recipes", headers=admin)).json()[0]
        assert (read["food_cost_pct"], read["margin_pct"], read["cost_status"]) == (40.0, 60.0, "high")
        await _sql("UPDATE restaurant_recipes SET sale_price = 0 WHERE id = :i", i=made.json()["id"])
        read = (await c.get(R + "/recipes", headers=admin)).json()[0]
        assert (read["food_cost_pct"], read["margin_pct"], read["cost_status"], read["calculated_cost"]) == (None, None, None, 20.0)
        # What a meal needs is a calculation: it doesn't say that stock was deducted.
        needs = (await c.post(R + "/recipes/deplete", headers=admin, json={"items": [{"recipe_id": read["id"], "qty": 2}]})).json()
        assert needs["total_depleted_cost"] == 40.0 and "detail" not in needs


async def test_waste_is_signed_by_whoever_recorded_it():
    tid = await _workspace()
    keeper = await _user(tid, "storekeeper")
    waste = {"item_name": "طماطم", "qty": 2, "unit": "كجم", "estimated_cost": 0, "reason": "spoiled"}
    async with _client() as c:
        for missing in ("qty", "unit", "estimated_cost", "reason"):
            assert (await c.post(R + "/waste", headers=keeper, json={k: v for k, v in waste.items() if k != missing})).status_code == 422
        assert (await c.post(R + "/waste", headers=keeper, json={**waste, "logged_by": "شيف المطبخ"})).status_code == 200
        me = (await c.get("/auth/me", headers=keeper)).json()
        log = (await c.get(R + "/waste", headers=keeper)).json()["logs"][0]
    assert (log["logged_by"], log["estimated_cost"]) == (me["full_name"], 0)


async def test_a_kitchen_order_is_as_old_as_it_is():
    tid = await _workspace()
    admin = await _user(tid, "admin")
    await _sql("""INSERT INTO kitchen_tickets (id, tenant_id, order_number, table_name, waiter, status, elapsed_minutes, items_json, created_at)
                  VALUES (:i, :t, '12', 'طاولة 7', '', 'cooking', 3, '[]', now() - interval '30 minutes')""", i=str(uuid.uuid4()), t=tid)
    async with _client() as c:
        assert (await c.get(R + "/kitchen-orders", headers=admin)).json()[0]["elapsed_minutes"] in (30, 31)


ALLOWED = {  # role: what it may call, of the reads and one write each
    "manager": {"/tables", "/recipes", "/waste", "/summary", "/kitchen-orders", "serve", "cook", "waste"},
    "cashier": {"/tables", "/kitchen-orders", "serve"},
    "storekeeper": {"/waste", "waste"},
    "accountant": set(),
}


@pytest.mark.parametrize("role", ALLOWED)
async def test_each_role_reaches_only_its_part(role):
    tid = await _workspace()
    who = await _user(tid, role)
    unknown = uuid.uuid4()
    writes = {"serve": (f"/tables/{unknown}/status", {"status": "available"}), "cook": (f"/kitchen-orders/{unknown}/status", {"status": "ready"}),
              "waste": ("/waste", {"item_name": "x", "qty": 1, "unit": "كجم", "estimated_cost": 1, "reason": "expired"})}
    async with _client() as c:
        reached = {p for p in READS if (await c.get(R + p, headers=who)).status_code != 403}
        reached |= {n for n, (p, body) in writes.items() if (await c.post(R + p, headers=who, json=body)).status_code != 403}
    assert reached == ALLOWED[role]
