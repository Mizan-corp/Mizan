"""Setting a restaurant up: the menu, the tables, and who prepares what (docs: README.md)."""
import io
import os
import uuid

import pytest
from PIL import Image

from app.activities.general.modules.inventory.models import Warehouse
from app.db.base import AsyncSessionLocal, engine
from app.framework.features import WorkspaceChoice
from app.platform.tenancy.context import current_tenant_id
from tests.test_route_security_sweep import _client, _user, _workspace

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")


@pytest.fixture
async def shop():
    """A workspace with two branches and its manager; Tables and More stations are on in the first branch only."""
    await engine.dispose()
    tid = await _workspace()
    here, there = uuid.uuid4(), uuid.uuid4()
    async with AsyncSessionLocal() as db:
        db.add_all([Warehouse(id=here, tenant_id=tid, code="A", name="فرع المعادي"), Warehouse(id=there, tenant_id=tid, code="B", name="فرع الدقي")])
        await db.flush()
        db.add_all(WorkspaceChoice(tenant_id=tid, name=f"restaurant.{f}", place_id=here, value="on") for f in ("tables", "stations"))
        await db.commit()
    yield {"id": tid, "here": str(here), "there": str(there), "h": await _user(tid, "admin")}
    current_tenant_id.set(None)
    await engine.dispose()


async def _menu(c, shop, branch=None) -> dict:
    r = await c.get("/restaurant/menu", params={"branch_id": branch or shop["here"]}, headers=shop["h"])
    assert r.status_code == 200, r.text
    return r.json()


async def _add(c, shop, name, price=None, section=None, **more) -> str:
    r = await c.post("/restaurant/menu/dishes", json={"name": name, "price": price, "section": section, **more}, headers=shop["h"])
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def test_the_menu_is_a_list_being_written(shop):
    async with _client() as c:
        koshary = await _add(c, shop, "كشري", "45", "أطباق")
        await _add(c, shop, "مكرونة", "85.50", "أطباق")
        await _add(c, shop, "مهلبية")
        twice = await c.post("/restaurant/menu/dishes", json={"name": "كشري", "price": "50"}, headers=shop["h"])
        assert twice.status_code == 409 and "«كشري»" in twice.json()["detail"]
        await _add(c, shop, "كشري", "50", again=True)
        menu = await _menu(c, shop)
        assert [(d["name"], d["price"]) for d in menu["dishes"]] == [("كشري", "45.00"), ("مكرونة", "85.50"), ("مهلبية", None), ("كشري", "50.00")]
        assert [s["name"] for s in menu["sections"]] == ["أطباق"]  # typed twice, made once
        assert menu["dishes"][0]["id"] == koshary and menu["dishes"][0]["made_here"]


async def test_sizes_are_written_with_their_full_price(shop):
    async with _client() as c:
        dish = await _add(c, shop, "كشري", "45", "أطباق")
        body = {"name": "كشري", "section": "أطباق", "sizes": [{"name": "صغير", "price": "45"}, {"name": "وسط", "price": "60"}, {"name": "كبير", "price": "75"}]}
        path = f"/restaurant/menu/dishes/{dish}"
        assert (await c.put(path, json=body, headers=shop["h"])).status_code == 204
        [d] = (await _menu(c, shop))["dishes"]
        assert (d["price"], [(s["name"], s["price"]) for s in d["sizes"]]) == ("45.00", [("صغير", "45.00"), ("وسط", "60.00"), ("كبير", "75.00")])

        small, middle, big = d["sizes"]
        # The small one goes, the middle one is now the cheapest: the big one's price is what was written, not what it added to 45.
        kept = {**body, "sizes": [{**middle, "price": "55"}, big]}
        assert (await c.put(path, json=kept, headers=shop["h"])).status_code == 204
        [d] = (await _menu(c, shop))["dishes"]
        assert (d["price"], [(s["id"], s["price"]) for s in d["sizes"]]) == ("55.00", [(middle["id"], "55.00"), (big["id"], "75.00")])

        twins = {**body, "sizes": [{"name": "كبير", "price": "45"}, {"name": "كبير", "price": "60"}]}
        r = await c.put(path, json=twins, headers=shop["h"])
        assert r.status_code == 409 and "«كبير» مكتوب مرتين" in r.json()["detail"]

        assert (await c.put(path, json={"name": "كشري", "price": "50", "section": None}, headers=shop["h"])).status_code == 204
        [d] = (await _menu(c, shop))["dishes"]
        assert (d["price"], d["sizes"], d["section_id"]) == ("50.00", [], None)


