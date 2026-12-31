"""The kitchen's paper: each place its own, sent with the order, and one that says what was cancelled (docs: README.md)."""
import pytest

from app.activities.restaurant.modules.restaurant.tests.test_bill import _pay, _sql, till  # noqa: F401
from app.activities.restaurant.modules.restaurant.tests.test_orders import _id, _send, open_shop, pytestmark  # noqa: F401
from tests.test_route_security_sweep import _client, _user


class Printer:
    """The page open beside the printer of one place."""

    def __init__(self, c, shop, station, h=None):
        self.c, self.shop, self.places, self.h = c, shop, [f"restaurant.{shop[station]}"], h or shop["h"]
        self.device, self.page, self.first, self.printed = _id(), _id(), True, []

    async def next(self) -> dict | None:
        """The paper that comes out now."""
        r = await self.c.post("/print/stations/turn", headers=self.h, json={"branch_id": self.shop["here"], "places": self.places, "device": self.device,
                                                                            "page": self.page, "start": self.first, "printed": self.printed})
        assert r.status_code == 200, r.text
        paper = r.json()["paper"]
        self.first, self.printed = False, [{"id": paper["id"], "times": paper["times"]}] if paper else []
        return paper


async def _how(c, shop, station: str, name: str, how: str) -> None:
    path, body = ("/restaurant/stations/main", {"branch_id": shop["here"]}) if station == "kitchen" else (f"/restaurant/stations/{shop[station]}", {"sections": shop["drinks"]})
    r = await c.put(path, json={**body, "name": name, "how": how}, headers=shop["h"])
    assert r.status_code == 200, r.text


async def _cancel(c, shop, order: dict, line: dict, qty: str | None = None) -> dict:
    r = await c.post(f"/restaurant/orders/{order['id']}/lines/{line['id']}/cancel", json={"id": _id(), "reason": "غيّروا رأيهم", **({"qty": qty} if qty else {})}, headers=shop["h"])
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
async def on_paper(open_shop):  # noqa: F811
    """Its kitchen and its bar have a printer each."""
    async with _client() as c:
        menu = (await c.get("/restaurant/menu", params={"branch_id": open_shop["here"]}, headers=open_shop["h"])).json()
        open_shop["drinks"] = [x["id"] for x in menu["sections"] if x["name"] == "مشروبات"]
        await _how(c, open_shop, "kitchen", "المطبخ", "paper")
        await _how(c, open_shop, "bar", "البار", "both")
    return open_shop


async def test_each_place_prints_what_it_makes(on_paper):
    s = on_paper
    async with _client() as c:
        kitchen, bar = Printer(c, s, "kitchen"), Printer(c, s, "bar")
        line = {"id": _id(), "product_id": s["koshary"], "qty": "2", "options": [s["no_onion"], s["sauce"], s["big"]], "note": "شطة <كتير>"}
        order = await _send(c, s, line, {"product_id": s["tea"], "qty": "3"})
        await _send(c, s, line, order=order["id"])  # pressed twice
        food = await kitchen.next()
        assert food["title"] == "ترابيزة 1" and food["place"] == "المطبخ" and "كشري" in food["html"] and "شاي" not in food["html"]
        assert "كبير، دقة زيادة، من غير بصل" in food["html"] and "شطة &lt;كتير&gt;" in food["html"] and "<b>2</b>" in food["html"]
        assert "زيادة على الطلب" not in food["html"] and "180" not in food["html"]  # no prices
        drink = await bar.next()
        assert "شاي" in drink["html"] and "<b>3</b>" in drink["html"] and "كشري" not in drink["html"]
        assert await kitchen.next() is None and await bar.next() is None

        await _send(c, s, {"product_id": s["kofta"]}, order=order["id"])
        assert "زيادة على الطلب" in (await kitchen.next())["html"] and await bar.next() is None

        away = await _send(c, s, {"product_id": s["kofta"]}, table=None, call_out="أم كريم")
        got = await kitchen.next()
        assert got["title"] == f"تيك أواي {away['number']}" and "أم كريم" in got["html"]


