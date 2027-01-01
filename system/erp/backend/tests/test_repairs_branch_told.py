"""The branch a customer is told to collect a device from: in the message that it is ready, offered again when the device is
sent elsewhere, and on the site's tracking page. In a shop of several branches only."""
import uuid

from app.activities.general.modules.repairs import tracking
from app.activities.general.modules.repairs.service import LADDER
from app.platform.site import render
from tests.test_money_flows_sales import cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_record_sale import _in_shop, _sql
from tests.test_repairs_bill import Desk, _shop
from tests.test_repairs_branch import THERE, _book, _two
from tests.test_reporting import _auth, _client

READY = ["diagnosis", "repairing", "ready"]


async def _address(env, branch, address="", phone="") -> None:
    await _sql(env, "UPDATE warehouses SET address = :a, phone = :p WHERE id = :i", a=address, p=phone, i=branch)


async def _stages(desk, *stages) -> None:
    for stage in stages:
        await desk.ok("POST", f"{desk.ticket}/stage", stage=stage, internal_note=f"ملاحظة {uuid.uuid4()}")


async def _ready_words(desk) -> dict:
    return next(m for m in (await desk.ok("GET", f"{desk.ticket}/messages"))["items"] if m["id"] == "repair.ready")


async def _queue(env, ticket) -> list[str]:
    rows = await _sql(env, "SELECT status FROM customer_messages WHERE record_id = :i AND message = 'repair.ready' ORDER BY created_at", i=uuid.UUID(ticket[1:]))
    return [status for [status] in rows]


async def _seen(env, desk) -> dict | None:
    return (await _in_shop(env, lambda s: tracking.visitor_view(s, uuid.UUID(desk.ticket[1:]))))["branch"]


async def test_the_ready_message_says_which_branch_to_come_to_and_how_to_reach_it():
    env = await _two()
    await _address(env, env["other_id"], "9 شارع 9، المعادي.", "0225190000")
    there, here = Desk(env, "there"), Desk(env)
    for desk in (there, here):
        await _book(desk)
        await _stages(desk, *READY)
    said = await _ready_words(there)
    assert said["text"].endswith("جاهز، تقدر تيجي تستلمه من فرع المعادي. العنوان: 9 شارع 9، المعادي. تليفون الفرع: 0225190000.")
    assert said["text_en"].endswith("is ready. You can come and pick it up from فرع المعادي. Address: 9 شارع 9، المعادي. The branch’s phone: 0225190000.")
    assert (await _ready_words(here))["text"].endswith("تستلمه من فرع وسط البلد."), "it has neither: nothing is said of them"
    # The other branch closed: one is left, and nobody asks which.
    await _sql(env, "UPDATE warehouses SET is_active = false WHERE id = :i", i=env["other_id"])
    for desk in (there, here):
        assert (await _ready_words(desk))["text"].endswith("جاهز، تقدر تيجي تستلمه.")


async def test_a_shop_of_one_branch_says_what_it_always_said():
    env = await _shop()
    await _address(env, env["warehouse_id"], "5 شارع طلعت حرب", "0223900000")
    desk = Desk(env)
    await _book(desk)
    await _stages(desk, *READY)
    said = await _ready_words(desk)
    assert said["text"].endswith("جاهز، تقدر تيجي تستلمه.") and said["text_en"].endswith("is ready. You can come and pick it up.")
    assert await _seen(env, desk) is None


async def test_a_device_sent_elsewhere_once_ready_has_its_message_offered_again():
    env = await _two()
    here, there = str(env["warehouse_id"]), str(env["other_id"])
    desk = Desk(env)

    async def sent():
        async with _client() as c:
            r = await c.post("/customer-messages/opened", headers=_auth(env["desk"], env["tenant_id"]),
                             json={"record": "repair_ticket", "record_id": desk.ticket[1:], "message": "repair.ready", "lang": "ar"})
            assert r.status_code == 200, r.text
    await _book(desk)
    await desk.ok("POST", f"{desk.ticket}/branch", warehouse_id=there)  # on its way to the workshop: nobody was told anything yet
    await _stages(desk, *READY)
    assert await _queue(env, desk.ticket) == ["waiting"]
    await sent()
    await desk.ok("POST", f"{desk.ticket}/customer", customer_name="منى سالم", customer_phone="01012345678")
    assert await _queue(env, desk.ticket) == ["sent"], "nothing about the branch changed"
    for n, branch in enumerate((here, there, here), start=1):
        await desk.ok("POST", f"{desk.ticket}/branch", warehouse_id=branch)
        assert await _queue(env, desk.ticket) == ["sent"] * n + ["waiting"]
        await sent()
    # Back to the bench, sent elsewhere from there, and ready again: he was told another branch.
    await _stages(desk, "repairing")
    await desk.ok("POST", f"{desk.ticket}/branch", warehouse_id=there)
    await _stages(desk, "ready")
    assert await _queue(env, desk.ticket) == ["sent"] * 4 + ["waiting"]


async def test_the_tracking_page_says_it_only_once_the_device_is_ready():
    env = await _two()
    await _address(env, env["other_id"], "9 شارع 9", "02 2519-0000")
    desk = Desk(env, "there")
    await _book(desk)
    for stage in READY[:-1]:
        await _stages(desk, stage)
        assert await _seen(env, desk) is None, stage
    await _stages(desk, "ready")
    assert await _seen(env, desk) == {"name": THERE, "address": "9 شارع 9", "phone": "02 2519-0000"}
    await desk.ok("POST", f"{desk.ticket}/stage", stage="delivered", unbilled_reason="مجاملة")
    assert await _seen(env, desk) is None


def test_the_page_shows_the_branch_and_a_phone_to_call():
    node = {"type": "maintenance_track", "id": "t", "settings": {}, "content": {}}
    result = {"device_label": "Lenovo", "tracking_code": None, "step_key": "ready", "step_name": "جاهز", "step_name_en": "Ready", "step_position": 5,
              "step_total": len(LADDER), "public_note": None, "price": None, "updated_on": None}

    def page(lang, branch):
        return render._render_node(node, lang, "desktop", track={"result": {**result, "branch": branch}})
    whole = page("ar", {"name": "<فرع> المعادي", "address": "9 شارع 9", "phone": "02 2519-0000"})
    assert "الاستلام من: <bdi>&lt;فرع&gt; المعادي</bdi>" in whole and "9 شارع 9" in whole and 'href="tel:0225190000"' in whole
    bare = page("en", {"name": THERE, "address": "", "phone": ""})
    assert f"Collect it from: <bdi>{THERE}</bdi>" in bare and "tel:" not in bare and "<br>" not in bare.split("mz-track-branch")[1].split("</p>")[0]
    assert "mz-track-branch" not in page("ar", None)