async def test_additions_are_the_same_on_every_dish_they_are_on(shop):
    async with _client() as c:
        latte, capp, tea = [await _add(c, shop, n, "60", "قهوة") for n in ("لاتيه", "كابتشينو", "شاي")]
        extras = {"name": "إضافات", "pick": "any", "choices": [{"name": "شوت زيادة", "price": "15"}, {"name": "من غير رغوة"}]}
        sugar = {"name": "السكر", "pick": "one", "choices": [{"name": "سادة"}, {"name": "زيادة"}]}
        assert (await c.put(f"/restaurant/menu/dishes/{latte}", json={"name": "لاتيه", "price": "65", "groups": [extras, sugar]}, headers=shop["h"])).status_code == 204
        menu = await _menu(c, shop)
        group = next(g for g in menu["groups"] if g["name"] == "إضافات")
        assert group["dishes"] == [latte] and next(g for g in menu["groups"] if g["name"] == "السكر")["pick"] == "one"
        assert (await c.put(f"/restaurant/menu/groups/{group['id']}/dishes", json={"dishes": [latte, capp]}, headers=shop["h"])).status_code == 204

        dearer = {"id": group["id"], "name": "إضافات", "pick": "any", "choices": [{**group["choices"][0], "price": "20"}]}
        assert (await c.put(f"/restaurant/menu/dishes/{capp}", json={"name": "كابتشينو", "price": "60", "groups": [dearer]}, headers=shop["h"])).status_code == 204
        menu = await _menu(c, shop)
        group = next(g for g in menu["groups"] if g["name"] == "إضافات")
        assert sorted(group["dishes"]) == sorted([latte, capp]) and [(x["name"], x["price"]) for x in group["choices"]] == [("شوت زيادة", "20.00")]
        assert next(d for d in menu["dishes"] if d["id"] == tea)["groups"] == []
        r = await c.put(f"/restaurant/menu/groups/{group['id']}/dishes", json={"dishes": [str(uuid.uuid4())]}, headers=shop["h"])
        assert r.status_code == 404


async def test_a_size_keeps_its_english_name_until_someone_changes_it(shop):
    async with _client() as c:
        dish = await _add(c, shop, "كشري", "45", "أطباق")
        async def write(*sizes):
            assert (await c.put(f"/restaurant/menu/dishes/{dish}", json={"name": "كشري", "sizes": sizes}, headers=shop["h"])).status_code == 204
            [d] = (await _menu(c, shop))["dishes"]
            return d["sizes"], [s["name_en"] for s in d["sizes"]]
        (small, big), english = await write({"name": "صغير", "name_en": "Small", "price": "45"}, {"name": "كبير", "price": "75"})
        assert english == ["Small", None]
        same = {"id": small["id"], "name": "صغير", "price": "50"}
        assert (await write(same, big))[1] == ["Small", None]
        assert (await write({**same, "name": "وسط"}, big))[1] == ["Small", None]
        assert (await write({**same, "name": "وسط", "name_en": "Medium"}, big))[1] == ["Medium", None]
        assert (await write({**same, "name": "وسط", "name_en": None}, big))[1] == [None, None]


async def test_a_dish_runs_out_in_one_branch_and_leaves_the_menu_in_all(shop):
    async with _client() as c:
        dish = await _add(c, shop, "بامية", "150")
        for _ in range(2):  # said twice
            r = await c.put(f"/restaurant/menu/dishes/{dish}/sold-out", json={"branch_id": shop["here"], "sold_out": True}, headers=shop["h"])
            assert r.status_code == 204
        assert (await _menu(c, shop))["dishes"][0]["sold_out"] and not (await _menu(c, shop, shop["there"]))["dishes"][0]["sold_out"]
        await c.put(f"/restaurant/menu/dishes/{dish}/sold-out", json={"branch_id": shop["here"], "sold_out": False}, headers=shop["h"])
        assert not (await _menu(c, shop))["dishes"][0]["sold_out"]
        assert (await c.delete(f"/restaurant/menu/dishes/{dish}", headers=shop["h"])).status_code == 204
        assert (await _menu(c, shop))["dishes"] == []
        assert not (await c.get(f"/products/{dish}", headers=shop["h"])).json()["is_active"]


async def test_a_dish_has_a_picture_or_none(shop):
    async with _client() as c:
        dish = await _add(c, shop, "كشري", "45")
        path = f"/restaurant/menu/dishes/{dish}/picture"
        buf = io.BytesIO()
        Image.new("RGB", (40, 40), "#a33").save(buf, "PNG")
        r = await c.post(path, files={"file": ("camera", buf.getvalue(), "image/png")}, headers=shop["h"])
        assert r.status_code == 204, r.text
        assert (await _menu(c, shop))["dishes"][0]["image_url"].endswith(".png")
        assert (await c.post(path, files={"file": ("a.pdf", b"%PDF", "application/pdf")}, headers=shop["h"])).status_code == 400
        assert (await c.delete(path, headers=shop["h"])).status_code == 204
        assert (await _menu(c, shop))["dishes"][0]["image_url"] is None


