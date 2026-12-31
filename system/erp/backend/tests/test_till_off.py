"""A shop whose till is off (Settings › How you work): the server refuses a sale and a new shift, takes what a till saved before
that, and whoever turns it off reads first which shifts are open and which tills may hold unsent sales."""
import os
from datetime import UTC, datetime, timedelta

import pytest

from app.db.base import AsyncSessionLocal
from app.framework.composition import turn_off
from app.platform.billing.services.plan_gating import LATE_DAYS
from app.platform.tenancy.context import bind_tenant
from app.platform.tenancy.models import Tenant
from tests.test_plan_end import HOUR, _synced
from tests.test_ready_sales_pos import _client, _env, _sql
from tests.test_till_offline import _offer, _offline_sale, _sync, cleanup_db_connections  # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
MODULES = ["core", "inventory", "contacts", "finance", "pos", "sales"]


async def _shop() -> dict:
    env = await _env()
    async with AsyncSessionLocal() as s:
        (await s.get(Tenant, env["tid"])).active_modules = MODULES
        await s.commit()
    return env


async def _press(c, env, name: str, on: bool, look: bool = False) -> dict:
    """Press it on «شكل الشغل», and save it."""
    async def sent(method: str, path: str, **more) -> dict:
        r = await c.request(method, f"/modules/shape{path}", json={"presses": [{"name": name, "on": on}], **more}, headers=env["h"]["manager"])
        assert r.status_code == 200, r.text
        return r.json()

    page = await sent("POST", "/look")
    return page if look else await sent("PUT", "", expects=[change["name"] for change in page["changes"]])


async def _turn_off(c, env, ago: timedelta = timedelta()) -> None:
    async with AsyncSessionLocal() as s:  # not by the page, which waits for the open shifts
        await bind_tenant(s, env["tid"])
        assert set(await turn_off(s, await s.get(Tenant, env["tid"]), "pos", env["manager"])) == {"pos", "sales"}
        await s.commit()
    await _sql(env, "UPDATE module_retention SET removed_at = :at WHERE tenant_id = :t", at=datetime.now(UTC) - ago, t=env["tid"])


def _open(env, **kw) -> dict:
    return {"warehouse_id": str(env["wh"]), "initial_amount": "0", **kw}


async def test_a_sale_and_a_shift_are_refused_until_the_till_is_on_again():
    env = await _shop()
    async with _client() as c:
        h = env["h"]["cashier"]
        now = _offer(await _sync(c, env))
        draft = await c.post("/sales/draft", json=_offline_sale(env, now), headers=h)
        assert draft.status_code == 200, draft.text
        await _turn_off(c, env)
        for sale in (_offline_sale(env, now), _offline_sale(env, None)):
            r = await c.post("/sales", json=sale, headers=h)
            assert r.status_code == 409 and "الكاشير" in r.json()["detail"] and "How you work" in r.json()["detail_en"], r.text
        assert (await c.put(f"/sales/{draft.json()['id']}/confirm", headers=h)).status_code == 409
        # The shift that was open is still counted; another one isn't opened.
        assert (await c.post(f"/shifts/{env['shift']}/close", json={"closing_balance": "1000"}, headers=h)).status_code == 200
        assert (await c.post("/shifts/open", json=_open(env), headers=h)).status_code == 409
        assert (await _press(c, env, "pos", True))["changes"] == []
        assert (await c.post("/shifts/open", json=_open(env), headers=h)).status_code == 200
        assert (await c.post("/sales", json=_offline_sale(env, now), headers=h)).status_code == 200


async def test_what_a_till_saved_before_it_was_turned_off_is_taken_and_nothing_after():
    env = await _shop()
    async with _client() as c:
        h = env["h"]["cashier"]
        fresh = _offer(await _sync(c, env))

        async def sell(prices_ago: float, saved_ago: float) -> int:
            offer = _synced(env, fresh, timedelta(hours=prices_ago))
            return (await c.post("/sales", json={**_offline_sale(env, offer), "saved_seconds_ago": int(saved_ago * HOUR)}, headers=h)).status_code

        await _turn_off(c, env, timedelta(hours=2))
        assert await sell(5, 3) == 200
        assert await sell(5, 1) == 409  # saved after it
        assert await sell(1, 3) == 409  # it says before, and its prices are from after
        await _sql(env, "UPDATE module_retention SET removed_at = :at WHERE tenant_id = :t", at=datetime.now(UTC) - timedelta(days=LATE_DAYS, hours=1), t=env["tid"])
        assert await sell(24 * LATE_DAYS + 3, 24 * LATE_DAYS + 2) == 409  # too late


