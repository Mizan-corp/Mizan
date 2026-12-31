"""The warranty on a repair, through the API and against the database: written at the handover, counted in the shop's own days, and
said by the ticket, both papers and the tracking page only when one was given."""
import json
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest

from app.activities.general.modules.repairs import tracking, warranty
from app.db.base import AsyncSessionLocal
from app.platform.site.render import _track_warranty
from app.platform.tenancy import clock
from app.platform.tenancy.context import bind_tenant
from tests.test_money_flows_sales import cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_record_sale import _another_user, _sql
from tests.test_repairs_bill import DESK, Desk, _printed, _shop
from tests.test_repairs_customer import _words
from tests.test_repairs_inspection import UNREPAIRED, _ask, _electronics
from tests.test_reporting import _auth, _client

SETTING = "repairs.warranty_days"
WHY = "مجاملة"  # no price and no invoice: asked, and it goes


async def _usual(env, days) -> int:
    env.setdefault("settings", await _another_user(env, "settings"))
    async with _client() as c:
        return (await c.put("/settings/values", json={"values": {SETTING: days}}, headers=_auth(env["settings"], env["tenant_id"]))).status_code


async def _given(desk) -> dict | None:
    return (await desk.ok("GET", desk.ticket))["item"]["warranty"]


def _until(days: int) -> str:
    return (clock.today() + timedelta(days=days)).isoformat()


async def _receipt(desk, lang="ar") -> str:
    async with _client() as c:
        token = (await c.post("/auth/print-token", json={}, headers=_auth(desk.env[desk.who], desk.env["tenant_id"]))).json()["token"]
        r = await c.get(f"/repairs/tickets{desk.ticket}/receipt", params={"token": token, "lang": lang}, headers={"accept": "text/html"})
    assert r.status_code == 200, r.text
    return _words(r.text)


async def _visitor(env, desk) -> dict:
    async with AsyncSessionLocal() as db:
        await bind_tenant(db, env["tenant_id"])
        return await tracking.visitor_view(db, uuid.UUID(desk.ticket[1:]))


def test_the_last_day_is_counted_from_the_handover_that_day_included():
    assert warranty.last_day(30, date(2027, 3, 1)) == date(2027, 3, 31)
    assert warranty.last_day(1, date(2026, 12, 31)) == date(2027, 1, 1)
    assert [warranty.length(n, "ar") for n in (1, 2, 3, 30)] == [f"{n} من يوم التسليم" for n in ("يوم واحد", "يومين", "3 أيام", "30 يوم")]
    assert warranty.length(1, "en").startswith("1 day from") and warranty.length(30, "en").startswith("30 days from")


async def test_a_shop_that_says_nothing_of_a_warranty_sees_no_change():
    env = await _shop()
    desk = await Desk(env).book()
    await desk.ready()
    assert (await desk.ok("GET", desk.ticket))["item"]["warranty_days"] is None, "nobody is asked"
    await desk.ok("POST", f"{desk.ticket}/stage", stage="delivered", unbilled_reason=WHY)
    assert await _given(desk) == {"days": None, "until": None, "over": False}
    assert "ضمان" not in await _receipt(desk) and (await _visitor(env, desk))["warranty"] is None
    # It can still give one, for this device alone.
    out = (await desk.ok("POST", f"{desk.ticket}/warranty", days=14))["item"]["warranty"]
    assert out == {"days": 14, "until": _until(14), "over": False}


async def test_the_handover_writes_it_and_every_place_says_the_day():
    env = await _shop()
    assert [await _usual(env, wrong) for wrong in (0, 3651, 30.5, "شهر")] == [422] * 4
    assert await _usual(env, 30) == 200
    desk = await Desk(env).book("342")
    await desk.add()
    assert (await desk.ok("GET", desk.ticket))["item"]["warranty_days"] == 30 and await _given(desk) is None
    # The invoice before the handover has no day to give; the same one printed after it has.
    await desk.ok("POST", f"{desk.ticket}/invoice", **desk.bill())
    assert "ضمان" not in _words((await _printed(desk)).text)
    await desk.ready()
    for wrong in (0, 3651, "شهر"):
        assert (await desk.call("POST", f"{desk.ticket}/stage", stage="delivered", warranty_days=wrong)).status_code == 422
    item = (await desk.ok("POST", f"{desk.ticket}/stage", stage="delivered", warranty_days=90))["item"]
    assert item["warranty"] == {"days": 90, "until": _until(90), "over": False}
    day = date.fromisoformat(_until(90))
    ar, en = warranty.on_paper(day, "ar"), warranty.on_paper(day, "en")
    assert ar in _words((await _printed(desk)).text) and en in _words((await _printed(desk, lang="en")).text)
    assert ar in await _receipt(desk) and "90 يوم من يوم التسليم" in await _receipt(desk) and en in await _receipt(desk, "en")
    await _sql(env, "INSERT INTO store_settings (tenant_id, key, value) VALUES (:t, 'repairs.receipt', '{\"paper\": \"A4\"}')", t=env["tenant_id"])
    assert (await _receipt(desk)).count(ar) == 2 and ar in _words((await _printed(desk)).text), "both copies, and the A4 invoice"
    seen = await _visitor(env, desk)
    assert seen["warranty"] == {"until": _until(90), "over": False} and "90" not in str(seen["warranty"])
    assert "ضمان الإصلاح حتى" in _track_warranty(seen, "ar") and "Repair warranty until" in _track_warranty(seen, "en")


