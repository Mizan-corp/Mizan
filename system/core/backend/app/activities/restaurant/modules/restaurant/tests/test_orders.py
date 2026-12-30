"""An order from the table to the kitchen and back (docs: README.md)."""
import asyncio
import os
import uuid

import pytest
from sqlalchemy import text

from app.db.base import AsyncSessionLocal
from app.framework import composition, features, shape
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from tests.test_route_security_sweep import _client, _user, _workspace

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")


def _id() -> str:
    return str(uuid.uuid4())


def _names(line: dict) -> list[str]:
    return [o["name"] for o in line["options"]]


@pytest.fixture
async def open_shop(shop):
    """The shop ready to serve: كشري in two sizes with extras and كفتة from the kitchen, شاي from the bar, three tables."""
    async with _client() as c:
        h, here = shop["h"], shop["here"]

        async def dish(name, price, section):
            r = await c.post("/restaurant/menu/dishes", json={"name": name, "price": price, "section": section}, headers=h)
            assert r.status_code == 201, r.text
            return r.json()["id"]

        shop["koshary"], shop["kofta"], shop["tea"] = await dish("كشري", "45", "أطباق"), await dish("كفتة", "160", "أطباق"), await dish("شاي", "20", "مشروبات")
        r = await c.put(f"/restaurant/menu/dishes/{shop['koshary']}", headers=h, json={
            "name": "كشري", "section": "أطباق", "sizes": [{"name": "صغير", "price": "45"}, {"name": "كبير", "price": "75"}],
            "groups": [{"name": "إضافات", "pick": "any", "choices": [{"name": "دقة زيادة", "price": "5"}, {"name": "من غير بصل"}]}]})
        assert r.status_code == 204, r.text
        menu = (await c.get("/restaurant/menu", params={"branch_id": here}, headers=h)).json()
        shop["small"], shop["big"] = [s["id"] for s in next(d for d in menu["dishes"] if d["id"] == shop["koshary"])["sizes"]]
        shop["sauce"], shop["no_onion"] = [x["id"] for x in next(g for g in menu["groups"] if g["name"] == "إضافات")["choices"]]
        r = await c.put("/restaurant/stations/main", json={"branch_id": here, "name": "المطبخ", "how": "screen"}, headers=h)
        assert r.status_code == 200, r.text
        r = await c.post("/restaurant/stations", headers=h, json={
            "branch_id": here, "name": "البار", "how": "screen", "sections": [s["id"] for s in menu["sections"] if s["name"] == "مشروبات"]})
        shop["kitchen"], shop["bar"] = [s["id"] for s in r.json()["stations"]]
        r = await c.post("/restaurant/tables", json={"branch_id": here, "count": 3}, headers=h)
        shop["tables"] = [t["id"] for t in r.json()["halls"][0]["tables"]]
    return shop


async def _send(c, shop, *lines, order=None, table=0, status=200, h=None, **more) -> dict:
    body = {"id": order or _id(), "branch_id": shop["here"], "table_id": None if table is None else shop["tables"][table],
            "lines": [{"id": _id(), **x} for x in lines], **more}
    r = await c.post("/restaurant/orders/send", json=body, headers=h or shop["h"])
    assert r.status_code == status, r.text
    return r.json()


async def _open(c, shop) -> list[dict]:
    return (await c.get("/restaurant/orders", params={"branch_id": shop["here"]}, headers=shop["h"])).json()["orders"]


async def _kitchen(c, shop, station=None) -> dict:
    r = await c.get("/restaurant/kitchen", params={"branch_id": shop["here"], **({"station_id": shop[station]} if station else {})}, headers=shop["h"])
    assert r.status_code == 200, r.text
    return r.json()


