"""A repaired device that comes back: its new ticket names the one before it and keeps whether that one's warranty covered it that day,
and the desk finds what was repaired before by the customer's phone or the device's serial."""
import uuid
from datetime import datetime, timedelta

from app.platform.tenancy import clock
from tests.test_money_flows_sales import cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_record_sale import _another_user, _sql
from tests.test_repairs_bill import DESK, Desk, _shop
from tests.test_repairs_branch import _two
from tests.test_repairs_inspection import UNREPAIRED, _electronics
from tests.test_repairs_own_branch import _own
from tests.test_reporting import _auth, _client

DEVICE = {"device_type": "laptop", "brand": "Lenovo", "model": "L14", "serial": "PF2X9K1", "device_condition": "خدش", "device_password": "1234"}


async def _handed_over(env, days=30, who="desk", **over) -> Desk:
    desk = Desk(env, who)
    item = (await desk.ok("POST", "", **{"customer_name": "منى", "customer_phone": "01012345678", "device_label": "لابتوب", **over}))["item"]
    desk.ticket, desk.code = f"/{item['id']}", item["tracking_code"]
    await desk.ready()
    await desk.ok("POST", f"{desk.ticket}/stage", stage="delivered", warranty_days=days, unbilled_reason="مجاملة")
    return desk


async def _again(desk, **over) -> dict:
    return (await desk.ok("POST", "", customer_name="منى", customer_phone="01012345678", device_label="لابتوب", returned_from=desk.ticket[1:], **over))["item"]


async def test_the_new_ticket_names_the_first_and_keeps_what_was_covered_that_day(monkeypatch):
    env = await _shop()
    first = await _handed_over(env)
    second = await _again(first)
    assert second["returned"] == {"id": first.ticket[1:], "tracking_code": first.code, "covered": True}
    # Taking the warranty away later doesn't rewrite what it was when the device came back.
    await first.ok("POST", f"{first.ticket}/warranty", days=None)
    assert (await first.ok("GET", f"/{second['id']}"))["item"]["returned"]["covered"] is True
    seen = await first.ok("GET", first.ticket)
    assert seen["came_back"] == [{"id": second["id"], "tracking_code": second["tracking_code"], "covered": True, "on": clock.today().isoformat()}]
    # The last day is covered, and the day after isn't.
    for later, covered in ((30, True), (31, False)):
        other = await _handed_over(env)
        day = clock.today() + timedelta(days=later)
        with monkeypatch.context() as m:
            m.setattr(clock, "now", lambda day=day: datetime.combine(day, datetime.min.time(), tzinfo=clock.TZ))
            assert (await _again(other))["returned"]["covered"] is covered, later
    listed = (await first.ok("GET", "?returned=true"))["items"]
    assert len(listed) == 2 and all(i["returned"]["covered"] for i in listed)


async def test_a_return_of_a_return_names_the_one_before_it():
    env = await _shop()
    first = await _handed_over(env)
    second = Desk(env, ticket=f"/{(await _again(first))['id']}")
    await second.ready()
    await second.ok("POST", f"{second.ticket}/stage", stage="delivered", warranty_days=7, unbilled_reason="مجاملة")
    third = await _again(second)
    assert third["returned"]["id"] == second.ticket[1:]
    assert [r["id"] for r in (await first.ok("GET", first.ticket))["came_back"]] == [second.ticket[1:]]


async def test_only_a_device_that_was_handed_over_in_this_shop_comes_back():
    env, other = await _shop(), await _shop()
    waiting, cancelled, theirs = await Desk(env).book(), await Desk(env).book(), await _handed_over(other)
    await cancelled.ok("POST", f"{cancelled.ticket}/cancel")
    body = {"customer_name": "منى", "customer_phone": "01012345678", "device_label": "لابتوب"}
    for desk in (waiting, cancelled):
        await Desk(env).no(409, "لسه ماتسلّمش", "POST", "", **body, returned_from=desk.ticket[1:])
    for missing in (theirs.ticket[1:], str(uuid.uuid4())):
        await Desk(env).no(404, "التذكرة غير موجودة", "POST", "", **body, returned_from=missing)
    assert (await Desk(env).ok("GET", ""))["any_returned"] is False


async def test_covered_does_not_mean_free():
    env = await _shop()
    second = Desk(env, ticket=f"/{(await _again(await _handed_over(env)))['id']}")
    await second.ready()
    free = {"price_id": None, "payments": [], "free_reason": "ضمان MNT-1"}
    assert (await second.call("POST", f"{second.ticket}/invoice", **second.bill(**free))).status_code == 403
    assert (await second.by("boss").ok("POST", f"{second.ticket}/invoice", **second.bill(**free)))["bill"]["invoice"]["total"] == "0.00"


async def test_the_desk_finds_earlier_repairs_by_phone_or_serial():
    env = await _electronics()
    given = await _handed_over(env, extra=DEVICE)
    none = await _handed_over(env, days=None, customer_phone="01112345678", extra={**DEVICE, "serial": "XX-1"})
    back = await Desk(env).book()
    await back.ready()
    await back.ok("POST", f"{back.ticket}/stage", stage=UNREPAIRED)
    await Desk(env).book()  # one still in the shop isn't an earlier repair

    async def found(**of) -> list[dict]:
        async with _client() as c:
            r = await c.get("/repairs/tickets/earlier", params=of, headers=_auth(env["desk"], env["tenant_id"]))
        assert r.status_code == 200, r.text
        return r.json()
    rows = await found(phone="+20 101 234 5678")
    assert [f"/{r['id']}" for r in rows] == [back.ticket, given.ticket]
    assert rows[0]["warranty"] is None and rows[1]["warranty"]["days"] == 30 and rows[1]["handed_over_on"] == clock.today().isoformat()
    assert [f"/{r['id']}" for r in await found(serial=" pf2x9k1 ")] == [given.ticket]
    assert [r["warranty"]["until"] for r in await found(phone="01112345678")] == [None] and none.ticket
    for nothing in ({}, {"phone": "0101"}, {"phone": "01012345679"}, {"serial": "PF2X"}, {"serial": "1234"}, {"serial": "%"}):
        assert await found(**nothing) == [], nothing
    page = await given.ok("GET", given.ticket)
    assert page["device_fields"] == ["device_type", "brand", "model", "serial"], "not its password, nor what came with it that day"


async def test_a_branch_kept_to_its_own_finds_only_its_own():
    env = await _own(await _two())
    here = await _handed_over(env)
    there = await _handed_over(env, who="there")
    for who, own, others in (("desk", here, there), ("there", there, here)):
        async with _client() as c:
            rows = (await c.get("/repairs/tickets/earlier", params={"phone": "01012345678"}, headers=_auth(env[who], env["tenant_id"]))).json()
        assert [f"/{r['id']}" for r in rows] == [own.ticket]
        await Desk(env, who).no(404, "التذكرة غير موجودة", "POST", "", customer_name="منى", customer_phone="01012345678", device_label="لابتوب",
                                returned_from=others.ticket[1:])


async def test_a_shop_with_repairs_only_takes_it_back_too():
    env = await _shop()
    await _sql(env, "UPDATE tenants SET active_modules = '[\"repairs\"]'::jsonb WHERE id = :t", t=env["tenant_id"])
    env["alone"] = await _another_user(env, *DESK[:2])
    assert (await _again(await _handed_over(env, who="alone")))["returned"]["covered"] is True
