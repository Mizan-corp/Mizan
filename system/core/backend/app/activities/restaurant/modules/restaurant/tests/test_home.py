"""What a restaurant's owner meets first: its own first steps, and a menu without the shop's till (docs: README.md)."""
from app.activities.restaurant.modules.restaurant.tests.test_bill import _sql
from app.activities.restaurant.modules.restaurant.tests.test_orders import _id, pytestmark  # noqa: F401
from app.framework.screens import FALLBACK_GROUP
from tests.test_route_security_sweep import _client, _user


async def _steps(c, shop) -> dict[str, bool]:
    r = await c.get("/platform/first-steps", headers=shop["h"])
    assert r.status_code == 200, r.text
    return {s["id"].removeprefix("restaurant."): s["done"] for s in r.json()["steps"] if s["id"].startswith("restaurant.")}


async def _screens(c, h) -> tuple[set[str], set[str]]:
    """What the person may open, and what their menu lists."""
    r = (await c.get("/settings/screens", headers=h)).json()
    return {s["id"] for s in r["screens"]}, {i["id"] for g in r["menu"] for i in g["items"]}


async def test_each_first_step_is_ticked_by_the_restaurant_itself(shop):
    h, here = shop["h"], shop["here"]
    async with _client() as c:
        assert await _steps(c, shop) == {"menu": False, "tables": False, "kitchen": False, "order": False}
        ids = [s["id"] for s in (await c.get("/platform/first-steps", headers=h)).json()["steps"]]
        assert not {"product", "printer", "sale", "website"} & set(ids)

        dish = (await c.post("/restaurant/menu/dishes", json={"name": "كشري"}, headers=h)).json()["id"]
        assert not (await _steps(c, shop))["menu"], "a dish without a price can't be ordered"
        assert (await c.put(f"/restaurant/menu/dishes/{dish}", json={"name": "كشري", "price": "45"}, headers=h)).status_code == 204
        table = (await c.post("/restaurant/tables", json={"branch_id": here, "count": 1}, headers=h)).json()["halls"][0]["tables"][0]["id"]
        assert await _steps(c, shop) == {"menu": True, "tables": True, "kitchen": False, "order": False}

        # Paper is ready once somebody has seen one come out there; a screen as soon as it is chosen.
        kitchen = {"branch_id": here, "name": "المطبخ", "how": "paper"}
        station = (await c.put("/restaurant/stations/main", json=kitchen, headers=h)).json()["stations"][0]["id"]
        assert (await _steps(c, shop))["paper"] is False
        place = {"branch_id": here, "places": [f"restaurant.{station}"]}
        assert (await c.post("/print/stations/turn", json={**place, "device": _id(), "page": _id(), "start": True, "printed": []}, headers=h)).status_code == 200
        assert (await c.post("/print/stations/works", json={**place, "works": True}, headers=h)).status_code == 204
        assert (await _steps(c, shop))["kitchen"] is True
        await c.put("/restaurant/stations/main", json={**kitchen, "how": "screen"}, headers=h)
        assert (await _steps(c, shop))["kitchen"] is True

        order = {"id": _id(), "branch_id": here, "table_id": table, "lines": [{"id": _id(), "product_id": dish}]}
        assert (await c.post("/restaurant/orders/send", json=order, headers=h)).status_code == 200
        assert all((await _steps(c, shop)).values())


async def test_a_place_without_tables_starts_with_a_takeaway(shop):
    await _sql(shop, "DELETE FROM workspace_choices WHERE tenant_id = :t", t=shop["id"])
    async with _client() as c:
        assert list(await _steps(c, shop)) == ["menu", "kitchen", "takeaway"]


async def test_orders_stand_in_for_the_till_and_an_empty_old_page_is_not_offered(shop):
    await _sql(shop, "UPDATE tenants SET sector = 'restaurant' WHERE id = :t", t=shop["id"])
    seller = await _user(shop["id"], "till only", ["pos", "sales"])
    async with _client() as c:
        may, listed = await _screens(c, shop["h"])
        assert {"restaurant.restaurant_tables", "restaurant.setup", "pos.shifts"} <= listed
        assert not {"pos.pos", "restaurant.recipes"} & (may | listed)
        assert "pos.pos" in (await _screens(c, seller))[0], "who can't take orders keeps the till"
        assert (await c.get("/platform/first-steps", headers=shop["h"])).json()["title"]["title"] == "جهّز مطعمك"
        extra = [i["id"] for g in (await c.get("/settings/screens", headers=shop["h"])).json()["menu"] if g["label"] == FALLBACK_GROUP[1] for i in g["items"]]
        assert extra and not {"inventory.operations", "hr.hr_payroll", "core.users", "core.audit"} & set(extra), "these have a place of their own"

        # What a restaurant kept there is still its own, and still reached.
        await _sql(shop, "INSERT INTO restaurant_waste_logs (id, tenant_id, item_name, qty, unit, estimated_cost, reason, logged_by, created_at) "
                         "VALUES (:i, :t, 'طماطم', 1, 'كجم', 20, 'spoiled', 'x', '2026-12-30')", i=_id(), t=shop["id"])
        may, listed = await _screens(c, shop["h"])
        assert "restaurant.recipes" in may & listed