async def test_each_station_is_told_its_part_and_the_food_goes_out(open_shop):
    s = open_shop
    async with _client() as c:
        order = await _send(c, s, {"product_id": s["koshary"], "qty": "2", "options": [s["no_onion"], s["sauce"], s["big"]], "note": "شطة على جنب"},
                            {"product_id": s["tea"]}, people=4)
        assert (order["number"], order["table"], order["people"], order["state"], order["total"], order["to_carry"]) == (1, "1", 4, "making", "180.00", False)
        assert (_names(order["lines"][0]), order["lines"][0]["price"], order["lines"][0]["note"]) == (["كبير", "دقة زيادة", "من غير بصل"], "80.00", "شطة على جنب")

        [food] = (await _kitchen(c, s, "kitchen"))["tickets"]
        [drink] = (await _kitchen(c, s, "bar"))["tickets"]
        assert [x["name"] for x in food["lines"]] == ["كشري"] and [x["name"] for x in drink["lines"]] == ["شاي"] and not food["added"]
        assert len((await _kitchen(c, s))["tickets"]) == 2
        for _ in range(2):  # pressed twice
            assert (await c.put(f"/restaurant/tickets/{drink['id']}/done", headers=s["h"])).status_code == 204
        [now] = await _open(c, s)
        assert (now["state"], now["to_carry"]) == ("ready", True) and [x["state"] for x in now["lines"]] == ["sent", "ready"]
        bar = await _kitchen(c, s, "bar")
        assert bar["tickets"] == [] and bar["last"]["id"] == drink["id"]

        r = (await c.post(f"/restaurant/orders/{order['id']}/handed-over", headers=s["h"])).json()
        assert [x["state"] for x in r["lines"]] == ["sent", "handed"] and (r["state"], r["handed_over"]) == ("making", False)
        # The bar calls its ticket back: the tea is with them already, so nothing changes for the table.
        assert (await c.delete(f"/restaurant/tickets/{drink['id']}/done", headers=s["h"])).status_code == 204
        assert [x["state"] for x in (await _open(c, s))[0]["lines"]] == ["sent", "handed"]

        await c.put(f"/restaurant/tickets/{food['id']}/done", headers=s["h"])
        r = (await c.post(f"/restaurant/orders/{order['id']}/handed-over", headers=s["h"])).json()
        assert (r["state"], r["handed_over"], r["paid"]) == ("made", True, False)
        assert len(await _open(c, s)) == 1  # eaten and not paid: still the table's


async def test_a_line_keeps_both_names_it_had_when_it_was_sent(open_shop):
    s = open_shop
    async with _client() as c:
        h = s["h"]
        assert (await c.put(f"/products/{s['koshary']}", json={"name_en": "Koshary"}, headers=h)).status_code == 200
        async def sizes(small: str, big: str):
            r = await c.put(f"/restaurant/menu/dishes/{s['koshary']}", headers=h, json={"name": "كشري", "section": "أطباق", "sizes": [
                {"id": s["small"], "name": "صغير", "name_en": small, "price": "45"}, {"id": s["big"], "name": "كبير", "name_en": big, "price": "75"}]})
            assert r.status_code == 204, r.text
        await sizes("Small", "Large")
        order = await _send(c, s, {"product_id": s["koshary"], "qty": "2", "options": [s["big"]]}, {"product_id": s["tea"]})
        # The menu says something else tomorrow.
        assert (await c.put(f"/products/{s['koshary']}", json={"name_en": "Koshari"}, headers=h)).status_code == 200
        await sizes("Small", "Big")
        said = ("كشري", "Koshary", [{"name": "كبير", "name_en": "Large"}])
        r = await c.post(f"/restaurant/orders/{order['id']}/lines/{order['lines'][0]['id']}/cancel", json={"id": _id(), "qty": "1", "reason": "اتأخر"}, headers=h)
        assert r.status_code == 200, r.text
        dishes = [x for x in r.json()["lines"] if x["product_id"] == s["koshary"]]
        assert len(dishes) == 2 and all((x["name"], x["name_en"], x["options"]) == said for x in dishes)
        made = [x for k in (await _kitchen(c, s))["tickets"] for x in k["lines"]]
        assert {(x["name"], x["name_en"]) for x in made} == {("كشري", "Koshary"), ("شاي", None)}


