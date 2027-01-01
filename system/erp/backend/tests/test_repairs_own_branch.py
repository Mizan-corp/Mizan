"""«كل فرع يشوف تذاكره بس»: a shop of several branches that keeps each to its own repair tickets. Everywhere a ticket is read or
changed, not only on the list; and what is left for a customer who comes to the wrong branch."""
import uuid

import pytest

from app.activities.general.modules.repairs import router as repairs
from tests.test_money_flows_sales import cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_record_sale import _another_user, _sql
from tests.test_repairs_bill import DESK, Desk, _shop
from tests.test_repairs_branch import THERE, _book, _branch, _two, _works_in
from tests.test_reporting import _auth, _client

ONE = "/repairs/tickets/{ticket_id}"
SETTING = "repairs.own_branch_only"


async def _values(env, who, **values) -> tuple[int, dict]:
    async with _client() as c:
        r = await c.put("/settings/values", json={"values": values}, headers=_auth(env[who], env["tenant_id"]))
    return r.status_code, r.json()


async def _asked(env) -> bool:
    """Whether the settings pages have the setting."""
    async with _client() as c:
        r = await c.get("/settings/pages", headers=_auth(env["settings"], env["tenant_id"]))
    return SETTING in r.json()["values"]


async def _own(env) -> dict:
    """The setting turned on from its page, by one who has «كل الفروع» as the manager here has."""
    env["settings"] = await _another_user(env, "settings")
    env["manager"] = await _another_user(env, *DESK, "supervise")
    status, out = await _values(env, "settings", **{SETTING: True})
    assert (status, out["values"][SETTING]) == (200, True), out
    return env


async def _nobodys(env, desk) -> None:
    await _sql(env, "UPDATE repair_tickets SET warehouse_id = NULL WHERE id = :i", i=uuid.UUID(desk.ticket[1:]))


def _bodies(env, desk) -> dict[tuple[str, str], dict | None]:
    """Each address of one ticket, with something it would take."""
    here, some = str(env["other_id"]), str(uuid.uuid4())
    money = {"request_id": some, "amount": "10", "method": "cash"}
    return {
        ("GET", ""): None, ("GET", "/history"): None, ("GET", "/messages"): None, ("GET", "/bill"): None, ("GET", "/receipt"): None,
        ("GET", "/invoice/print"): None, ("GET", "/parts/search"): None,
        ("POST", "/stage"): {"stage": "diagnosis"}, ("POST", "/cancel"): {}, ("POST", "/branch"): {"warehouse_id": here},
        ("POST", "/customer"): {"customer_name": "x", "customer_phone": "01012345678"}, ("POST", "/price"): {"amount": "650"},
        ("POST", "/price-answer"): {"price_id": some, "answer": "approved", "via": "counter"}, ("PUT", "/consent"): {"agreed": True},
        ("POST", "/warranty"): {"days": 30}, ("POST", "/private/{key}"): {}, ("PUT", "/private/{key}"): {"value": "x"},
        ("POST", "/parts"): desk.part(warehouse_id=here), ("POST", "/parts/{part_id}/price"): {"price": "5"},
        ("POST", "/parts/{part_id}/remove"): {}, ("POST", "/invoice"): desk.bill(warehouse_id=here, price_id=some),
        ("POST", "/deposits"): {**money, "warehouse_id": here}, ("POST", "/deposits/{payment_id}/correct"): {**money, "reason": "غلط"},
        ("POST", "/deposits/before"): {"request_id": some, "amount": "10", "paid_on": "2026-01-05", "warehouse_id": here},
        ("POST", "/deposits/before/{payment_id}/correct"): {"request_id": some, "reason": "غلط"},
        ("POST", "/deposits/give-back"): {"request_id": some, "warehouse_id": here, "reason": "طلبها"},
    }