async def test_what_is_cancelled_is_said_on_paper_only_when_the_kitchen_may_know_of_it(on_paper):
    s = on_paper
    async with _client() as c:
        kitchen = Printer(c, s, "kitchen")
        order = await _send(c, s, {"product_id": s["kofta"], "qty": "3"}, {"product_id": s["koshary"], "options": [s["big"]]})
        first = await kitchen.next()
        assert "كفتة" in first["html"]
        order = await _cancel(c, s, order, order["lines"][0], "1")
        off = await kitchen.next()
        assert off["title"] == "إلغاء · ترابيزة 1" and "<b>1</b>" in off["html"] and "كفتة" in off["html"] and "كشري" not in off["html"]
        assert ".off{order:-1}" in off["html"] and "order:-1" not in first["html"], "the band is above all else on it"
        big = next(x for x in order["lines"] if x["name"] == "كشري")
        await _cancel(c, s, order, big)
        assert "كبير" in (await kitchen.next())["html"]

        # Nobody has had this one: cancelled dish by dish, it never comes out, nor do the papers of its dishes.
        soon = await _send(c, s, {"product_id": s["kofta"]}, {"product_id": s["koshary"], "options": [s["big"]]}, table=1)
        for x in soon["lines"]:
            await _cancel(c, s, soon, x)
        assert await kitchen.next() is None

        # It reached them already: the kitchen has nothing to stop.
        late = await _send(c, s, {"product_id": s["kofta"]}, table=2)
        await kitchen.next()
        assert (await c.post(f"/restaurant/orders/{late['id']}/handed-over", headers=s["h"])).status_code == 200
        await _cancel(c, s, late, late["lines"][0])
        assert await kitchen.next() is None


async def test_a_kitchen_that_was_told_is_told_of_the_cancelling_too(on_paper):
    s = on_paper
    async with _client() as c:
        order = await _send(c, s, {"product_id": s["kofta"]})
        await _sql(s, "UPDATE print_papers SET known_at = now() WHERE tenant_id = :t", t=s["id"])  # «قلتلهم»
        await _cancel(c, s, order, order["lines"][0])
        kitchen = Printer(c, s, "kitchen")
        assert "اتبلّغتوا بيها" in (await kitchen.next())["html"] and "إلغاء" in (await kitchen.next())["title"]


async def test_the_papers_are_in_the_cooks_language(on_paper):
    s = on_paper
    async with _client() as c:
        kitchen = Printer(c, s, "kitchen")
        r = await c.put(f"/restaurant/menu/dishes/{s['kofta']}", json={"name": "كفتة", "name_en": "Grilled kofta", "price": "160", "section": "أطباق"}, headers=s["h"])
        assert r.status_code == 204, r.text
        r = await c.put("/settings/values", json={"values": {"restaurant.paper_lang": "en"}}, headers=s["h"])
        assert r.status_code == 200, r.text
        order = await _send(c, s, {"product_id": s["kofta"]}, {"product_id": s["koshary"], "options": [s["big"]]})
        got = await kitchen.next()
        assert got["title"] == "Table 1" and "Grilled kofta" in got["html"] and "كشري" in got["html"] and 'dir="ltr"' in got["html"]
        await _cancel(c, s, order, order["lines"][0])
        assert (await kitchen.next())["title"] == "Cancelled · Table 1"


async def test_an_order_that_is_refused_prints_nothing(on_paper, till):  # noqa: F811
    s = on_paper
    async with _client() as c:
        new = _id()
        send = {"id": new, "branch_id": s["here"], "table_id": None, "lines": [{"id": _id(), "product_id": s["kofta"]}]}
        await _pay(c, s, new, "1.00", status=409, send=send)
        assert (await _sql(s, "SELECT count(*) FROM print_papers"))[0][0] == 0
        await _pay(c, s, new, "160.00", send=send)
        assert "كفتة" in (await Printer(c, s, "kitchen").next())["html"]


async def test_who_opens_it_and_a_place_that_stops_printing(on_paper):
    s = on_paper
    async with _client() as c:
        places = (await c.get("/print/stations", headers=s["h"])).json()["places"]
        assert [(p["id"], p["name"]) for p in places] == [(f"restaurant.{s['kitchen']}", "المطبخ"), (f"restaurant.{s['bar']}", "البار")]
        cook, waiter = await _user(s["id"], "kitchen"), await _user(s["id"], "waiter")
        await _sql(s, "INSERT INTO user_warehouses (user_id, warehouse_id) SELECT id, CAST(:b AS uuid) FROM users WHERE role IN ('kitchen', 'waiter')", b=s["here"])
        assert len((await c.get("/print/stations", headers=cook)).json()["places"]) == 2
        assert (await c.get("/print/stations", headers=waiter)).json()["places"] == []

        await _send(c, s, {"product_id": s["tea"]}, {"product_id": s["kofta"]})
        await _how(c, s, "bar", "البار", "screen")  # its screen shows the order: nobody is told of a paper that can't come out
        assert await _sql(s, "SELECT place_name, dropped_at IS NULL FROM print_papers ORDER BY place_name") == [("البار", False), ("المطبخ", True)]
        assert [p["name"] for p in (await c.get("/print/stations", headers=s["h"])).json()["places"]] == ["المطبخ"]