async def test_what_is_added_later_goes_on_the_same_order_once(open_shop):
    s = open_shop
    async with _client() as c:
        first = await _send(c, s, {"product_id": s["kofta"]})
        assert (await c.put(f"/restaurant/orders/{first['id']}/bill", json={"asked": True}, headers=s["h"])).json()["state"] == "bill"
        tea = {"id": _id(), "product_id": s["tea"]}
        second = _id()  # another phone that didn't know the table had an order
        for _ in range(2):  # the answer never came, so it is sent again
            r = await _send(c, s, tea, order=second)
            assert r["id"] == first["id"] and [x["name"] for x in r["lines"]] == ["كفتة", "شاي"] and r["state"] == "making"
        [drink] = (await _kitchen(c, s, "bar"))["tickets"]
        assert drink["added"]
        menu = (await c.get("/restaurant/menu", params={"branch_id": s["here"]}, headers=s["h"])).json()
        assert sorted(menu["top"]) == sorted([s["kofta"], s["tea"]])
        party = await _send(c, s, {"product_id": s["tea"]}, apart=True)
        assert party["id"] != first["id"] and party["number"] == 2 and len(await _open(c, s)) == 2


async def test_a_takeaway_has_a_name_to_call_out(open_shop):
    s = open_shop
    async with _client() as c:
        tea = {"id": _id(), "product_id": s["tea"]}
        named = _id()
        for _ in range(2):  # the answer never came, so it is sent again
            assert (await _send(c, s, tea, order=named, table=None, call_out="  أم كريم 0100 "))["call_out"] == "أم كريم 0100"
        assert (await _send(c, s, {"product_id": s["tea"]}, order=named, table=None))["call_out"] == "أم كريم 0100"  # more on the same order
        assert (await _send(c, s, {"product_id": s["tea"]}, table=None, call_out="  "))["call_out"] is None
        assert (await _send(c, s, {"product_id": s["tea"]}, call_out="أم كريم"))["call_out"] is None  # a table is called by its name
        await _send(c, s, {"product_id": s["tea"]}, table=None, call_out="ا" * 61, status=422)
        assert [t["call_out"] for t in (await _kitchen(c, s, "bar"))["tickets"]] == ["أم كريم 0100", "أم كريم 0100", None, None]

        waiter, path = await _user(s["id"], "waiter"), f"/restaurant/orders/{named}/call-out"
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await db.execute(text("INSERT INTO user_warehouses (user_id, warehouse_id) SELECT id, :b FROM users WHERE tenant_id = :t AND role = 'waiter'"), {"b": s["here"], "t": s["id"]})
            await db.commit()
        r = await c.put(path, json={"call_out": " أم كريم 0101 "}, headers=waiter)
        assert r.status_code == 200 and r.json()["call_out"] == "أم كريم 0101", r.text
        assert [t["call_out"] for t in (await _kitchen(c, s, "bar"))["tickets"]][:2] == ["أم كريم 0101"] * 2
        assert (await c.put(path, json={"call_out": "x"}, headers=await _user(s["id"], "kitchen"))).status_code == 403
        at_table = (await _send(c, s, {"product_id": s["tea"]}, table=1))["id"]
        assert (await c.put(f"/restaurant/orders/{at_table}/call-out", json={"call_out": "x"}, headers=s["h"])).status_code == 409
        assert (await c.put(path, json={"call_out": " "}, headers=s["h"])).json()["call_out"] is None
        for line in next(o for o in await _open(c, s) if o["id"] == named)["lines"]:
            await c.post(f"/restaurant/orders/{named}/lines/{line['id']}/cancel", json={"id": _id(), "reason": "مشي"}, headers=s["h"])
        assert (await c.put(path, json={"call_out": "x"}, headers=s["h"])).status_code == 409  # closed


async def test_two_phones_at_the_same_moment(open_shop):
    s = open_shop
    async with _client() as c:
        same = {"id": _id(), "product_id": s["tea"]}
        counter = _id()
        a, b, x, y = await asyncio.gather(_send(c, s, {"product_id": s["kofta"]}), _send(c, s, {"product_id": s["tea"]}),
                                          _send(c, s, same, order=counter, table=None), _send(c, s, same, order=counter, table=None))
        assert a["id"] == b["id"] and x["id"] == y["id"] == counter and x["kind"] == "takeaway"
        orders = await _open(c, s)
        assert sorted(o["number"] for o in orders) == [1, 2] and sorted(len(o["lines"]) for o in orders) == [1, 2]


