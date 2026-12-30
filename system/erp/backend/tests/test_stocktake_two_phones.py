"""Several phones count one stocktake, some of them without a connection: nobody's count is lost or wiped in
silence, and an approval that leaves a phone out is a deliberate act that the record keeps."""
import json
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

from tests.test_c_stock_pur import cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_product_counting import _add, _client, _count, _known, _shop, _sql
from tests.test_stocktake_approval import _approve, _decide, _open, _post

URL = "/inventory/stocktakes"
FLOOR, STORE, DESK = (str(uuid.uuid4()) for _ in range(3))  # three browsers


async def _begin(c, env) -> str:
    """A stocktake open for hours, of what was counted a day before."""
    st = await _open(c, env)
    t = env["tenant_id"]
    await _sql(env, "UPDATE stocktakes SET started_at = now() - interval '3 hours' WHERE tenant_id = :t AND id = :s", t=t, s=st)
    await _sql(env, "UPDATE stock_movements SET created_at = created_at - interval '1 day' WHERE tenant_id = :t", t=t)
    return st


async def _here(c, env, st, phone, who="storekeeper", kind="android", opened=True, online=False, **more):
    """A phone says it is here; not `online`: it was five minutes ago, and nothing was heard from it since."""
    await _post(c, env, f"/{st}/here", {"device_id": phone, "device_kind": kind, "opened": opened, **more}, who, ok=204)
    if not online:
        await _sql(env, "UPDATE stocktake_devices SET last_seen_at = now() - interval '5 minutes' WHERE tenant_id = :t AND device_id = :d",
                   t=env["tenant_id"], d=phone)


async def _sends(c, env, st, phone, counted: dict, who="storekeeper", op="set", ago=10, elsewhere="0", waiting=0, **more):
    now = datetime.now(UTC)
    return await _post(c, env, f"/{st}/entries", {"sent_at": now.isoformat(), "device_id": phone, "device_kind": "android", "waiting": waiting, "entries": [
        {"id": str(uuid.uuid4()), "product_id": str(p), "op": op, "qty": str(q), "counted_at": (now - timedelta(minutes=ago)).isoformat(),
         "elsewhere": elsewhere if op == "set" else None, **more} for p, q in counted.items()]}, who)


async def _sees(c, env, st, phone, pid, who="storekeeper") -> tuple:
    """What a phone's screen shows of a person's own number, and how much of it is from their other phones."""
    r = await c.get(f"{URL}/{st}/products", params={"device_id": phone}, headers=env["h"][who])
    row, me = next(p for p in r.json()["products"] if p["id"] == str(pid)), str(env["users"][who])
    return D(row["counted"].get(me, 0)), D(row["elsewhere"].get(me, 0))


async def _review(c, env, st, phone=DESK) -> dict:
    r = await c.get(f"{URL}/{st}/review", params={"device_id": phone}, headers=env["h"]["manager"])
    assert r.status_code == 200, r.text
    return r.json()


def _of(review, pid):
    return next(x for x in review["lines"] if x["product_id"] == str(pid))


async def _approves(c, env, st, phone=DESK, ok=200, **more):
    return await _post(c, env, f"/{st}/approve", {"version": (await _review(c, env, st, phone))["version"], "device_id": phone, **more}, ok=ok)


async def _printed(c, env, st) -> str:
    token = (await c.post("/auth/print-token", headers=env["h"]["manager"], json={})).json()["token"]
    page = await c.get(f"{URL}/print/{st}", params={"token": token})
    assert page.status_code == 200, page.text
    return page.text


async def test_one_login_on_two_phones_adds_up_whatever_each_typed():
    env = await _shop()
    async with _client() as c:
        a = await _add(env, c, "ماوس")
        await _count(env, c, {a: 15})
        st = await _begin(c, env)
        await _sends(c, env, st, FLOOR, {a: 10}, ago=20)
        await _sends(c, env, st, STORE, {a: 5}, ago=10)  # it had no connection: its screen showed 0
        x = _of(await _review(c, env, st), a)
        assert (D(x["counted"]), x["status"]) == (D(15), "same")
        assert await _sees(c, env, st, STORE, a) == (D(15), D(10)) and await _sees(c, env, st, FLOOR, a) == (D(15), D(5))
        # Typed over what is on the screen, it is the whole number: on that phone, and on a third one.
        await _sends(c, env, st, STORE, {a: 14}, elsewhere="10", ago=5)
        assert await _sees(c, env, st, STORE, a) == (D(14), D(10))
        await _sends(c, env, st, DESK, {a: 12}, elsewhere="14", ago=4)
        assert await _sees(c, env, st, FLOOR, a) == (D(12), D(2))
        await _sends(c, env, st, FLOOR, {a: 1}, op="add", ago=3)
        assert (await _sees(c, env, st, DESK, a))[0] == D(13)


