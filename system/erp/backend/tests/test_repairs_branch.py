"""The branch a repair ticket's device is in, through the API and against the database: the branch that takes it in, the
one it is sent to, the list by branch, and what tickets from before get."""
import json
import uuid

from app.db.base import engine
from app.db.migrate import _execute_script
from app.db.migrations import MIGRATIONS
from tests.test_money_flows_sales import cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_record_sale import _another_user, _sql
from tests.test_repairs_bill import DESK, Desk, _shop
from tests.test_reporting import _auth, _client

THERE = "فرع المعادي"


async def _two() -> dict:
    """The parts' shop with a second branch, where `there` works."""
    env = await _shop()
    env["other_id"] = await _branch(env, THERE)
    env["there"] = await _another_user(env, *DESK)
    await _works_in(env, "there", env["other_id"])
    return env


async def _branch(env, name, active=True) -> uuid.UUID:
    i = uuid.uuid4()
    await _sql(env, "INSERT INTO warehouses (id, tenant_id, code, name, is_active) VALUES (:i, :t, :c, :n, :a)",
               i=i, t=env["tenant_id"], c=f"W-{i.hex[:6]}", n=name, a=active)
    return i


async def _works_in(env, who, branch) -> None:
    await _sql(env, "INSERT INTO user_warehouses (user_id, warehouse_id) VALUES (:u, :w)", u=env[who], w=branch)


def _device(**over) -> dict:
    return {"customer_name": "منى", "customer_phone": "01012345678", "device_label": "لابتوب", "fault": "الشاشة", **over}


async def _book(desk: Desk, **over) -> dict:
    item = (await desk.ok("POST", "", **_device(**over)))["item"]
    desk.ticket = f"/{item['id']}"
    return item


async def test_a_ticket_has_the_branch_that_took_the_device_in():
    env = await _two()
    here, there = str(env["warehouse_id"]), str(env["other_id"])
    desk = Desk(env)
    assert (await _book(desk, warehouse_id=here))["branch"]["id"] == here
    assert (await _book(desk))["branch"]["id"] == here, "an app from before this: the only branch its person works in"
    await desk.no(403, "", "POST", "", **_device(warehouse_id=there))
    await desk.no(422, "الفرع ده مش موجود", "POST", "", **_device(warehouse_id=str(uuid.uuid4())))
    closed = await _branch(env, "فرع مقفول", active=False)
    await desk.no(422, "الفرع ده مش موجود", "POST", "", **_device(warehouse_id=str(closed)))
    await _works_in(env, "desk", env["other_id"])
    assert (await _book(desk))["branch"] is None, "works in two, and didn't say which: nobody guesses"
    assert (await _book(desk, warehouse_id=there))["branch"] == {"id": there, "name": THERE}


async def test_every_branch_sees_every_ticket_and_the_list_can_show_one():
    env = await _two()
    here, there = str(env["warehouse_id"]), str(env["other_id"])
    mine, theirs = await _book(Desk(env)), await _book(Desk(env, "there"))
    for who in ("desk", "there"):
        out = await Desk(env, who).ok("GET", "")
        assert {i["id"]: i["branch"]["id"] for i in out["items"]} == {mine["id"]: here, theirs["id"]: there}
        assert {b["id"] for b in out["branches"]} == {here, there}
    assert [i["id"] for i in (await Desk(env).ok("GET", f"?branch={there}"))["items"]] == [theirs["id"]]
    assert (await Desk(env).ok("GET", f"?branch={there}&search={mine['tracking_code']}"))["items"] == []


async def test_a_shop_of_one_branch_is_shown_nothing_but_its_tickets_keep_it():
    env = await _shop()
    booked = await _book(Desk(env))
    page = await Desk(env).ok("GET", "")
    assert (booked["branch"], page["branches"], page["items"][0]["branch"]) == (None, [], None)
    await _branch(env, THERE)
    assert (await Desk(env).ok("GET", ""))["items"][0]["branch"]["id"] == str(env["warehouse_id"]), "there since the day it opened another"


async def test_a_device_is_sent_to_another_branch_and_the_log_says_so():
    env = await _two()
    there = str(env["other_id"])
    desk = Desk(env)
    await _book(desk)
    moved = (await desk.ok("POST", f"{desk.ticket}/branch", warehouse_id=there))["item"]
    assert moved["branch"] == {"id": there, "name": THERE}
    await desk.ok("POST", f"{desk.ticket}/branch", warehouse_id=there)
    said = [json.loads(d) for [d] in await _sql(env, "SELECT details FROM audit_log WHERE entity_id = :i", i=uuid.UUID(desk.ticket[1:])) if d]
    assert [d["branch"]["to"] for d in said if "branch" in d] == [THERE], "once: the second changed nothing"
    history = (await desk.ok("GET", f"{desk.ticket}/history"))["branches"]
    assert [(m["was"], m["now"], m["user_name"]) for m in history] == [("فرع وسط البلد", THERE, "زميل")] and history[0]["at"]
    await desk.no(422, "الفرع ده مش موجود", "POST", f"{desk.ticket}/branch", warehouse_id=str(uuid.uuid4()))
    await Desk(env, "there", desk.ticket).ok("POST", f"{desk.ticket}/stage", stage="diagnosis")
    await desk.ok("POST", f"{desk.ticket}/cancel", internal_note="العميل غيّر رأيه")
    await desk.no(409, "التذكرة خلصت", "POST", f"{desk.ticket}/branch", warehouse_id=str(env["warehouse_id"]))