async def test_what_cannot_go_is_named_and_nothing_goes(open_shop):
    s = open_shop
    async with _client() as c:
        h = s["h"]
        free = (await c.post("/restaurant/menu/dishes", json={"name": "طبق اليوم"}, headers=h)).json()["id"]
        await c.put(f"/restaurant/menu/dishes/{s['kofta']}/sold-out", json={"branch_id": s["here"], "sold_out": True}, headers=h)
        r = await _send(c, s, {"product_id": s["kofta"]}, {"product_id": free}, {"product_id": s["koshary"]}, {"product_id": _id()},
                        {"product_id": s["tea"], "price": "15"}, {"product_id": s["tea"], "options": [s["sauce"]]}, {"product_id": s["tea"]}, status=409)
        assert [(x["why"], x["name"], x["price"]) for x in r["lines"]] == [
            ("sold_out", "كفتة", None), ("no_price", "طبق اليوم", None), ("options", "كشري", None), ("gone", None, None), ("price", "شاي", "20.00"),
            ("options", "شاي", None)]
        assert await _open(c, s) == [] and (await _kitchen(c, s))["tickets"] == []


async def test_a_price_that_changes_leaves_the_order_as_it_was(open_shop):
    s = open_shop
    async with _client() as c:
        await _send(c, s, {"product_id": s["tea"], "price": "20.00"})
        r = await c.put(f"/restaurant/menu/dishes/{s['tea']}", json={"name": "شاي بلبن", "price": "30", "section": "مشروبات"}, headers=s["h"])
        assert r.status_code == 204, r.text
        [order] = await _open(c, s)
        assert (order["lines"][0]["name"], order["total"]) == ("شاي", "20.00")


async def test_cancelling_says_who_and_why_and_the_kitchen_sees_it(open_shop):
    s = open_shop
    async with _client() as c:
        order = await _send(c, s, {"product_id": s["koshary"], "qty": "5", "options": [s["small"]]})
        path = f"/restaurant/orders/{order['id']}/lines/{order['lines'][0]['id']}/cancel"
        waiter = await _user(s["id"], "cashier", ["restaurant:serve"])
        assert (await c.post(path, json={"id": _id(), "reason": "غيّروا رأيهم"}, headers=waiter)).status_code == 403
        assert (await c.post(path, json={"id": _id(), "reason": " "}, headers=s["h"])).status_code == 422
        assert (await c.post(path, json={"id": _id(), "qty": "6", "reason": "غيّروا رأيهم"}, headers=s["h"])).status_code == 409
        two = {"id": _id(), "qty": "2", "reason": "غيّروا رأيهم"}
        for _ in range(2):  # pressed twice
            r = (await c.post(path, json=two, headers=s["h"])).json()
            assert [(x["qty"], x["state"], _names(x)) for x in r["lines"]] == [("3.000", "sent", ["صغير"]), ("2.000", "cancelled", ["صغير"])]
            assert r["total"] == "135.00" and r["lines"][1]["cancel_reason"] == "غيّروا رأيهم" and r["lines"][1]["cancelled_by"]
        [ticket] = (await _kitchen(c, s, "kitchen"))["tickets"]
        assert [(x["qty"], x["cancelled"]) for x in ticket["lines"]] == [("3.000", False), ("2.000", True)]

        rest = {"id": _id(), "reason": "مشيوا"}
        for _ in range(2):
            r = await c.post(path, json=rest, headers=s["h"])
            assert r.status_code == 200 and r.json()["state"] == "cancelled" and r.json()["total"] == "0", r.text
        assert await _open(c, s) == []
        async with AsyncSessionLocal() as db:  # and the branch it was in, for whoever reads the activity log by branch
            await bind_tenant(db, s["id"])
            assert {str(b) for b in await db.scalars(text("SELECT branch_id FROM audit_log WHERE action_type = 'cancel_line'"))} == {s["here"]}
        [ticket] = (await _kitchen(c, s, "kitchen"))["tickets"]  # the cook still has to see that it stopped
        assert all(x["cancelled"] for x in ticket["lines"])
        assert (await c.put(f"/restaurant/tickets/{ticket['id']}/done", headers=s["h"])).status_code == 204
        assert (await _send(c, s, {"product_id": s["tea"]}))["id"] != order["id"]  # the table is free


