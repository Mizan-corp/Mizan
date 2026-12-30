"""What the review asks the manager, and what he decides about counts that came after the approval."""
import uuid
from datetime import UTC, datetime
from decimal import Decimal as D

from tests.test_c_stock_pur import cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_product_counting import _add, _client, _count, _known, _sell, _shop, _sql
from tests.test_stocktake_approval import _decide, _post
from tests.test_stocktake_two_phones import DESK, FLOOR, STORE, URL, _approves, _begin, _here, _of, _printed, _review, _sends


async def _named(c, env, st, phone, name, qty, barcode=None, who="storekeeper") -> str:
    """Names a product on a phone and counts it; the product it became."""
    new = str(uuid.uuid4())
    now = datetime.now(UTC).isoformat()
    said = await _post(c, env, f"/{st}/entries", {
        "sent_at": now, "device_id": phone, "device_kind": "android", "products": [{"id": new, "name": name, "barcode": barcode}],
        "entries": [{"id": str(uuid.uuid4()), "product_id": new, "op": "set", "qty": str(qty), "counted_at": now, "elsewhere": "0"}]}, who)
    return said["products"][0]["product_id"]


async def _late(c, env, st, pid) -> dict:
    return next(x for x in (await _review(c, env, st))["late_lines"] if x["product_id"] == str(pid))


async def _settle(c, env, st, pid, decision, entries=None, who="manager", ok=200):
    entries = entries or (await _late(c, env, st, pid))["entries"]
    return await _post(c, env, f"/{st}/late/{pid}", {"decision": decision, "entries": entries}, who, ok)


async def test_a_shelf_counted_twice_is_asked_about_on_products_counted_before_too():
    env = await _shop()
    async with _client() as c:
        two, phones, whole, right = [await _add(env, c, n) for n in ("ماوس", "كيبورد", "شاشة", "سماعة")]
        await _count(env, c, {two: 10, phones: 5, whole: 9, right: 8})
        st = await _begin(c, env)
        await _sends(c, env, st, STORE, {two: 10, phones: 5, whole: 5, right: 4})
        await _sends(c, env, st, DESK, {two: 10, right: 4}, who="manager")
        await _sends(c, env, st, FLOOR, {phones: 5}, ago=5)
        await _sends(c, env, st, FLOOR, {whole: 12}, elsewhere="5", ago=4)  # his screen showed the 5, and he typed over it
        await _here(c, env, st, FLOOR, kind="iphone")
        seen = await _review(c, env, st)
        assert {p: _of(seen, p)["ask"] for p in (two, phones, whole, right)} == {two: "two_people", phones: "two_people", whole: None, right: None}
        assert {(p["user_id"], p["kind"], D(p["qty"])) for p in _of(seen, phones)["parts"]} == {
            (str(env["users"]["storekeeper"]), k, D(5)) for k in ("android", "iphone")}
        assert {p["user_id"] for p in _of(seen, two)["parts"]} == {str(env["users"][w]) for w in ("storekeeper", "manager")}
        await _decide(c, env, st, {two: "keep"})
        assert _of(await _review(c, env, st), two)["ask"] is None