async def test_a_missing_branch_that_is_set_is_in_the_tickets_history():
    env = await _two()
    desk, other = Desk(env), Desk(env)
    await _book(desk)
    await _book(other)
    await _sql(env, "UPDATE repair_tickets SET warehouse_id = NULL WHERE id = :i", i=uuid.UUID(desk.ticket[1:]))
    await desk.ok("POST", f"{desk.ticket}/customer", customer_name="منى سالم", customer_phone="01012345678")  # in the log too, and no move
    for branch in ("warehouse_id", "other_id"):
        await desk.ok("POST", f"{desk.ticket}/branch", warehouse_id=str(env[branch]))
    history = (await desk.ok("GET", f"{desk.ticket}/history"))["branches"]
    assert [(m["was"], m["now"]) for m in history] == [("فرع وسط البلد", THERE), (None, "فرع وسط البلد")]
    assert (await other.ok("GET", f"{other.ticket}/history"))["branches"] == []


async def test_its_parts_and_invoice_stay_with_the_branch_they_left():
    env = await _two()
    desk = await Desk(env).book(price="500")
    await desk.add()
    await desk.ok("POST", f"{desk.ticket}/branch", warehouse_id=str(env["other_id"]))
    assert (await desk.ok("GET", f"{desk.ticket}/bill"))["branch_id"] == str(env["warehouse_id"])
    assert (await desk.call("POST", f"{desk.ticket}/invoice", **desk.bill())).status_code == 200
    assert (await desk.ok("GET", desk.ticket))["item"]["branch"]["name"] == THERE


async def _migrate_again() -> None:
    async with engine.begin() as conn:
        await _execute_script(conn, dict(MIGRATIONS)["repairs/20261230_01_ticket_branch.sql"], lambda _line: None)


async def test_tickets_from_before_take_the_branch_only_when_it_is_sure():
    env, single = await _two(), await _shop()
    here, there = env["warehouse_id"], env["other_id"]
    nobody, parted, billed, both, alone = Desk(env), Desk(env), Desk(env), Desk(env), Desk(single)
    for desk in (nobody, parted, billed, both, alone):
        await desk.book(price="500")
    for desk in (parted, billed, both):
        await desk.add()
    await billed.ok("POST", f"{billed.ticket}/invoice", **billed.bill())
    taken = await both.add()
    await _sql(env, "UPDATE repair_parts SET warehouse_id = :w WHERE id = :i", w=there, i=uuid.UUID(taken["parts"][-1]["id"]))
    for shop in (env, single):
        await _sql(shop, "UPDATE repair_tickets SET warehouse_id = NULL WHERE tenant_id = :t", t=shop["tenant_id"])
    await _migrate_again()

    async def of(desk):
        return (await _sql(desk.env, "SELECT warehouse_id FROM repair_tickets WHERE id = :i", i=uuid.UUID(desk.ticket[1:])))[0][0]
    assert [await of(d) for d in (nobody, parted, billed, both, alone)] == [None, here, here, None, single["warehouse_id"]]
    # Sent since: a second run leaves it where it is.
    await parted.ok("POST", f"{parted.ticket}/branch", warehouse_id=str(there))
    await _migrate_again()
    assert await of(parted) == there


async def test_what_is_done_to_a_ticket_is_read_by_the_manager_of_the_branch_its_device_is_in():
    env = await _two()
    for who, branch in (("manager_here", env["warehouse_id"]), ("manager_there", env["other_id"])):
        env[who] = await _another_user(env, "audit")
        await _works_in(env, who, branch)

    async def reads(who) -> list[tuple]:
        async with _client() as c:
            r = await c.get("/audit/activity", params={"page_size": 100}, headers=_auth(env[who], env["tenant_id"]))
        assert r.status_code == 200, r.text
        return [(i["what"].split(" MNT")[0].split("\u2068")[0].strip(), i["branch"]) for i in r.json()["items"] if "صيانة" in i["what"]]
    desk = await Desk(env).book("650")
    await desk.ok("POST", f"{desk.ticket}/customer", customer_name="منى سالم", customer_phone="01012345678")
    await desk.ok("POST", f"{desk.ticket}/branch", warehouse_id=str(env["other_id"]))
    # Handed over by someone of the first branch: it is still the second one's manager who has to know.
    await desk.ok("POST", f"{desk.ticket}/stage", stage="delivered", unbilled_reason="دفع لصاحب المحل")
    assert [what for what, _ in await reads("manager_here")] == ["تصحيح اسم أو رقم العميل في الصيانة"]
    assert await reads("manager_there") == [("تسليم جهاز صيانة من غير فاتورة", THERE), ("تغيير فرع جهاز صيانة", THERE)]
