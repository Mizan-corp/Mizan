"""Papers that print by themselves (platform/printing/papers.py, stations.py): nothing twice, nothing lost, and the sender is told."""
import asyncio
import os
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text

from app.activities.general.modules.inventory.models import Warehouse
from app.db.base import AsyncSessionLocal, engine
from app.platform.printing import papers, receipt
from app.platform.printing.models import PrintPaper
from app.platform.printing.papers import Papers, Place, send_paper, withdraw
from app.platform.tenancy.context import current_tenant_id
from tests.test_route_security_sweep import _client, _user, _workspace

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")
KITCHEN, BAR = "sales.kitchen", "sales.bar"


class Device:
    """A browser beside a printer, with the page open."""

    def __init__(self, shop, places=(KITCHEN,), device=None):
        self.shop, self.places, self.device = shop, list(places), device or str(uuid.uuid4())
        self.page, self.first, self.printed = str(uuid.uuid4()), True, []

    async def turn(self, **more):
        r = await self.shop.post("/print/stations/turn", {"branch_id": self.shop.here, "places": self.places, "device": self.device, "page": self.page,
                                                          "start": self.first, "printed": self.printed, **more})
        assert r.status_code == 200, r.text
        self.first, self.printed = False, []
        return r.json()

    async def prints(self, **more):
        """The next paper, printed: it says so with its next question."""
        got = (await self.turn(**more))["paper"]
        if got:
            self.printed = [{"id": got["id"], "times": got["times"]}]
        return got


class Shop:
    def __init__(self, tid, here, there, h, client):
        self.id, self.here, self.there, self.h, self.client = tid, str(here), str(there), h, client

    async def post(self, path, body, h=None):
        return await self.client.post(path, json=body, headers=h or self.h)

    async def get(self, path, h=None, **params):
        return await self.client.get(path, params=params, headers=h or self.h)

    def place(self, id=KITCHEN):
        return Place(uuid.UUID(self.here), id, "المطبخ" if id == KITCHEN else "البار", "pos")

    async def db(self, do):
        current_tenant_id.set(self.id)
        try:
            async with AsyncSessionLocal() as s:
                out = await do(s)
                await s.commit()
                return out
        finally:
            current_tenant_id.set(None)

    async def send(self, key, by=None, place=KITCHEN):
        await self.db(lambda s: send_paper(s, self.place(place), key=key, title=f"ترابيزة {key}", body=receipt.about(f"ترابيزة {key}"), sent_by=by))

    async def older(self, by: timedelta, column="asked_at", table="print_papers"):
        await self.db(lambda s: s.execute(text(f"UPDATE {table} SET {column} = {column} - CAST(:by AS interval) WHERE tenant_id = :t"),
                                          {"by": by, "t": self.id}))

    async def me(self):
        return (await self.get("/auth/me")).json()["id"]


@pytest.fixture
async def shop(monkeypatch):
    await engine.dispose()
    tid, here, there = await _workspace(), uuid.uuid4(), uuid.uuid4()
    async with AsyncSessionLocal() as s:
        s.add_all([Warehouse(id=here, tenant_id=tid, code="A", name="فرع المعادي"), Warehouse(id=there, tenant_id=tid, code="B", name="فرع الدقي")])
        await s.commit()

    async def places(db, branches):
        return [Place(b, i, n, "pos") for b in branches for i, n in ((KITCHEN, "المطبخ"), (BAR, "البار"))]

    monkeypatch.setattr(papers, "modules", lambda: {"sales": Papers(places)})
    async with _client() as client:
        yield Shop(tid, here, there, await _user(tid, "admin"), client)
    current_tenant_id.set(None)
    await engine.dispose()


async def test_papers_come_out_in_order_once_each(shop):
    for key in ("1", "2", "2"):  # the module sent the second twice
        await shop.send(key)
    d = Device(shop)
    first = await d.turn()
    assert first["waiting"] == 2 and "ترابيزة 1" in first["paper"]["html"] and "نسخة تانية" not in first["paper"]["html"]
    # The answer was lost: the same copy again, not a second one.
    assert (await d.prints())["times"] == 1
    second = (await d.prints())["html"]
    assert "ترابيزة 2" in second and second.rindex("@page{size:auto}") > second.rindex("size:80mm")
    assert await d.turn() == {"paper": None, "waiting": 0, "old": 0, "old_since": None, "elsewhere": []}