async def test_a_phone_is_told_which_of_its_entries_are_in_the_numbers():
    """Closed or cut off while it was sending, it still holds what arrived, and would count it on top."""
    env = await _shop()
    async with _client() as c:
        a = await _add(env, c, "ماوس")
        st = await _begin(c, env)
        await _sends(c, env, st, STORE, {a: 11}, op="add")
        await _sends(c, env, st, FLOOR, {a: 2}, op="add")
        ids = {str(r.device_id): str(r.id) for r in await _sql(env, "SELECT id, device_id FROM stocktake_entries WHERE stocktake_id = :s", s=st)}

        async def has(**asks) -> list:
            return (await c.get(f"{URL}/{st}/products", params=asks, headers=env["h"]["storekeeper"])).json()["has"]

        assert await has(device_id=STORE) == [ids[STORE]] and await has(device_id=FLOOR) == [ids[FLOOR]]
        assert await has(device_id=DESK) == [] and await has() == []


async def test_a_page_from_before_phones_had_names_still_replaces_the_persons_number():
    env = await _shop()
    async with _client() as c:
        a = await _add(env, c, "ماوس")
        st = await _begin(c, env)
        await _sends(c, env, st, None, {a: 10}, elsewhere=None, ago=20)
        await _sends(c, env, st, None, {a: 7}, elsewhere=None, ago=10)
        assert await _sees(c, env, st, FLOOR, a) == (D(7), D(7))
        assert [p["device_id"] for p in (await _review(c, env, st))["phones"]] == [str(uuid.UUID(int=0))]


async def test_approving_past_a_phone_that_hasnt_finished_is_said_and_kept():
    env = await _shop()
    async with _client() as c:
        a = await _add(env, c, "ماوس")
        await _count(env, c, {a: 15})
        st = await _begin(c, env)
        await _here(c, env, st, STORE, kind="iphone")  # opened it, then lost its connection: nothing it counted came
        await _here(c, env, st, DESK, who="manager", kind="computer")
        await _here(c, env, st, FLOOR, who="manager")  # the owner's own second phone
        await _sends(c, env, st, DESK, {a: 10}, who="manager")
        out = (await _review(c, env, st))["phones"]
        assert [(p["full_name"], p["kind"], p["last_entry_at"]) for p in out] == [("storekeeper", "iphone", None), ("manager", "android", None)]
        await _approves(c, env, st, ok=409)
        assert await _known(env, a) == D(15)
        await _post(c, env, f"/{st}/done", {"device_id": FLOOR}, ok=204)
        await _approves(c, env, st, without_phones=True)
        kept = await _review(c, env, st)
        assert [(p["full_name"], p["kind"]) for p in kept["phones"]] == [("storekeeper", "iphone")]
        said = (await _sql(env, "SELECT details, reason FROM audit_log WHERE tenant_id = :t AND entity_type = 'stocktake' AND action_type = 'approve'",
                           t=env["tenant_id"]))[0]
        assert [p["user_id"] for p in json.loads(said.details)["without_phones"]] == [str(env["users"]["storekeeper"])] and "storekeeper" in said.reason


async def test_a_phone_online_that_counted_nothing_isnt_one_to_wait_for():
    env = await _shop()
    async with _client() as c:
        a = await _add(env, c, "ماوس")
        st = await _begin(c, env)

        async def out() -> list:
            return [(p["full_name"], p["device_id"]) for p in (await _review(c, env, st))["phones"]]
        await _sends(c, env, st, DESK, {a: 10}, who="manager")  # the one he looks from: never his own name
        await _here(c, env, st, FLOOR, who="manager", online=True)
        await _here(c, env, st, STORE, online=True)
        assert await out() == []
        assert len((await c.get(f"{URL}/{st}", headers=env["h"]["manager"])).json()["phones"]) == 3  # the counting page knows them all
        await _here(c, env, st, STORE, online=True, opened=False, waiting=2)
        assert await out() == [("storekeeper", STORE)]  # it holds something
        await _sends(c, env, st, STORE, {a: 2})
        assert await out() == [("storekeeper", STORE)]  # it counted, and may count more
        await _post(c, env, f"/{st}/done", {"device_id": STORE}, "storekeeper", ok=204)
        await _here(c, env, st, FLOOR, who="manager", opened=False)
        assert await out() == [("manager", FLOOR)]  # gone quiet: what it counts since isn't known
        await _here(c, env, st, FLOOR, who="manager", online=True, opened=False)
        await _approves(c, env, st)
        assert (await _review(c, env, st))["phones"] == []
    assert await _known(env, a) == D(12)