async def test_an_accountant_reads_and_prints_the_record_and_changes_nothing():
    env = await _shop()
    async with _client() as c:
        a = await _add(env, c, "ماوس")
        await _count(env, c, {a: 10})
        st = await _begin(c, env)
        await _sends(c, env, st, DESK, {a: 8}, who="manager")
        books, floor = env["h"]["accountant"], env["h"]["storekeeper"]

        async def reads(path, h, ok=200, **q):
            r = await c.get(f"{URL}{path}", headers=h, params=q)
            assert r.status_code == ok, r.text
            return r.json()
        await reads(f"/{st}/review", books, 403)  # open: not a record yet
        approved = await _approves(c, env, st)
        assert (approved["closed_by_name"], bool(approved["closed_at"])) == ("manager", True)  # said by the approval itself
        seen = await reads(f"/{st}/review", books)
        assert (seen["closed_by_name"], D(seen["totals"]["short"]["value"])) == ("manager", D(-120))
        assert D((await reads(f"/{st}", books))["net"]) == D(-120)
        past = await reads("", books, warehouse_id=str(env["a"]))
        assert [(x["id"], D(x["net"])) for x in past] == [(st, D(-120))]
        assert (await reads(f"/{st}", floor))["net"] is None  # who counts sees no money
        await reads(f"/{st}/review", floor, 403)
        await reads(f"/{st}/products", books, 403)
        await _sends(c, env, st, STORE, {a: 9}, ago=5)
        await _settle(c, env, st, a, "added", entries=1, who="accountant", ok=403)
        await _post(c, env, f"/{st}/cancel", {}, "accountant", 403)
        token = (await c.post("/auth/print-token", headers=books, json={})).json()["token"]
        assert (await c.get(f"{URL}/print/{st}", params={"token": token})).status_code == 200


async def test_the_count_is_right_is_said_of_the_number_he_saw():
    env = await _shop()
    async with _client() as c:
        a, b = await _add(env, c, "مسامير"), await _add(env, c, "صواميل")
        await _count(env, c, {a: 10, b: 10})
        st = await _begin(c, env)
        await _sends(c, env, st, STORE, {a: 200, b: 200})
        assert _of(await _review(c, env, st), a)["ask"] == "slip"

        async def keep(pid, counted, ok=200):
            r = await c.put(f"{URL}/{st}/decisions", headers=env["h"]["manager"], json={"items": [{"product_id": str(pid), "decision": "keep", "counted": counted}]})
            assert r.status_code == ok, r.text
            return r.json()
        await keep(a, "20", 409)
        assert _of(await keep(a, "200"), a)["ask"] is None
        await keep(b, "200")
        more = {"id": str(uuid.uuid4())}
        await _sends(c, env, st, FLOOR, {a: 40}, op="add", ago=2, **more)
        seen = await _review(c, env, st)
        assert (_of(seen, a)["counted"], _of(seen, a)["ask"], _of(seen, b)["ask"]) == ("240.000", "slip", None)
        await keep(a, "240")
        await _sends(c, env, st, FLOOR, {a: 40}, op="add", ago=2, **more)  # the same one, sent again
        assert _of(await _review(c, env, st), a)["ask"] is None