async def test_two_devices_never_get_the_same_paper(shop):
    for n in range(6):
        await shop.send(str(n))
    devices = [Device(shop), Device(shop), Device(shop)]
    got = []
    for _ in range(7):
        got += [p["title"] for p in await asyncio.gather(*(d.prints() for d in devices)) if p]
    assert sorted(got) == sorted(f"ترابيزة {n}" for n in range(6))
    assert [(await d.turn())["elsewhere"] for d in devices].count([KITCHEN]) == 2


async def test_a_second_tab_waits_and_a_page_opened_again_goes_on(shop):
    d = Device(shop)
    await d.turn()
    tab = Device(shop, device=d.device)
    assert (await tab.turn())["elsewhere"] == []  # the page opened last on one device is the one that prints
    assert (await d.turn())["elsewhere"] == [KITCHEN]
    # Closing it frees the place at once.
    assert (await shop.post("/print/stations/leave", {"page": tab.page})).status_code == 204
    assert (await d.turn())["elsewhere"] == []


async def test_nothing_is_lost_when_the_device_goes(shop):
    await shop.send("1")
    broken, spare = Device(shop), Device(shop)
    assert (await broken.turn())["paper"]  # and it died before it said so
    assert (await spare.turn())["paper"] is None
    await shop.older(timedelta(minutes=3), "seen_at", "print_stations")
    paper = await spare.prints()
    assert paper["times"] == 2 and "نسخة تانية" in paper["html"]  # it may be on paper already
    # The first wakes up and says it printed: that says nothing about the second copy.
    broken.printed = [{"id": paper["id"], "times": 1}]
    assert (await broken.turn())["elsewhere"] == [KITCHEN]
    assert (await spare.turn())["waiting"] == 0


async def test_print_from_here_takes_the_place(shop):
    a, b = Device(shop, (BAR, KITCHEN)), Device(shop)
    await a.turn()
    assert (await b.turn(take=True))["elsewhere"] == []
    assert (await a.turn())["elsewhere"] == [KITCHEN]


async def test_what_waited_long_asks_first(shop):
    for key in ("1", "2"):
        await shop.send(key)
    await shop.older(timedelta(hours=2))
    await shop.send("3")
    d = Device(shop)
    assert (await d.prints())["title"] == "ترابيزة 3"
    answer = await d.turn()
    assert answer["paper"] is None and answer["old"] == 2
    assert datetime.fromisoformat(answer["old_since"]) < datetime.now(UTC) - timedelta(minutes=15)
    at = {"branch_id": shop.here, "places": [KITCHEN]}
    assert (await shop.post("/print/stations/old", {**at, "print": True})).status_code == 204
    assert [(await d.prints())["title"], (await d.prints())["title"]] == ["ترابيزة 1", "ترابيزة 2"]
    await d.turn()
    await shop.send("4")
    await shop.older(timedelta(hours=2))
    await shop.post("/print/stations/old", {**at, "print": False})
    assert await d.turn() == {"paper": None, "waiting": 0, "old": 0, "old_since": None, "elsewhere": []}


async def test_a_paper_asked_for_again_says_so(shop):
    await shop.send("1")
    d = Device(shop)
    paper = await d.prints()
    await d.turn()
    last = (await shop.get("/print/papers", branch_id=shop.here, place=KITCHEN)).json()
    assert [(p["id"], p["times"]) for p in last] == [(paper["id"], 1)]
    assert (await shop.post(f"/print/papers/{paper['id']}/again", {})).status_code == 204
    d.printed = [{"id": paper["id"], "times": 1}]  # said again, as its answer was lost: not about the new copy
    copy = await d.prints()
    assert copy["times"] == 2 and "نسخة تانية" in copy["html"]
    await d.turn()
    assert (await d.turn())["waiting"] == 0


async def test_the_sender_is_told_after_a_minute(shop):
    me, other = await shop.me(), await _user(shop.id, "manager")
    await shop.send("1", by=me)
    assert (await shop.get("/print/papers/late")).json() == {"papers": [], "coming": True, "watch": True}
    await shop.older(timedelta(minutes=2))
    said = (await shop.get("/print/papers/late")).json()
    assert [(p["title"], p["place"], p["station"]) for p in said["papers"]] == [("ترابيزة 1", "المطبخ", "none")] and not said["coming"]
    assert (await shop.get("/print/papers/late", h=other)).json() == {"papers": [], "coming": True, "watch": True}  # theirs too, if nobody answers
    assert (await shop.get("/print/papers/late", h=await _user(shop.id, "cashier"))).json() == {"papers": [], "coming": False, "watch": False}
    d = Device(shop)
    await d.turn()  # there, but it doesn't come out: a window is open, or the printer is off
    assert (await shop.get("/print/papers/late")).json()["papers"][0]["station"] == "on"
    ids = [p["id"] for p in said["papers"]]
    assert (await shop.post("/print/papers/known", {"papers": ids}, h=other)).status_code == 204
    assert len((await shop.get("/print/papers/late")).json()["papers"]) == 1  # not theirs to answer
    await shop.post("/print/papers/known", {"papers": ids})
    assert (await shop.get("/print/papers/late")).json()["papers"] == []
    assert (await d.turn())["waiting"] == 1  # it still prints