async def test_a_phone_that_opens_the_count_after_he_looked_stops_the_approval():
    env = await _shop()
    async with _client() as c:
        a = await _add(env, c, "ماوس")
        st = await _begin(c, env)
        await _sends(c, env, st, DESK, {a: 10}, who="manager")
        version = (await _review(c, env, st))["version"]
        await _here(c, env, st, STORE)
        await _post(c, env, f"/{st}/approve", {"version": version, "device_id": DESK, "without_phones": True}, ok=409)
        await _post(c, env, f"/{st}/done", {"device_id": STORE}, "storekeeper", ok=204)
        await _approves(c, env, st)
    assert await _known(env, a) == D(10)


async def test_done_is_taken_back_by_counting_opening_or_holding_something():
    env = await _shop()
    async with _client() as c:
        a = await _add(env, c, "ماوس")
        st = await _begin(c, env)

        async def out() -> list:
            return [(p["full_name"], p["waiting"]) for p in (await _review(c, env, st))["phones"]]

        async def done():
            await _post(c, env, f"/{st}/done", {"device_id": STORE}, "storekeeper", ok=204)
            assert await out() == []
        await _sends(c, env, st, STORE, {a: 3}, waiting=4)
        assert await out() == [("storekeeper", 4)]
        await done()
        await _here(c, env, st, STORE, opened=False)
        assert await out() == []  # only still there
        await _here(c, env, st, STORE)
        assert await out() == [("storekeeper", 0)]
        await done()
        await _sends(c, env, st, STORE, {a: 1}, op="add")
        assert await out() == [("storekeeper", 0)]
        await done()
        # Someone else signed in on that phone, which still holds seven counts of the storekeeper's.
        await _here(c, env, st, STORE, who="manager", others=[{"user_id": str(env["users"]["storekeeper"]), "waiting": 7}])
        assert await out() == [("storekeeper", 7), ("manager", 0)]


async def test_none_left_waits_for_a_word_on_each_while_a_phone_is_out():
    env = await _shop()
    async with _client() as c:
        a, b, other = await _add(env, c, "ماوس"), await _add(env, c, "كيبورد"), await _add(env, c, "شاشة")
        await _count(env, c, {a: 7, b: 3, other: 5})
        st = await _begin(c, env)
        await _here(c, env, st, STORE)
        await _sends(c, env, st, DESK, {other: 5}, who="manager")
        await _decide(c, env, st, {a: "none", b: "none"})
        seen = await _review(c, env, st)
        assert {_of(seen, p)["ask"] for p in (a, b)} == {"none_left_phones_out"} and seen["totals"]["short"]["products"] == 0
        await _decide(c, env, st, {b: "gone"})
        assert (_of(await _review(c, env, st), b)["status"], _of(await _review(c, env, st), a)["status"]) == ("none_left", "look")
        await _approves(c, env, st, without_phones=True)
        assert (await _known(env, a), await _known(env, b)) == (D(7), D(0))
        # With every phone in, his first word is enough.
        st = await _begin(c, env)
        await _sends(c, env, st, DESK, {other: 5}, who="manager")
        await _decide(c, env, st, {a: "none"})
        await _approves(c, env, st)
    assert await _known(env, a) == D(0)