async def test_he_decides_on_each_product_that_came_after_the_approval():
    env = await _shop()
    async with _client() as c:
        a, b, new = await _add(env, c, "ماوس"), await _add(env, c, "كيبورد"), await _add(env, c, "شاشة")
        await _count(env, c, {a: 15, b: 7})
        st = await _begin(c, env)
        await _here(c, env, st, STORE)
        await _sends(c, env, st, DESK, {a: 10}, who="manager")
        await _approves(c, env, st, without_phones=True)
        await _sell(env, c, a, 2)  # 8 left
        await _sends(c, env, st, STORE, {a: 5, b: 9, new: 3})
        x = await _late(c, env, st, a)
        assert (D(x["approved"]), D(x["counted"]), D(x["balance"]), D(x["would_be"]), x["blocked"], x["decision"]) == (10, 15, 8, 13, None, None)
        assert (await _late(c, env, st, new))["balance"] is None
        past = lambda: c.get(URL, params={"warehouse_id": str(env["a"])}, headers=env["h"]["manager"])  # noqa: E731
        assert (await past()).json()[0]["late"] == 3 and await _known(env, a) == D(8)

        await _settle(c, env, st, a, "added", who="storekeeper", ok=403)
        await _settle(c, env, st, a, "added", entries=9, ok=409)
        for _ in range(2):  # pressed twice
            said = await _settle(c, env, st, a, "added", entries=1)
        await _settle(c, env, st, b, "left")
        await _settle(c, env, st, new, "added")
        assert (await _known(env, a), await _known(env, b), await _known(env, new)) == (D(13), D(7), D(3))
        assert said["late"] == 2 and (await past()).json()[0]["late"] == 0
        x, y = await _late(c, env, st, a), await _late(c, env, st, b)
        assert (x["decision"], D(x["difference"]), y["decision"], D(y["difference"])) == ("added", 5, "left", 0) and x["decided_by"] and x["decided_at"]
        assert "اتضاف للرصيد" in await _printed(c, env, st)
        # A movement says which stocktake it came from, for its note in the reader's language; a typed note has none.
        for path in ("/stock/movements", f"/products/{a}/movements"):
            rows = (await c.get(path, params={"product_id": str(a)}, headers=env["h"]["manager"])).json()["items"]
            numbers = {m["ref_type"]: m["stocktake_number"] for m in rows}
            assert numbers["stocktake"] == numbers["stocktake_late"] == 1 and numbers["count"] is None, (path, numbers)

        # Another phone turns up with more: asked about again, on top of what he added.
        await _sends(c, env, st, FLOOR, {a: 4}, who="manager", ago=8)
        x = await _late(c, env, st, a)
        assert (x["decision"], D(x["approved"]), D(x["counted"]), D(x["would_be"]), list(map(D, x["by_person"].values()))) == (None, 15, 19, 17, [D(4)])
        await _settle(c, env, st, a, "added")
        assert await _known(env, a) == D(17)
        kept = (await _sql(env, "SELECT action_type, count(*) FROM audit_log WHERE tenant_id = :t AND action_type LIKE 'late_%' GROUP BY 1 ORDER BY 1",
                           t=env["tenant_id"]))
        assert [tuple(r) for r in kept] == [("late_added", 3), ("late_left", 1)]


async def test_late_counts_of_a_product_counted_again_since_cant_be_added():
    env = await _shop()
    async with _client() as c:
        a = await _add(env, c, "ماوس")
        await _count(env, c, {a: 15})
        st = await _begin(c, env)
        await _here(c, env, st, STORE)
        await _sends(c, env, st, DESK, {a: 10}, who="manager")
        await _approves(c, env, st, without_phones=True)
        await _count(env, c, {a: 15})
        await _sends(c, env, st, STORE, {a: 5})
        assert (await _late(c, env, st, a))["blocked"] == "counted_since"
        await _settle(c, env, st, a, "added", ok=400)
        await _settle(c, env, st, a, "left")
        assert await _known(env, a) == D(15)


async def test_one_new_product_named_on_two_phones_is_one_product():
    env = await _shop()
    async with _client() as c:
        st = await _begin(c, env)
        rice = await _named(c, env, st, STORE, "أرز المطبخ", 5, barcode="6221000000505")
        assert await _named(c, env, st, DESK, "ارز  المطبخ", 3, who="manager") == rice
        line = _of(await _review(c, env, st), rice)
        assert (D(line["counted"]), line["ask"]) == (8, "two_people")
        # The name first and the barcode after it: the product gets the barcode.
        cheese = await _named(c, env, st, STORE, "جبنة رومي", 2)
        assert await _named(c, env, st, DESK, "جبنه رومى", 1, barcode="6221000000512", who="manager") == cheese
        assert (await c.get("/products/barcode/6221000000512", headers=env["h"]["manager"])).json()["id"] == cheese
        # Two barcodes are two products, and then the name alone says neither.
        other = await _named(c, env, st, DESK, "أرز المطبخ", 4, barcode="6221000000529", who="manager")
        assert other != rice and await _named(c, env, st, FLOOR, "ارز المطبخ", 1) not in (rice, other)
        # Twice on one phone: a number typed for the second must not replace the first's.
        first = await _named(c, env, st, STORE, "شاي", 6)
        assert await _named(c, env, st, STORE, "شاى", 7) != first
