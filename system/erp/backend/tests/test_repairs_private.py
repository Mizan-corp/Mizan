"""A repair ticket's private values: the device's password from the first ticket on, and a «سرّية» field the shop added itself.
They leave the ticket one way only, to who may, with a line in «مين عمل إيه» that never has what was in them."""
import json
import uuid

import pytest

from app.activities.general.modules.repairs import receipt, tracking
from app.activities.general.modules.repairs.service import own_ticket
from app.framework import fields as F
from tests.test_excel_downloads import _sheet
from tests.test_money_flows_sales import cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_record_sale import _another_user, _in_shop, _sql
from tests.test_repairs_bill import Desk, _shop
from tests.test_repairs_inspection import _electronics
from tests.test_reporting import _auth, _client

SECRET = "Qana-9182"
OPEN = "/private/device_password"


async def _booked(env, who="desk", **extra) -> Desk:
    desk = Desk(env, who)
    item = (await desk.ok("POST", "", customer_name="منى", customer_phone="01012345678", device_label="لابتوب", fault="الشاشة",
                          extra={"accessories": "شاحن وفلاشة", "device_password": SECRET, **extra}))["item"]
    desk.ticket, desk.code = f"/{item['id']}", item["tracking_code"]
    assert item["extra"] == {"accessories": "شاحن وفلاشة", "device_password": F.MASK, **dict.fromkeys(extra, F.MASK)}
    return desk


async def _stored(env, desk) -> dict:
    return (await _sql(env, "SELECT extra FROM repair_tickets WHERE id = :i", i=uuid.UUID(desk.ticket[1:])))[0][0]


async def _opened(env) -> list:
    return [(who, json.loads(kept)) for who, kept in await _sql(env, "SELECT user_id, details FROM audit_log WHERE tenant_id = :t AND action_type = 'open_private' "
                                              "ORDER BY created_at", t=env["tenant_id"])]


async def test_a_new_shops_form_asks_what_came_with_it_and_its_password():
    env = await _shop()
    fields = {f["key"]: f for f in (await Desk(env).ok("GET", ""))["fields"]}
    assert list(fields) == ["accessories", "device_password"]
    password = fields["device_password"]
    assert (password["sensitive"], password["public"], password["required"], password["kept_until"]) == (True, False, False, "closed")


async def test_who_works_on_the_ticket_opens_it_and_each_opening_is_a_line_without_it():
    env = await _shop()
    env["technician"], env["looks"] = await _another_user(env, "repairs:view", "repairs:manage"), await _another_user(env, "repairs:view")
    env["owner"] = await _another_user(env, "audit", "privacy", "repairs:view")
    await _sql(env, "INSERT INTO user_warehouses (user_id, warehouse_id) VALUES (:u, :w)", u=env["owner"], w=env["warehouse_id"])
    desk = await _booked(env)
    for who in ("desk", "technician", "looks", "owner"):  # privacy or not, it is never in the ticket itself
        for path in ("", desk.ticket):
            assert SECRET not in json.dumps(await Desk(env, who).ok("GET", path)), (who, path)
    assert await _opened(env) == []
    for who in ("technician", "technician", "owner"):
        assert await Desk(env, who).ok("POST", desk.ticket + OPEN) == {"value": SECRET}
    await Desk(env, "looks").no(403, "مالكش صلاحية", "POST", desk.ticket + OPEN)
    assert await _opened(env) == [(env[w], {"field": "باسورد الجهاز"}) for w in ("technician", "technician", "owner")]
    async with _client() as c:
        for lang, says, field in (("ar", "فتح خانة سرّية", "باسورد الجهاز"), ("en", "Opened a private field", "Device password")):
            page = (await c.get("/audit/activity", params={"lang": lang}, headers=_auth(env["owner"], env["tenant_id"]))).text
            assert says in page and field in page and desk.code in page and SECRET not in page
    everything = await _sql(env, "SELECT count(*) FROM audit_log WHERE tenant_id = :t AND audit_log::text LIKE :s", t=env["tenant_id"], s=f"%{SECRET}%")
    assert everything[0][0] == 0


async def test_it_is_typed_or_changed_while_the_ticket_is_open():
    env = await _shop()
    env["looks"], env["owner"] = await _another_user(env, "repairs:view"), await _another_user(env, "privacy", "repairs:view")
    desk, new = await _booked(env), "Qana-7731"
    for value in (new, SECRET):
        out = await desk.ok("PUT", desk.ticket + OPEN, value=f" {value} ")
        assert out["item"]["extra"] == {"accessories": "شاحن وفلاشة", "device_password": F.MASK} and value not in json.dumps(out)
        assert await desk.ok("POST", desk.ticket + OPEN) == {"value": value}
    for nothing in ("", "  ", F.MASK):
        await desk.no(422, "اكتبها الأول", "PUT", desk.ticket + OPEN, value=nothing)
    for who in ("looks", "owner"):  # they don't work on it
        assert (await Desk(env, who).call("PUT", desk.ticket + OPEN, value=new)).status_code == 403, who
    await desk.no(404, "مفيش حاجة محفوظة", "PUT", f"{desk.ticket}/private/accessories", value="x")
    # Over, there is no device to open. Put back a stage after a handover by mistake, it is asked for again.
    await desk.ok("POST", f"{desk.ticket}/stage", stage="ready")
    await desk.ok("POST", f"{desk.ticket}/stage", stage="delivered", unbilled_reason="مجاملة")
    await desk.no(409, "التذكرة خلصت", "PUT", desk.ticket + OPEN, value=new)
    await desk.ok("POST", f"{desk.ticket}/stage", stage="ready", internal_note="اتسلّم بالغلط")
    assert "device_password" not in await _stored(env, desk)
    await desk.ok("PUT", desk.ticket + OPEN, value=new)
    assert (await _stored(env, desk))["device_password"] == new
    rows = await _sql(env, "SELECT details, audit_log::text FROM audit_log WHERE tenant_id = :t AND action_type = 'write_private'", t=env["tenant_id"])
    assert [json.loads(r[0]) for r in rows] == [{"field": "باسورد الجهاز"}] * 3 and not [r for r in rows if new in r[1] or SECRET in r[1]]