async def test_a_shift_opens_only_for_the_saved_sales():
    env = await _shop()
    async with _client() as c:
        h = env["h"]["cashier"]
        offer = _synced(env, _offer(await _sync(c, env)), timedelta(hours=5))
        assert (await c.post(f"/shifts/{env['shift']}/close", json={"closing_balance": "1000"}, headers=h)).status_code == 200
        await _sql(env, "UPDATE shifts SET closed_at = now() - interval '4 hours', started_at = now() - interval '9 hours' WHERE id = :s", s=env["shift"])
        await _turn_off(c, env, timedelta(hours=2))
        late = {"opened_at": (datetime.now(UTC) - timedelta(hours=1)).isoformat()}
        assert [(await c.post("/shifts/open", json=_open(env, **kw), headers=h)).status_code for kw in ({}, late)] == [409, 409]
        opened = await c.post("/shifts/open", json=_open(env, for_saved_sales=True), headers=h)
        assert opened.status_code == 200, opened.text
        saved = {**_offline_sale(env, offer, shift_id=opened.json()["id"]), "saved_seconds_ago": 3 * HOUR}
        assert (await c.post("/sales", json=saved, headers=h)).status_code == 200
        assert (await c.post(f"/shifts/{opened.json()['id']}/close", json={"closing_balance": "100"}, headers=h)).status_code == 200
        early = _open(env, opened_at=(datetime.now(UTC) - timedelta(hours=3)).isoformat())  # opened on the device, before
        assert (await c.post("/shifts/open", json=early, headers=h)).status_code == 200


async def test_whoever_has_only_their_own_shift_closes_it_and_opens_no_other():
    """The reception of a clinic or a workshop (`shifts:own`) is refused for the till being off, like the cashier."""
    env = await _shop()
    await _sql(env, "UPDATE sys_roles SET grants = '[\"shifts:own\"]' WHERE tenant_id = :t AND id = (SELECT active_role_id FROM users WHERE id = :u)",
               t=env["tid"], u=env["cashier"])
    async with _client() as c:
        h = env["h"]["cashier"]
        await _turn_off(c, env, timedelta(hours=2))
        assert [s["id"] for s in (await c.get("/shifts", params={"open_only": "true"}, headers=h)).json()] == [str(env["shift"])]
        assert (await c.post(f"/shifts/{env['shift2']}/close", json={"closing_balance": "0"}, headers=h)).status_code == 403
        assert (await c.post(f"/shifts/{env['shift']}/close", json={"closing_balance": "1000"}, headers=h)).status_code == 200
        r = await c.post("/shifts/open", json=_open(env), headers=h)
        assert r.status_code == 409 and "«الكاشير»" in r.json()["detail"], r.text
        assert (await c.post("/shifts/open", json=_open(env, for_saved_sales=True), headers=h)).status_code == 200


async def test_whoever_turns_it_off_reads_first_what_is_open():
    env = await _shop()
    async with _client() as c:
        async def unfinished(module="pos") -> list[dict]:
            stopped = (await _press(c, env, module, False, look=True))["unfinished"]
            assert not stopped or (stopped["of"] or {}).get("en") == (None if module == "pos" else "Till"), stopped  # it goes with the stock
            return stopped["work"] if stopped else []

        await _sql(env, "UPDATE users SET full_name = 'كريم' WHERE id = :u", u=env["cashier"])
        assert len(await unfinished()) == 2  # both cashiers'
        await _sql(env, "UPDATE shifts SET status = 'closed', closed_at = now() WHERE id = :s", s=env["shift2"])
        one, = await unfinished()
        assert one["names"][0] == "كريم" and (one["text"], one["text_en"]) == ("وردية مفتوحة من {at}", "Shift open since {at}")
        assert datetime.fromisoformat(one["at"])
        assert await unfinished("inventory") == [one]
        await _sql(env, "UPDATE shifts SET till_seen_at = now() - interval '1 hour' WHERE id = :s", s=env["shift"])
        assert ["ما اتبعتتش" in w["text"] for w in await unfinished()] == [False, True]
        await c.post(f"/shifts/{env['shift']}/close", json={"closing_balance": "1000"}, headers=env["h"]["cashier"])
        assert await unfinished() == []