async def test_an_open_order_holds_its_table_its_station_and_its_size(open_shop):
    s = open_shop
    async with _client() as c:
        h = s["h"]
        order = await _send(c, s, {"product_id": s["koshary"], "options": [s["big"]]}, {"product_id": s["tea"]})
        small = {"name": "كشري", "section": "أطباق", "sizes": [{"id": s["small"], "name": "صغير", "price": "45"}]}
        for r, why in ((await c.delete(f"/restaurant/tables/{s['tables'][0]}", headers=h), "عليها طلب مفتوح"),
                       (await c.delete(f"/restaurant/stations/{s['bar']}", headers=h), "«البار» عنده طلبات"),
                       (await c.put("/restaurant/stations/main", json={"branch_id": s["here"], "name": "المطبخ", "how": "none"}, headers=h), "«المطبخ» عنده طلبات"),
                       (await c.put(f"/restaurant/menu/dishes/{s['koshary']}", json=small, headers=h), "الحجم «كبير»")):
            assert r.status_code == 409 and why in r.json()["detail"], r.text
        assert (await c.delete(f"/restaurant/tables/{s['tables'][1]}", headers=h)).status_code == 200
        for line in order["lines"]:
            await c.post(f"/restaurant/orders/{order['id']}/lines/{line['id']}/cancel", json={"id": _id(), "reason": "مشيوا"}, headers=h)
        for t in (await _kitchen(c, s))["tickets"]:
            await c.put(f"/restaurant/tickets/{t['id']}/done", headers=h)
        assert (await c.put(f"/restaurant/menu/dishes/{s['koshary']}", json=small, headers=h)).status_code == 204
        assert (await c.delete(f"/restaurant/tables/{s['tables'][0]}", headers=h)).status_code == 200
        assert (await c.delete(f"/restaurant/stations/{s['bar']}", headers=h)).status_code == 200


@pytest.mark.parametrize("how", ["paper", "none"])
async def test_a_kitchen_without_a_screen(open_shop, how):
    s = open_shop
    async with _client() as c:
        await c.put("/restaurant/stations/main", json={"branch_id": s["here"], "name": "المطبخ", "how": how}, headers=s["h"])
        order = await _send(c, s, {"product_id": s["kofta"]}, table=None)
        assert (await _kitchen(c, s))["tickets"] == []
        if how == "none":  # whoever took it makes it
            assert (order["state"], order["to_carry"], order["handed_over"]) == ("made", False, True)
            return
        assert (order["state"], order["to_carry"]) == ("making", True)
        r = (await c.post(f"/restaurant/orders/{order['id']}/handed-over", headers=s["h"])).json()
        assert (r["state"], r["to_carry"], r["handed_over"]) == ("made", False, True)
        await c.put("/restaurant/stations/main", json={"branch_id": s["here"], "name": "المطبخ", "how": "screen"}, headers=s["h"])
        assert (await _kitchen(c, s))["tickets"] == []


async def test_the_example_menu_asks_before_it_is_sold(shop):
    async with _client() as c:
        assert (await c.post("/restaurant/menu/example", headers=shop["h"])).status_code == 204
        tea = next(d["id"] for d in (await c.get("/restaurant/menu", params={"branch_id": shop["there"]}, headers=shop["h"])).json()["dishes"] if d["name"] == "شاي")
        line = {"product_id": tea}
        there = {**shop, "here": shop["there"]}
        r = await _send(c, there, line, table=None, samples=True, status=409)
        assert "أماكن التجهيز" in r["detail"]  # nobody has said how the kitchen gets its orders
        await c.put("/restaurant/stations/main", json={"branch_id": shop["there"], "name": "المطبخ", "how": "screen"}, headers=shop["h"])
        assert [x["why"] for x in (await _send(c, there, line, table=None, status=409))["lines"]] == ["sample"]
        assert (await _send(c, there, line, table=None, samples=True))["number"] == 1