async def test_the_example_menu_goes_in_one_press_and_what_was_changed_stays(shop):
    async with _client() as c:
        assert (await c.post("/restaurant/menu/example", headers=shop["h"])).status_code == 204
        assert (await c.post("/restaurant/menu/example", headers=shop["h"])).status_code == 409  # on an empty menu only
        menu = await _menu(c, shop)
        assert len(menu["dishes"]) == 20 and all(d["is_demo"] for d in menu["dishes"])
        said = [*menu["sections"], *menu["dishes"], *menu["groups"], *[c for g in menu["groups"] for c in g["choices"]], *[s for d in menu["dishes"] for s in d["sizes"]]]
        assert all(x["name_en"] and x["name_en"].isascii() or x["name_en"] == "Pasta béchamel" for x in said), said
        koshary, pasta = menu["dishes"][:2]
        assert [s["price"] for s in koshary["sizes"]] == ["45.00", "60.00", "75.00"] and koshary["groups"] == [menu["groups"][0]["id"]]
        # One is now theirs, one ran out, and one section moved to the bar.
        sections = {s["id"]: s["name"] for s in menu["sections"]}
        body = {"name": "كشري البيت", "section": sections[koshary["section_id"]], "sizes": koshary["sizes"], "groups": [{**menu["groups"][0]}]}
        r = await c.put(f"/restaurant/menu/dishes/{koshary['id']}", json=body, headers=shop["h"])
        assert r.status_code == 204, r.text
        await c.put(f"/restaurant/menu/dishes/{pasta['id']}/sold-out", json={"branch_id": shop["here"], "sold_out": True}, headers=shop["h"])
        await c.post("/restaurant/stations", json={"branch_id": shop["here"], "name": "البار", "how": "screen", "sections": list(sections)}, headers=shop["h"])

        plan = (await c.get("/platform/samples/plan", headers=shop["h"])).json()
        r = await c.post("/platform/wipe-demo", json={"token": plan["token"]}, headers=shop["h"])
        assert r.status_code == 200, r.text
        menu = await _menu(c, shop)
        assert [(d["name"], d["is_demo"], len(d["sizes"])) for d in menu["dishes"]] == [("كشري البيت", False, 3)]
        assert [g["dishes"] for g in menu["groups"]] == [[koshary["id"]]] and [s["name"] for s in menu["sections"]] == ["أطباق"]


async def _floor(r, status=200) -> list[dict]:
    assert r.status_code == status, r.text
    return r.json()["halls"]


async def test_how_many_tables_makes_a_hall_with_them(shop):
    async with _client() as c:
        h, here = shop["h"], shop["here"]
        [hall] = await _floor(await c.post("/restaurant/tables", json={"branch_id": here, "count": 12}, headers=h), 201)
        assert (hall["name"], [t["name"] for t in hall["tables"]], {t["seats"] for t in hall["tables"]}) == ("الصالة", [str(n) for n in range(1, 13)], {4})
        halls = await _floor(await c.post("/restaurant/halls", json={"branch_id": here, "name": "التراس"}, headers=h), 201)
        terrace = halls[1]
        halls = await _floor(await c.post("/restaurant/tables", json={"branch_id": here, "hall_id": terrace["id"], "count": 2, "seats": 2}, headers=h), 201)
        assert [t["name"] for t in halls[1]["tables"]] == ["13", "14"]  # a number is one in the branch

        seven = hall["tables"][6]
        taken = await c.put(f"/restaurant/tables/{seven['id']}", json={"name": "13", "seats": 4, "hall_id": hall["id"]}, headers=h)
        assert taken.status_code == 409 and "«13»" in taken.json()["detail"]
        halls = await _floor(await c.put(f"/restaurant/tables/{seven['id']}", json={"name": "VIP", "seats": 8, "hall_id": terrace["id"]}, headers=h))
        assert ("VIP", 8) in [(t["name"], t["seats"]) for t in halls[1]["tables"]] and len(halls[0]["tables"]) == 11

        order = [t["id"] for t in reversed(halls[0]["tables"])]
        halls = await _floor(await c.put(f"/restaurant/halls/{hall['id']}/order", json={"tables": order}, headers=h))
        assert [t["id"] for t in halls[0]["tables"]] == order

        full = await c.delete(f"/restaurant/halls/{terrace['id']}", headers=h)
        assert full.status_code == 409 and "«التراس»" in full.json()["detail"]
        for t in halls[1]["tables"]:
            await _floor(await c.delete(f"/restaurant/tables/{t['id']}", headers=h))
        assert len(await _floor(await c.delete(f"/restaurant/halls/{terrace['id']}", headers=h))) == 1
        # Its number is free again, and so is the hall's name.
        await _floor(await c.post("/restaurant/halls", json={"branch_id": here, "name": "التراس"}, headers=h), 201)
        assert (await c.post("/restaurant/tables", json={"branch_id": here, "count": 190}, headers=h)).status_code == 409