async def test_it_is_on_no_paper_message_page_of_the_customers_file_or_search():
    env = await _shop()
    env["owner"] = await _another_user(env, "admin", "privacy", "repairs:view", "repairs:manage")
    desk = await _booked(env)
    ticket_id = uuid.UUID(desk.ticket[1:])

    async def paper(s):
        class Owner:
            id, tenant_id = env["owner"], env["tenant_id"]
        ticket = await own_ticket(s, ticket_id, Owner)
        return [await receipt.receipt_html(s, ticket, lang) for lang in ("ar", "en")]
    ar, en = await _in_shop(env, paper)
    assert "شاحن وفلاشة" in ar and "Received with the device" in en
    assert not [p for p in (ar, en) if SECRET in p or "باسورد" in p or "password" in p.lower().split("<body", 1)[1]]
    assert SECRET not in json.dumps(await Desk(env, "owner").ok("GET", f"{desk.ticket}/messages"), ensure_ascii=False)
    assert SECRET not in str(await _in_shop(env, lambda s: tracking.visitor_view(s, ticket_id)))
    assert [i["tracking_code"] for i in (await desk.ok("GET", f"?search={desk.code}"))["items"]] == [desk.code]
    assert (await Desk(env, "owner").ok("GET", f"?search={SECRET}"))["items"] == []
    async with _client() as c:
        row = _sheet(await c.get("/exports/files/repairs", headers=_auth(env["owner"], env["tenant_id"])))[0]
    assert (row["باسورد الجهاز"].value, row["المستلم مع الجهاز"].value) == (F.MASK, "شاحن وفلاشة")


async def test_a_private_field_the_shop_added_is_read_the_same_way_by_who_has_privacy():
    env = await _shop()
    env["settings"], env["owner"] = await _another_user(env, "settings"), await _another_user(env, "privacy", "repairs:view", "repairs:manage")
    async with _client() as c:
        r = await c.post("/settings/fields/repair_ticket", headers=_auth(env["settings"], env["tenant_id"]),
                         json={"label": "رقم البطاقة", "label_en": "National ID", "type": "text", "sensitive": True, "searchable": True})
        assert r.status_code == 201, r.text
        key = r.json()["key"]
    desk = await _booked(env, **{key: "29001011234567"})
    await desk.no(403, "مالكش صلاحية", "POST", f"{desk.ticket}/private/{key}")
    assert await Desk(env, "owner").ok("POST", f"{desk.ticket}/private/{key}") == {"value": "29001011234567"}
    assert await _opened(env) == [(env["owner"], {"field": "رقم البطاقة"})]
    assert (await Desk(env, "owner").ok("GET", "?search=29001011234567"))["items"] == []
    # It is the shop's to keep: only what is the device's goes with the device.
    await desk.ok("POST", f"{desk.ticket}/stage", stage="returned_unrepaired")
    assert await _stored(env, desk) == {"accessories": "شاحن وفلاشة", key: "29001011234567"}


@pytest.mark.parametrize("electronics", [False, True])
async def test_it_is_wiped_when_the_device_goes(electronics):
    env = await (_electronics() if electronics else _shop())
    came = {"accessories": ["charger"]} if electronics else {}
    for end in ("delivered", "returned_unrepaired", None):
        desk = Desk(env)
        desk.ticket = "/" + (await desk.ok("POST", "", customer_name="منى", customer_phone="01012345678", device_label="لابتوب",
                                           extra={"device_password": SECRET, **came}))["item"]["id"]
        await desk.ok("POST", f"{desk.ticket}/stage", stage="ready")
        assert (await _stored(env, desk))["device_password"] == SECRET, "ready isn't gone"
        out = await desk.ok("POST", f"{desk.ticket}/stage", stage=end, unbilled_reason="مجاملة") if end else await desk.ok("POST", f"{desk.ticket}/cancel")
        assert await _stored(env, desk) == came == out["item"]["extra"], end
        await desk.no(404, "مفيش حاجة محفوظة", "POST", desk.ticket + OPEN)
    assert await _opened(env) == []


async def test_only_a_private_field_of_a_ticket_here_opens():
    env, other = await _shop(), await _shop()
    desk = await _booked(env)
    for ticket, key in ((desk.ticket, "accessories"), (desk.ticket, "nothing"), (desk.ticket, "customer_name")):
        await desk.no(404, "مفيش حاجة محفوظة", "POST", f"{ticket}/private/{key}")
    await Desk(other).no(404, "التذكرة غير موجودة", "POST", desk.ticket + OPEN)
    assert await _opened(env) == await _opened(other) == []