async def test_whose_orders_they_are(open_shop):
    s = open_shop
    async with _client() as c:
        order = await _send(c, s, {"product_id": s["tea"]})
        [ticket] = (await _kitchen(c, s))["tickets"]
        cook = await _user(s["id"], "cashier", ["restaurant:kitchen"])
        waiter = await _user(s["id"], "cashier", ["restaurant:serve"])
        assert (await c.get("/restaurant/orders", params={"branch_id": s["here"]}, headers=cook)).status_code == 403
        assert (await c.put(f"/restaurant/tickets/{ticket['id']}/done", headers=waiter)).status_code == 403
        stranger = await _user(await _workspace(), "admin")
        line = order["lines"][0]["id"]
        for r in (await c.get("/restaurant/orders", params={"branch_id": s["here"]}, headers=stranger),
                  await c.get("/restaurant/kitchen", params={"branch_id": s["here"]}, headers=stranger),
                  await c.post(f"/restaurant/orders/{order['id']}/handed-over", headers=stranger),
                  await c.put(f"/restaurant/orders/{order['id']}/bill", json={}, headers=stranger),
                  await c.put(f"/restaurant/orders/{order['id']}/call-out", json={"call_out": "x"}, headers=stranger),
                  await c.post(f"/restaurant/orders/{order['id']}/lines/{line}/cancel", json={"id": _id(), "reason": "xx"}, headers=stranger),
                  await c.put(f"/restaurant/tickets/{ticket['id']}/done", headers=stranger)):
            assert r.status_code == 404, r.text


async def test_a_waiter_and_the_kitchen_have_roles_of_their_own(shop):
    from app.framework.activation import set_active_modules
    from app.platform.permissions.roles import standard_permissions

    assert standard_permissions("kitchen") == ["restaurant:kitchen"]
    assert standard_permissions("waiter") == ["restaurant:serve"]  # cancelling is the manager's and the cashier's
    assert "restaurant:cancel" in standard_permissions("manager") and "restaurant:cancel" in standard_permissions("cashier")
    waiter = await _user(shop["id"], "waiter")
    async with _client() as c:
        def offered(r):
            return {x["code"] for x in r.json() if x["here"]} & {"waiter", "kitchen"}

        assert offered(await c.get("/authz/access/roles", headers=shop["h"])) == {"waiter", "kitchen"}
        assert (await c.get("/restaurant/kitchen", params={"branch_id": shop["here"]}, headers=waiter)).status_code == 403
        current_tenant_id.set(shop["id"])
        async with AsyncSessionLocal() as db:
            await set_active_modules(db, ["pos", "inventory"])
            await db.commit()
        # A shop without the restaurant isn't offered them, but whoever holds one still shows.
        assert offered(await c.get("/authz/access/roles", headers=shop["h"])) == {"waiter"}


async def test_an_open_order_stops_closing_what_it_is_on(open_shop):
    async def stops(name: str) -> list[tuple]:
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, open_shop["id"])
            work = await composition.open_work(s, [name]) if "." not in name else await features.left_by(s, name)
            if "." in name:
                left = (await shape.play(s, [shape.Press(name, False)])).unfinished
                assert (left.work if left else []) == work
            return [(w["names"], w["text"], w["text_en"]) for w in work]

    assert [await stops(f"restaurant{f}") for f in ("", ".tables", ".stations")] == [[], [], []]
    async with _client() as c:
        await _send(c, open_shop, {"product_id": open_shop["tea"], "qty": 1}, table=1)
        gone = await _send(c, open_shop, {"product_id": open_shop["tea"], "qty": 1}, {"product_id": open_shop["kofta"], "qty": 1}, table=None, call_out="منى")
    assert await stops("restaurant.tables") == [(["2", "فرع المعادي"], "ترابيزة مفتوحة من {at}", "Table open since {at}")]
    assert await stops("restaurant.stations") == [(["البار", "فرع المعادي"], "طلبين لسه بيتجهّزوا", "2 orders still being made")]  # not the kitchen's: it stays
    [(names, ar, en)] = await stops("restaurant")
    assert names == ["منى", "فرع المعادي"] and (ar, en) == (f"طلب {gone['number']} مفتوح من {{at}}", f"Order {gone['number']} open since {{at}}")