async def test_a_shop_starts_with_every_branch_seeing_every_ticket_and_one_branch_is_never_asked():
    env = await _two()
    env["settings"] = await _another_user(env, "settings")
    mine = await _book(Desk(env))
    out = await Desk(env, "there").ok("GET", "")
    assert [i["id"] for i in out["items"]] == [mine["id"]] and out["elsewhere"] is None
    assert (await Desk(env, "there").ok("GET", f"/{mine['id']}"))["sees"] is None
    assert await _asked(env)
    alone = await _shop()
    alone["settings"] = await _another_user(alone, "settings")
    assert not await _asked(alone)
    assert (await _values(alone, "settings", **{SETTING: True}))[0] == 403, "not on its page, so not taken either"


async def test_each_branch_sees_its_own_and_those_no_branch_is_known_for():
    env = await _own(await _two())
    mine, theirs, old = Desk(env), Desk(env, "there"), Desk(env)
    for desk in (mine, theirs, old):
        await _book(desk)
    await _nobodys(env, old)
    for who, seen in (("desk", {mine.ticket, old.ticket}), ("there", {theirs.ticket, old.ticket}), ("manager", {mine.ticket, theirs.ticket, old.ticket})):
        out = await Desk(env, who).ok("GET", "")
        assert {f"/{i['id']}" for i in out["items"]} == seen, who
        assert sum((await Desk(env, who).ok("GET", "/open")).values()) == len(seen), "the home counts the same"
        # The branch is only worth saying, and choosing, to one who sees several.
        assert len(out["branches"]) == (2 if who == "manager" else 0)
        assert any(i["branch"] for i in out["items"]) == (who == "manager")
        assert (await Desk(env, who, old.ticket).ok("GET", old.ticket))["item"]
    assert (await mine.ok("GET", f"?branch={env['other_id']}"))["items"] == []


async def test_a_manager_of_two_branches_out_of_three_sees_both_and_not_the_third():
    env = await _own(await _two())
    third = await _branch(env, "فرع حلوان")
    env["far"], env["two"] = await _another_user(env, *DESK), await _another_user(env, *DESK, "supervise")
    await _sql(env, "UPDATE users SET all_branches = false WHERE id = :u", u=env["two"])
    for who, branch in (("far", third), ("two", env["warehouse_id"]), ("two", env["other_id"])):
        await _works_in(env, who, branch)
    mine, theirs, far = Desk(env), Desk(env, "there"), Desk(env, "far")
    for desk in (mine, theirs, far):
        await _book(desk)
    out = await Desk(env, "two").ok("GET", "")
    assert {f"/{i['id']}" for i in out["items"]} == {mine.ticket, theirs.ticket}
    assert {b["id"] for b in out["branches"]} == {str(env["warehouse_id"]), str(env["other_id"])} == {i["branch"]["id"] for i in out["items"]}
    await Desk(env, "two").no(404, "التذكرة غير موجودة", "GET", far.ticket)
    assert len((await Desk(env, "manager").ok("GET", ""))["items"]) == 3


async def test_no_address_of_a_ticket_answers_another_branch():
    env = await _own(await _two())
    desk = await Desk(env).book("650")
    there = await _another_user(env, *DESK, "repairs:price", "sales:return")
    await _sql(env, "INSERT INTO user_warehouses (user_id, warehouse_id) VALUES (:u, :w)", u=there, w=env["other_id"])
    asks = _bodies(env, desk)
    has = {(method, r.path.removeprefix(ONE)) for r in repairs.router.routes if r.path.startswith(ONE) for method in r.methods}
    assert has == set(asks), "a new address of a ticket: say here what it takes"
    async with _client() as c:
        # A paper opens in a tab of its own, with a print token.
        paper = {"token": (await c.post("/auth/print-token", json={}, headers=_auth(there, env["tenant_id"]))).json()["token"]}
        params = {"/parts/search": {"search": "شاشة", "warehouse_id": str(env["other_id"])}, "/receipt": paper, "/invoice/print": paper}
        for (method, path), body in asks.items():
            at = f"/repairs/tickets{desk.ticket}{path}".replace("{part_id}", str(uuid.uuid4())).replace("{payment_id}", str(uuid.uuid4()))
            r = await c.request(method, at, headers=_auth(there, env["tenant_id"]), json=body, params=params.get(path))
            assert (r.status_code, "التذكرة غير موجودة" in r.text) == (404, True), f"{method} {path}: {r.status_code} {r.text[:200]}"
    assert (await desk.ok("GET", desk.ticket))["item"]["stage"] == "received", "nothing of it was done"