async def test_what_comes_after_the_approval_is_named_and_told():
    env = await _shop()
    async with _client() as c:
        a, b = await _add(env, c, "ماوس"), await _add(env, c, "كيبورد")
        await _count(env, c, {a: 15, b: 7})
        st = await _begin(c, env)
        await _sends(c, env, st, STORE, {a: 2}, waiting=2)
        await _sends(c, env, st, DESK, {a: 8}, who="manager")
        await _approves(c, env, st, without_phones=True)
        late = await _sends(c, env, st, STORE, {a: 7, b: 7}, ago=5)
        assert late["late"] and len(late["saved"]) == 2
        await _sends(c, env, st, STORE, {b: 1}, op="add", ago=4)
        r = await _review(c, env, st)
        me = str(env["users"]["storekeeper"])
        assert r["late"] == 2 and {x["name"]: (x["approved"] and D(x["approved"]), D(x["counted"]), D(x["by_person"][me])) for x in r["late_lines"]} == {
            "ماوس": (D(10), D(15), D(5)), "كيبورد": (None, D(8), D(8))}
        bell = (await c.get("/notifications", headers=env["h"]["manager"])).json()["items"]
        told = [n for n in bell if n["type"] == "stocktake_late"]
        assert len(told) == 1 and "ماوس" in told[0]["body"] and told[0]["link"] == f"{URL}/{st}"
        assert not [n for n in (await c.get("/notifications", headers=env["h"]["storekeeper"])).json()["items"] if n["type"] == "stocktake_late"]
        page = await _printed(c, env, st)
        assert "وصل بعد الاعتماد" in page and "من غير اللي على أجهزة" in page and "قبل ما السيستم" not in page
    assert (await _known(env, a), await _known(env, b)) == (D(10), D(7))


async def test_a_count_from_before_a_recount_is_kept_and_its_phone_is_told_it_doesnt_count():
    env = await _shop()
    async with _client() as c:
        a = await _add(env, c, "ماوس")
        st = await _begin(c, env)
        await _sends(c, env, st, DESK, {a: 1}, who="manager")
        await _post(c, env, f"/{st}/recount/{a}")
        said = await _sends(c, env, st, STORE, {a: 9})
        assert not said["saved"] and "من الأول" in said["refused"][0]["reason"]
        assert await _sees(c, env, st, STORE, a) == (D(0), D(0))
        assert (await _sql(env, "SELECT count(*) FROM stocktake_entries WHERE tenant_id = :t", t=env["tenant_id"]))[0][0] == 2
        await _sends(c, env, st, STORE, {a: 9}, round=1)
        assert await _sees(c, env, st, STORE, a) == (D(9), D(0))


async def test_the_old_way_to_approve_still_works_when_nobody_else_counts():
    env = await _shop()
    async with _client() as c:
        a = await _add(env, c, "ماوس")
        st = await _begin(c, env)
        await _sends(c, env, st, DESK, {a: 4}, who="manager")
        await _post(c, env, f"/{st}/done", ok=204)
        await _post(c, env, f"/{st}/done", {"device_id": DESK}, ok=204)
        await _approve(c, env, st)
    assert await _known(env, a) == D(4)


async def test_one_opened_before_phones_were_known_never_says_everyone_finished():
    """Mona counted offline on a page from before the deploy: nothing in the database knows of her."""
    env = await _shop()
    async with _client() as c:
        a, b = await _add(env, c, "ماوس"), await _add(env, c, "كيبورد")
        await _count(env, c, {a: 15, b: 7})
        # As the code before this wrote it: it doesn't name the new column, during the deploy too.
        st = str((await _sql(env, "INSERT INTO stocktakes (tenant_id, number, warehouse_id, scope, started_by, started_at) "
                                  "VALUES (:t, 1, :w, 'all', :u, now() - interval '3 hours') RETURNING id",
                             t=env["tenant_id"], w=env["a"], u=env["users"]["manager"]))[0][0])
        await _sends(c, env, st, DESK, {a: 10}, who="manager")
        await _decide(c, env, st, {b: "none"})
        seen = await _review(c, env, st)
        assert (seen["phones_known"], seen["phones"], _of(seen, b)["ask"]) == (False, [], "none_left_phones_out")
        await _approves(c, env, st, ok=409)
        await _approves(c, env, st, without_phones=True)
        assert await _known(env, b) == D(7)
        late = await _sends(c, env, st, None, {a: 5}, elsewhere=None)
        kept = await _review(c, env, st)
        assert late["late"] and kept["late_lines"][0]["name"] == "ماوس" and kept["phones_known"] is False
        said = (await _sql(env, "SELECT details FROM audit_log WHERE tenant_id = :t AND entity_type = 'stocktake' AND action_type = 'approve'",
                           t=env["tenant_id"]))[0]
        assert json.loads(said.details)["phones_known"] is False
        assert "قبل ما السيستم يعرف الأجهزة" in await _printed(c, env, st)
        # One started now knows its phones.
        assert (await _review(c, env, await _begin(c, env)))["phones_known"] is True