async def test_an_empty_box_gives_none_and_a_request_that_does_not_say_gives_the_usual():
    env = await _shop()
    await _usual(env, 30)
    for said, until in (({"warranty_days": None}, None), ({}, _until(30))):
        desk = await Desk(env).book("650")
        await desk.ready()
        out = await desk.ok("POST", f"{desk.ticket}/invoice", **desk.bill(stage="delivered", **said))
        assert out["item"]["warranty"]["until"] == until, said
    free = await Desk(env, "boss").book()
    await free.ready()
    out = await free.ok("POST", f"{free.ticket}/invoice", **free.bill(price_id=None, payments=[], free_reason="ضمان MNT-1", stage="delivered", warranty_days=7))
    assert out["item"]["warranty"]["until"] == _until(7)


async def test_a_device_nobody_repaired_has_none():
    env = await _electronics()
    await _usual(env, 30)
    back, refused, inspected, cancelled = [await Desk(env).book() for _ in range(4)]
    await back.ready()
    await back.ok("POST", f"{back.ticket}/stage", stage=UNREPAIRED, warranty_days=30)
    await _ask(refused, "900", "declined")
    await refused.ok("POST", f"{refused.ticket}/stage", stage="delivered", warranty_days=30)
    await _ask(inspected, "100", purpose="inspection")
    await inspected.ok("POST", f"{inspected.ticket}/stage", stage="delivered", unbilled_reason="دفع لصاحب المحل", warranty_days=30)
    await cancelled.ok("POST", f"{cancelled.ticket}/cancel")
    for desk in (back, refused, inspected, cancelled, await Desk(env).book()):
        assert await _given(desk) is None
        await desk.no(409, "الضمان بيتكتب على جهاز اتصلّح", "POST", f"{desk.ticket}/warranty", days=30)


async def test_moved_back_it_is_given_again_at_the_next_handover():
    env = await _shop()
    await _usual(env, 30)
    desk = await Desk(env).book()
    await desk.ready()
    await desk.ok("POST", f"{desk.ticket}/stage", stage="delivered", unbilled_reason=WHY, warranty_days=60)
    item = (await desk.ok("POST", f"{desk.ticket}/stage", stage="ready", internal_note="نسي الشاحن"))["item"]
    assert (item["warranty"], item["warranty_days"]) == (None, 60), "the box starts from what they were given"
    assert (await _visitor(env, desk))["warranty"] is None
    assert (await desk.ok("POST", f"{desk.ticket}/stage", stage="delivered", unbilled_reason=WHY, warranty_days=45))["item"]["warranty"]["until"] == _until(45)


@pytest.mark.parametrize(("moment", "handed_over"), [
    (datetime(2027, 3, 1, 22, 30, tzinfo=UTC), date(2027, 3, 2)),  # past midnight in Cairo
    (datetime(2027, 3, 1, 20, 0, tzinfo=UTC), date(2027, 3, 1)),
])
async def test_the_day_is_the_shops_and_the_last_one_is_covered(monkeypatch, moment, handed_over):
    env = await _shop()
    desk = await Desk(env).book()
    await desk.ready()
    monkeypatch.setattr(clock, "now", lambda: moment.astimezone(clock.TZ))
    await desk.ok("POST", f"{desk.ticket}/stage", stage="delivered", unbilled_reason=WHY, warranty_days=30)
    last = handed_over + timedelta(days=30)
    assert (await _given(desk))["until"] == last.isoformat()
    for later, over in ((last, False), (last + timedelta(days=1), True)):
        monkeypatch.setattr(clock, "now", lambda later=later: datetime.combine(later, datetime.min.time(), tzinfo=clock.TZ))
        assert (await _given(desk))["over"] == over and (await _visitor(env, desk))["warranty"]["over"] == over


async def test_put_right_later_it_still_runs_from_the_handover_and_the_log_keeps_both():
    env = await _shop()
    desk = await Desk(env).book()
    await desk.ready()
    await desk.ok("POST", f"{desk.ticket}/stage", stage="delivered", unbilled_reason=WHY, warranty_days=30)
    await _sql(env, "UPDATE record_stage_events SET created_at = '2026-03-01T10:00:00Z' WHERE tenant_id = :t AND to_stage = 'delivered'", t=env["tenant_id"])
    assert (await desk.ok("GET", desk.ticket))["handed_over_on"] == "2026-03-01"
    for days, until in ((60, "2026-04-30"), (60, "2026-04-30"), (None, None)):
        assert (await desk.ok("POST", f"{desk.ticket}/warranty", days=days))["item"]["warranty"]["until"] == until
    rows = await _sql(env, "SELECT details, branch_id FROM audit_log WHERE tenant_id = :t AND action_type = 'change_warranty' ORDER BY created_at", t=env["tenant_id"])
    assert [json.loads(r[0])["warranty_until"] for r in rows] == [{"from": _until(30), "to": "2026-04-30"}, {"from": "2026-04-30", "to": None}]
    assert {r[1] for r in rows} == {env["warehouse_id"]}
    reader = await _another_user(env, "repairs:view")
    async with _client() as c:
        r = await c.post(f"/repairs/tickets{desk.ticket}/warranty", json={"days": 5}, headers=_auth(reader, env["tenant_id"]))
    assert r.status_code == 403


async def test_a_shop_with_repairs_only_gives_the_day_on_its_own_receipt():
    env = await _shop()
    await _sql(env, "UPDATE tenants SET active_modules = '[\"repairs\"]'::jsonb WHERE id = :t", t=env["tenant_id"])
    env["alone"] = await _another_user(env, *DESK[:2])
    desk = await Desk(env, "alone").book()
    await desk.ready()
    await desk.ok("POST", f"{desk.ticket}/stage", stage="delivered", warranty_days=30)
    assert warranty.on_paper(date.fromisoformat(_until(30)), "ar") in await _receipt(desk)