async def test_taking_a_paper_back(shop):
    for key in ("1", "2"):
        await shop.send(key)
    d = Device(shop)
    await d.turn()  # has the first
    assert await shop.db(lambda s: withdraw(s, "1")) is False
    assert await shop.db(lambda s: withdraw(s, "2")) is True
    assert (await d.prints())["title"] == "ترابيزة 1"
    assert (await d.turn())["waiting"] == 0
    await shop.send("3")
    await shop.older(timedelta(minutes=2))
    [told] = (await shop.get("/print/papers/late")).json()["papers"]
    assert (await shop.post("/print/papers/known", {"papers": [told["id"]]})).status_code == 204
    assert await shop.db(lambda s: withdraw(s, "3")) is False  # they were told: it can't be taken back in silence


async def test_trying_it(shop):
    d = Device(shop, (KITCHEN, BAR))
    await d.turn()
    at = {"branch_id": shop.here, "places": [KITCHEN, BAR]}
    for _ in range(2):  # pressed twice: the first is not wanted any more
        assert (await shop.post("/print/stations/try", at)).status_code == 204
    got = [await d.prints(), await d.prints()]
    assert [p["test"] for p in got] == [True, True] and {p["place"] for p in got} == {"المطبخ", "البار"} and "ورقة تجربة" in got[0]["html"]
    assert (await d.turn())["waiting"] == 0
    await shop.post("/print/stations/works", {**at, "places": [KITCHEN], "works": True})
    places = (await shop.get("/print/stations")).json()["places"]
    assert {(p["name"], p["on"], p["works"]) for p in places if p["branch_id"] == shop.here} == {("المطبخ", True, True), ("البار", True, False)}


async def test_only_ones_own_places_and_branches(shop):
    nobody, cashier = await _user(shop.id, "cashier", []), await _user(shop.id, "cashier")
    assert (await shop.get("/print/stations", h=nobody)).json()["places"] == []
    at = {"branch_id": shop.here, "places": [KITCHEN]}
    for path, body in (("/print/stations/turn", {**at, "device": str(uuid.uuid4()), "page": str(uuid.uuid4())}), ("/print/stations/try", at),
                       ("/print/stations/works", {**at, "works": True}), ("/print/stations/old", {**at, "print": True})):
        assert (await shop.post(path, body, h=nobody)).status_code == 404, path
        assert (await shop.post(path, body, h=cashier)).status_code == 404, path  # not on this branch
        assert (await shop.post(path, {**body, "places": ["sales.none"]})).status_code == 404, path
    await shop.send("1")
    paper = await shop.db(lambda s: s.scalar(select(PrintPaper.id)))
    assert (await shop.post(f"/print/papers/{paper}/again", {}, h=cashier)).status_code == 404
    other = await _user(await _workspace(), "admin")
    assert (await shop.post(f"/print/papers/{paper}/again", {}, h=other)).status_code == 404


async def titles(shop, h=None):
    return [p["title"] for p in (await shop.get("/print/papers/late", h=h)).json()["papers"]]


async def test_a_late_paper_nobody_answered_reaches_the_manager(shop):
    waiter = await _user(shop.id, "cashier")
    sender = (await shop.get("/auth/me", h=waiter)).json()["id"]
    await shop.send("1", by=sender)
    await shop.older(timedelta(minutes=2))
    assert await titles(shop, waiter) == ["ترابيزة 1"] and await titles(shop) == []  # the sender has seen it: their turn
    await shop.older(timedelta(minutes=2))
    assert await titles(shop, waiter) == await titles(shop) == ["ترابيزة 1"]
    paper = (await shop.get("/print/papers/late")).json()["papers"][0]["id"]
    assert (await shop.post("/print/papers/known", {"papers": [paper]})).status_code == 204
    assert await titles(shop, waiter) == await titles(shop) == []  # one press is for everyone