async def test_the_whole_number_says_which_branch_has_the_device_and_nothing_less_does():
    env = await _own(await _two())
    theirs = await Desk(env, "there").book()
    item = (await theirs.ok("GET", theirs.ticket))["item"]
    code, desk = item["tracking_code"], Desk(env)
    for typed in (code, f" {code.lower()} "):
        out = await desk.ok("GET", f"?search={typed.replace(' ', '%20')}")
        assert out["items"] == [] and out["elsewhere"] == {
            "tracking_code": code, "device_label": "لابتوب", "stage": "received", "branch": THERE}, "neither whose it is nor its price"
    for typed in (code[:-1], code[4:], "01012345678", "لابتوب", "منى"):
        out = await desk.ok("GET", f"?search={typed}")
        assert (out["items"], out["elsewhere"]) == ([], None), typed
    assert (await theirs.ok("GET", f"?search={code}"))["elsewhere"] is None, "it is on their list"


async def test_a_device_sent_away_closes_to_who_sent_it():
    env = await _own(await _two())
    desk = Desk(env)
    await _book(desk)
    before = await desk.ok("GET", desk.ticket)
    assert before["sees"] == [str(env["warehouse_id"])] and len(before["branches"]) == 2, "any branch may be sent it"
    assert (await desk.ok("POST", f"{desk.ticket}/branch", warehouse_id=str(env["other_id"])))["item"]["branch"]["name"] == THERE
    await desk.no(404, "التذكرة غير موجودة", "GET", desk.ticket)
    assert (await desk.by("there").ok("GET", desk.ticket))["item"]["branch"]["name"] == THERE


async def test_a_shop_that_closes_its_second_branch_sees_every_ticket_again():
    env = await _own(await _two())
    theirs = Desk(env, "there")
    await _book(theirs)
    await Desk(env).no(404, "", "GET", theirs.ticket)
    await _sql(env, "UPDATE warehouses SET is_active = false WHERE id = :i", i=env["other_id"])
    assert not await _asked(env), "no switch is left to turn it off by"
    assert [f"/{i['id']}" for i in (await Desk(env).ok("GET", ""))["items"]] == [theirs.ticket]
    assert (await Desk(env).ok("GET", theirs.ticket))["sees"] is None


async def test_its_messages_wait_for_its_own_branch():
    env = await _own(await _two())
    desk = Desk(env)
    await _book(desk)
    await desk.ready()

    async def call(who, method, path, **body):
        async with _client() as c:
            return await c.request(method, f"/customer-messages{path}", headers=_auth(env[who], env["tenant_id"]), json=body or None)
    waits = (await call("desk", "GET", "/waiting")).json()["items"]
    assert [m["message"] for m in waits] == ["repair.ready"]
    assert (await call("manager", "GET", "/waiting/count")).json() == {"n": 1}
    assert (await call("there", "GET", "/waiting")).json()["items"] == [] and (await call("there", "GET", "/waiting/count")).json() == {"n": 0}
    assert (await call("there", "POST", f"/waiting/{waits[0]['id']}/drop")).status_code == 404
    sent = {"record": "repair_ticket", "record_id": desk.ticket[1:], "message": "repair.ready", "lang": "ar"}
    assert (await call("there", "POST", "/opened", **sent)).status_code == 404
    assert (await call("desk", "POST", "/opened", **sent)).status_code == 200


@pytest.mark.parametrize("own", [False, True])
async def test_who_is_told_that_a_customer_answered_on_the_site(own):
    from app.activities.general.modules.repairs.service import answer_from_site
    from tests.test_record_sale import _in_shop

    env = await _two()
    if own:
        await _own(env)
    desk = await Desk(env).book("650", approved=False)
    await _in_shop(env, lambda db: answer_from_site(db, uuid.UUID(desk.price_id), "approved"))
    told = {u for [u] in await _sql(env, "SELECT user_id FROM notifications WHERE tenant_id = :t AND type = 'repair_price'", t=env["tenant_id"])}
    assert env["desk"] in told and (env["there"] in told) is not own
    assert not own or env["manager"] in told