async def test_a_branch_without_tables_has_none(shop):
    async with _client() as c:
        for r in (await c.get("/restaurant/halls", params={"branch_id": shop["there"]}, headers=shop["h"]),
                  await c.post("/restaurant/tables", json={"branch_id": shop["there"], "count": 3}, headers=shop["h"]),
                  await c.post("/restaurant/stations", json={"branch_id": shop["there"], "name": "البار", "how": "screen"}, headers=shop["h"])):
            assert r.status_code == 404 and "فرع الدقي" in r.json()["detail"], r.text
        # The menu and the kitchen are never a switch.
        assert (await _menu(c, shop, shop["there"]))["dishes"] == []
        r = await c.put("/restaurant/stations/main", json={"branch_id": shop["there"], "name": "المطبخ", "how": "none"}, headers=shop["h"])
        assert r.status_code == 200 and [s["how"] for s in r.json()["stations"]] == ["none"]


async def test_each_section_goes_to_who_makes_it(shop):
    async with _client() as c:
        h, here = shop["h"], shop["here"]
        await _add(c, shop, "كفتة", "140", "مشويات")
        lemon = await _add(c, shop, "ليمون", "45", "مشروبات")
        sections = {s["name"]: s["id"] for s in (await _menu(c, shop))["sections"]}
        assert (await c.get("/restaurant/stations", params={"branch_id": here}, headers=h)).json() == {"stations": []}  # reading writes nothing

        r = await c.post("/restaurant/stations", json={"branch_id": here, "name": "البار", "how": "screen", "sections": [sections["مشروبات"]]}, headers=h)
        assert r.status_code == 201, r.text
        kitchen, bar = r.json()["stations"]
        assert (kitchen["name"], kitchen["main"], kitchen["how"]) == ("المطبخ", True, None) and bar["sections"] == [sections["مشروبات"]]

        # One drink is made in the kitchen, in this branch.
        dish = {"name": "ليمون", "price": "45", "section": "مشروبات", "station": {"branch_id": here, "station_id": kitchen["id"]}}
        assert (await c.put(f"/restaurant/menu/dishes/{lemon}", json=dish, headers=h)).status_code == 204
        assert next(d for d in (await _menu(c, shop))["dishes"] if d["id"] == lemon)["station_id"] == kitchen["id"]

        # The oven takes what the bar had; a section has one maker.
        r = await c.post("/restaurant/stations", json={"branch_id": here, "name": "الفرن", "how": "paper", "sections": list(sections.values())}, headers=h)
        assert [len(s["sections"]) for s in r.json()["stations"]] == [0, 0, 2]
        assert (await c.post("/restaurant/stations", json={"branch_id": here, "name": "الفرن", "how": "paper"}, headers=h)).status_code == 409
        oven = r.json()["stations"][2]["id"]
        assert [s["name"] for s in (await c.delete(f"/restaurant/stations/{oven}", headers=h)).json()["stations"]] == ["المطبخ", "البار"]
        main = await c.delete(f"/restaurant/stations/{kitchen['id']}", headers=h)
        assert main.status_code == 409 and "«المطبخ»" in main.json()["detail"]


async def test_who_sets_it_up_and_whose_it_is(shop):
    async with _client() as c:
        waiter = await _user(shop["id"], "cashier", ["restaurant:serve"])
        assert (await c.post("/restaurant/menu/dishes", json={"name": "كشري"}, headers=waiter)).status_code == 403
        dish = await _add(c, shop, "كشري", "45")
        [hall] = await _floor(await c.post("/restaurant/tables", json={"branch_id": shop["here"], "count": 1}, headers=shop["h"]), 201)

        other = await _workspace()
        stranger = await _user(other, "admin")
        for r in (await c.get("/restaurant/menu", params={"branch_id": shop["here"]}, headers=stranger),
                  await c.put(f"/restaurant/menu/dishes/{dish}", json={"name": "x", "price": "1"}, headers=stranger),
                  await c.delete(f"/restaurant/menu/dishes/{dish}", headers=stranger)):
            assert r.status_code == 404, r.text
        current_tenant_id.set(None)
        async with AsyncSessionLocal() as db:
            db.add(WorkspaceChoice(tenant_id=other, name="restaurant.tables", place_id=other, value="on"))
            await db.commit()
        r = await c.put(f"/restaurant/halls/{hall['id']}", json={"name": "x"}, headers=stranger)
        assert r.status_code == 404 and "المكان ده مش موجود" in r.json()["detail"], r.text