async def test_a_paper_with_nobody_to_tell_reaches_the_manager_at_once(shop):
    waiter, another = await _user(shop.id, "cashier"), await _user(shop.id, "cashier")
    await shop.send("1", by=(await shop.get("/auth/me", h=waiter)).json()["id"])
    await shop.send("2")  # from the website
    assert await titles(shop) == []
    await shop.older(timedelta(seconds=70))
    assert await titles(shop) == ["ترابيزة 2"]
    await shop.older(timedelta(seconds=30))
    assert sorted(await titles(shop)) == ["ترابيزة 1", "ترابيزة 2"]  # the waiter's phone never asked: it is off
    assert await titles(shop, another) == []


async def test_a_branchs_late_paper_reaches_the_manager_who_works_there(shop):
    """Neither has «كل الفروع»: one works in the paper's branch, the other in the next."""
    here, there = await _user(shop.id, "manager"), await _user(shop.id, "manager")
    ids = {w: uuid.UUID((await shop.get("/auth/me", h=h)).json()["id"]) for w, h in ((shop.here, here), (shop.there, there))}
    for branch, who in ids.items():
        await shop.db(lambda s, b=branch, u=who: s.execute(text("INSERT INTO user_warehouses (user_id, warehouse_id) VALUES (:u, :b) ON CONFLICT DO NOTHING"), {"u": u, "b": uuid.UUID(b)}))
        await shop.db(lambda s, b=branch, u=who: s.execute(text("DELETE FROM user_warehouses WHERE user_id = :u AND warehouse_id <> :b"), {"u": u, "b": uuid.UUID(b)}))
    await shop.db(lambda s: s.execute(text("UPDATE users SET all_branches = false WHERE id = ANY(:ids)"), {"ids": list(ids.values())}))
    await shop.send("1")  # from the website
    assert (await shop.get("/print/papers/late", h=here)).json() == {"papers": [], "coming": True, "watch": True}
    await shop.older(timedelta(seconds=70))
    assert await titles(shop, here) == ["ترابيزة 1"]
    assert (await shop.get("/print/papers/late", h=there)).json() == {"papers": [], "coming": False, "watch": False}
    late = (await shop.get("/print/papers/late", h=here)).json()["papers"][0]["id"]
    await shop.post("/print/papers/known", {"papers": [late]}, h=there)
    assert await titles(shop, here) == ["ترابيزة 1"], "nor does the other branch's manager answer for it"
    await shop.post("/print/papers/known", {"papers": [late]}, h=here)
    assert await titles(shop, here) == []


async def test_a_paper_they_told_the_kitchen_of_says_so(shop):
    for key in ("1", "2"):
        await shop.send(key, by=await shop.me())
    await shop.older(timedelta(minutes=2))
    late = (await shop.get("/print/papers/late")).json()["papers"]
    await shop.post("/print/papers/known", {"papers": [p["id"] for p in late if p["title"] == "ترابيزة 1"]})
    d = Device(shop)
    told, untold = await d.prints(), await d.prints()
    assert "اتبلّغتوا بيها" in told["html"] and "نسخة تانية" not in told["html"] and "اتبلّغتوا بيها" not in untold["html"]
    await d.turn()
    # Asked for again, it is a second copy and nothing else.
    await shop.post(f"/print/papers/{told['id']}/again", {})
    copy = await d.turn()
    assert "نسخة تانية" in copy["paper"]["html"] and "اتبلّغتوا بيها" not in copy["paper"]["html"]


async def test_the_time_of_the_order_is_on_the_paper(shop):
    await shop.send("1")
    await shop.send("2")
    await shop.db(lambda s: s.execute(text("UPDATE print_papers SET sent_at = sent_at - interval '6 minutes' WHERE tenant_id = :t AND key = '2'"), {"t": shop.id}))
    d = Device(shop)
    papers = {p["title"]: p["html"] for p in (await d.prints(), await d.prints())}
    assert '<p class="asked">وقت الطلب' in papers["ترابيزة 1"] and '<p class="asked cold">وقت الطلب' in papers["ترابيزة 2"]
    await d.turn()
    await shop.post("/print/stations/try", {"branch_id": shop.here, "places": [KITCHEN]})
    test = (await d.turn())["paper"]["html"]
    assert "وقت الطلب" not in test and "لو شايف السهمين، العرض مظبوط." in test and "►" in test


async def test_a_quarter_of_an_hour_is_long(shop):
    await shop.send("1")
    await shop.older(timedelta(minutes=14))
    assert (await Device(shop).turn())["waiting"] == 1
    await shop.older(timedelta(minutes=2), "asked_at")
    assert (await Device(shop).turn(take=True))["old"] == 1


async def test_the_roll_follows_the_page(shop):
    await shop.send("1")
    assert "size:58mm" in (await Device(shop).turn(width="58mm"))["paper"]["html"]
