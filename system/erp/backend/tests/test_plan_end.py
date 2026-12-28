"""The end of a trial or a paid period: everyone signed in can learn it (GET /billing/access), the owner is warned 7, 3
and 1 days before, and the sales a till saved without a connection before the end are still taken after it."""
import asyncio
import os
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.activities.general.modules.pos import offline
from app.platform.billing.services import plan_gating
from app.platform.billing.services.end_notice import warn_step, within_ar
from app.platform.tenancy import clock
from app.platform.tenancy.context import current_tenant_id
from tests.test_ready_sales_pos import PASSWORD, _client, _env, _sql
from tests.test_till_offline import _offer, _offline_sale, _sync, cleanup_db_connections  # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
HOUR = 3600


async def _ends(env, ago: timedelta, plan="pro"):
    """The workspace's paid period (or trial) ended `ago`; negative: it is still ahead."""
    trial = plan == "trial"
    await _sql(env, f"UPDATE tenants SET plan = :p, {'trial_ends_at' if trial else 'paid_until'} = :e, "
                    f"{'paid_until' if trial else 'trial_ends_at'} = NULL WHERE id = :t", p=plan, e=datetime.now(UTC) - ago, t=env["tid"])


def _synced(env, offer: dict, ago: timedelta) -> dict:
    """The same prices as the server signed them `ago`."""
    at = (datetime.now(UTC) - ago).isoformat(timespec="seconds")
    current_tenant_id.set(env["tid"])
    p = {**offer, "at": at, "sig": offline._sign(env["product"], offline.Decimal(offer["retail"]), offline.Decimal(offer["wholesale"]), at)}
    current_tenant_id.set(None)
    return p


async def test_everyone_signed_in_learns_when_it_ends_and_that_it_has():
    env = await _env()
    async with _client() as c:
        async def access(who="cashier"):
            r = await c.get("/billing/access", headers=env["h"][who])
            assert r.status_code == 200, r.text
            return r.json()

        await _sql(env, "UPDATE tenants SET plan = 'pro', paid_until = NULL WHERE id = :t", t=env["tid"])
        assert await access() == {"trial": False, "ends_at": None, "days_left": None, "ended": None, "pays": False}
        for plan, why in (("pro", "paid"), ("trial", "trial")):
            await _ends(env, -timedelta(days=2), plan)
            now = await access()
            assert (now["ended"], now["trial"]) == (None, plan == "trial") and datetime.fromisoformat(now["ends_at"]) > datetime.now(UTC)
            await _ends(env, timedelta(minutes=1), plan)
            assert (await access())["ended"] == why
        assert (await c.get("/billing/access")).status_code == 401
        assert (await access("manager"))["pays"] is True       # nobody here has an owner account: who runs it
        # What it costs and what was paid stays with those who run the workspace.
        assert (await c.get("/billing/subscription", headers=env["h"]["cashier"])).status_code == 403


async def test_a_sale_saved_before_the_end_is_taken_after_it():
    env = await _env()
    async with _client() as c:
        h = env["h"]["cashier"]
        offer = _synced(env, _offer(await _sync(c, env)), timedelta(hours=5))
        await _ends(env, timedelta(hours=2))

        async def send(ago_hours, given=offer, **kw):
            return await c.post("/sales", json={**_offline_sale(env, given, **kw), "saved_seconds_ago": int(ago_hours * HOUR)}, headers=h)

        body = {**_offline_sale(env, offer), "saved_seconds_ago": 3 * HOUR}
        first = await c.post("/sales", json=body, headers=h)
        assert first.status_code == 200, first.text
        assert (await c.post("/sales", json=body, headers=h)).json()["id"] == first.json()["id"]     # sent twice, sold once
        # Sold after the end, or not saved at all: refused, and it says why.
        for refused in (await send(1), await c.post("/sales", json=_offline_sale(env, offer), headers=h)):
            assert refused.status_code == 403 and refused.headers["x-mizan-read-only"] == "paid", refused.text
    assert len(await _sql(env, "SELECT 1 FROM sales WHERE tenant_id = :t", t=env["tid"])) == 1


async def test_the_devices_word_alone_doesnt_open_a_closed_shop():
    """Fails if a sale made after the end can be passed off as an old one."""
    env, other = await _env(), await _env()
    async with _client() as c:
        h = env["h"]["cashier"]
        await _ends(env, timedelta(hours=2))
        after = _offer(await _sync(c, env))                       # the till had a connection after the end
        before = _synced(env, after, timedelta(hours=5))
        foreign = _synced(other, _offer(await _sync(c, other)), timedelta(hours=5))
        for given in (None, after, foreign, {**after, "at": before["at"]}, {**before, "sig": "x"}):
            r = await c.post("/sales", json={**_offline_sale(env, given), "saved_seconds_ago": 3 * HOUR}, headers=h)
            assert r.status_code == 403, (given, r.text)
        assert (await c.post("/sales", json={**_offline_sale(env, before), "saved_seconds_ago": -5}, headers=h)).status_code == 422
        # Neither the other ways to make a sale, nor any other change.
        assert (await c.post("/sales/quotations", json={**_offline_sale(env, before), "saved_seconds_ago": 3 * HOUR}, headers=h)).status_code == 403
        assert (await c.post("/customers", json={"name": "x"}, headers=h)).status_code == 403
        # A suspended workspace takes nothing.
        await _sql(env, "UPDATE tenants SET status = 'suspended' WHERE id = :t", t=env["tid"])
        assert (await c.post("/sales", json={**_offline_sale(env, before), "saved_seconds_ago": 3 * HOUR}, headers=h)).status_code == 403


async def test_saved_sales_wait_for_the_renewal_once_a_week_has_passed():
    env = await _env()
    async with _client() as c:
        h = env["h"]["cashier"]
        fresh = _offer(await _sync(c, env))
        days = plan_gating.LATE_DAYS
        body = {**_offline_sale(env, _synced(env, fresh, timedelta(days=days, hours=3))), "saved_seconds_ago": int(timedelta(days=days, hours=2).total_seconds())}
        await _ends(env, timedelta(days=days, hours=1))
        assert (await c.post("/sales", json=body, headers=h)).status_code == 403
        await _ends(env, -timedelta(days=30))                     # paid: the same sale goes in
        assert (await c.post("/sales", json=body, headers=h)).status_code == 200


async def test_a_shift_opens_after_the_end_for_the_saved_sales_and_sells_nothing_else():
    env = await _env()
    async with _client() as c:
        h = env["h"]["cashier"]
        fresh = _offer(await _sync(c, env))
        offer = _synced(env, fresh, timedelta(hours=5))
        assert (await c.post(f"/shifts/{env['shift']}/close", json={"closing_balance": "1000"}, headers=h)).status_code == 200
        await _ends(env, timedelta(hours=2))
        saved = {**_offline_sale(env, offer), "saved_seconds_ago": 3 * HOUR}
        assert (await c.post("/sales", json=saved, headers=h)).status_code == 400            # cash needs an open shift
        opened = await c.post("/shifts/open", json={"warehouse_id": str(env["wh"]), "initial_amount": "0"}, headers=h)
        assert opened.status_code == 200, opened.text
        assert (await c.post("/sales", json={**saved, "shift_id": opened.json()["id"]}, headers=h)).status_code == 200
        assert (await c.post("/sales", json=_offline_sale(env, fresh, shift_id=opened.json()["id"]), headers=h)).status_code == 403
        assert (await c.post(f"/shifts/{opened.json()['id']}/transactions", json={"type": "deposit", "amount": "5"}, headers=h)).status_code == 403
    late = await _env()
    async with _client() as c:
        h = late["h"]["cashier"]
        assert (await c.post(f"/shifts/{late['shift']}/close", json={"closing_balance": "1000"}, headers=h)).status_code == 200
        await _ends(late, timedelta(days=plan_gating.LATE_DAYS, hours=1))
        assert (await c.post("/shifts/open", json={"warehouse_id": str(late["wh"]), "initial_amount": "0"}, headers=h)).status_code == 403


async def test_an_open_shift_is_counted_and_closed_after_the_end_and_nothing_else_moves_its_drawer():
    env = await _env()
    await _ends(env, timedelta(days=plan_gating.LATE_DAYS + 30))  # however long after
    manager = {"manager_id": str(env["manager"]), "manager_password": PASSWORD}
    async with _client() as c:
        mine, theirs = f"/shifts/{env['shift']}", f"/shifts/{env['shift2']}"
        for path, body in (("transactions", {"type": "expense", "amount": "5"}),
                           ("revenue-delivery", {"amount": "10", "safe_id": str(env["safe"]), **manager}),
                           ("transfer", {"to_user_id": str(env["manager"]), "amount": "1000"})):
            r = await c.post(f"{mine}/{path}", json=body, headers=env["h"]["cashier"])
            assert (r.status_code, r.headers.get("X-Mizan-Read-Only")) == (403, "paid"), (path, r.text)
        r = await c.post(f"{mine}/close", json={"closing_balance": "990", "next_day_drawer": "200"}, headers=env["h"]["cashier"])
        assert r.status_code == 200 and (r.json()["expected_balance"], r.json()["variance"]) == (1000, -10), r.text
        r = await c.post(f"{mine}/close", json={"closing_balance": "990"}, headers=env["h"]["cashier"])
        assert r.status_code == 400, r.text  # once
        r = await c.post(f"{theirs}/close-with-manager", json={"closing_balance": "500", "next_day_drawer": "200", **manager},
                         headers=env["h"]["cashier2"])
        assert r.status_code == 200, r.text
        assert (await c.post("/shifts/open", json={"warehouse_id": str(env["wh"]), "initial_amount": "0"}, headers=env["h"]["cashier"])).status_code == 403
    assert [s.status for s in await _sql(env, "SELECT status FROM shifts WHERE tenant_id = :t", t=env["tid"])] == ["closed", "closed"]
    assert (await _sql(env, "SELECT balance FROM safes WHERE id = :s", s=env["safe"]))[0].balance == 300  # the manager received it


async def test_an_on_site_install_without_a_licence_closes_its_shift_and_sells_nothing(monkeypatch):
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient

    from app.activities.general.modules.pos.routes import shifts
    from app.activities.general.modules.sales.routes import sales
    from app.onprem import licence, server

    monkeypatch.setattr(licence, "current", lambda: {"status": "expired"})
    api = FastAPI(root_path="/api")
    api.include_router(shifts.router)
    api.include_router(sales.router)
    server._licence_gate(api)
    async with AsyncClient(transport=ASGITransport(app=api), base_url="http://t") as c:
        async def gated(path):
            return (await c.post(path, json={})).json().get("code") == "licence_read_only"

        a_shift = f"/api/shifts/{uuid.uuid4()}"
        assert not await gated(f"{a_shift}/close") and not await gated(f"{a_shift}/close-with-manager")  # on to sign-in
        for path in (f"{a_shift}/transactions", f"{a_shift}/transfer", "/api/shifts/open", "/api/sales"):
            assert await gated(path), path


def test_the_steps_are_calendar_days_in_cairo():
    now = datetime.combine(clock.today(), datetime.min.time(), tzinfo=clock.TZ) + timedelta(hours=9)
    at = lambda days, hours=0: now + timedelta(days=days, hours=hours)  # noqa: E731
    assert [warn_step(at(d), now) for d in (9, 8, 7, 5, 4, 3, 2, 1)] == [None, None, 7, 7, 7, 3, 3, 1]
    assert warn_step(at(0, 1), now) == 1 and warn_step(at(0, -1), now) is None and warn_step(None, now) is None
    assert [within_ar(d) for d in (2, 3, 7, 11)] == ["خلال يومين", "خلال 3 أيام", "خلال 7 أيام", "خلال 11 يومًا"]


def test_days_left_is_rounded_up_and_never_0_before_the_end():
    end = datetime(2027, 1, 9, 0, 30, tzinfo=clock.TZ)  # half past midnight in Cairo: 22:30 UTC the day before
    left = lambda **before: clock.days_left(end, end - timedelta(**before))  # noqa: E731
    assert {left(seconds=s) for s in range(1, HOUR + 1)} == {1}  # the last hour, on both sides of midnight
    assert [left(hours=h) for h in (24, 24.1, 36, 48, 49)] == [1, 2, 2, 2, 3]
    assert left(days=14) == left(days=13, hours=23) == 14        # a new trial, and an hour into it
    assert [left(hours=-h) for h in (0, 1, 23, 24, 49)] == [0, 0, 0, -1, -2]  # passed
    assert clock.days_left(datetime(2027, 1, 8, 22, 30), end - timedelta(minutes=5)) == 1  # as the database gives it


@pytest.mark.parametrize("plan, ar, en", [("trial", "آخر يوم في التجربة", "Last day of the trial"),
                                          ("pro", "آخر يوم في الاشتراك", "Last day of the subscription")])
async def test_the_last_hour_is_the_last_day_on_every_screen_the_bell_and_the_email(plan, ar, en, monkeypatch):
    from app.platform.notifications.emails import reminder_email

    end = clock.day_start(clock.today() + timedelta(days=1)) + timedelta(minutes=30)
    env = await _env()
    await _ends(env, datetime.now(UTC) - end, plan)
    monkeypatch.setattr(clock, "now", lambda: end - timedelta(minutes=45))  # 23:45 in Cairo, the date before
    async with _client() as c:
        h = env["h"]["manager"]
        assert (await c.get("/billing/access", headers=h)).json()["days_left"] == 1
        plans_page = (await c.get("/billing/subscription", headers=h)).json()
        assert plans_page["trial_remaining_days" if plan == "trial" else "days_left_paid"] == 1
        assert (await c.post("/notifications/generate-system-alerts", headers=h)).status_code == 200
        [bell] = [n for n in (await c.get("/notifications", headers=h)).json()["items"] if "ends" in (n["data"] or {})]
        assert (bell["title"], bell["title_en"]) == (ar, en)
    subject, html, _ = reminder_email("trial_ending" if plan == "trial" else "paid_ending", "منى", "محل النور", clock.days_left(end), "https://x")
    assert subject == f"{ar}: محل النور" and ar in html


async def test_the_bell_tells_those_who_run_it_at_7_3_and_1_days_and_not_the_cashier():
    env = await _env()
    owner = env["manager"]
    account = uuid.uuid4()
    await _sql(env, "INSERT INTO owner_accounts (id, login, full_name, password_hash) VALUES (:i, :l, 'م', 'x')", i=account, l=f"own-{account.hex[:8]}")
    await _sql(env, "UPDATE users SET owner_account_id = :a WHERE id = :u", a=account, u=owner)

    async def told() -> list:
        return [(r.user_id, r.step) for r in await _sql(
            env, "SELECT user_id, data_json->>'step' AS step FROM notifications WHERE tenant_id = :t AND type = 'billing_alert' "
                 "AND data_json ? 'ends' ORDER BY created_at", t=env["tid"])]

    async with _client() as c:
        async def open_the_bell(who):
            assert (await c.post("/notifications/generate-system-alerts", headers=env["h"][who])).status_code == 200

        end = datetime.now(UTC) + timedelta(days=30)
        for left, steps in ((9, []), (7, ["7"]), (5, ["7"]), (3, ["7", "3"]), (1, ["7", "3", "1"])):
            # The clock moves by moving the end; the day it names stays the same one.
            await _sql(env, "UPDATE tenants SET plan = 'pro', trial_ends_at = NULL, paid_until = :e WHERE id = :t", e=datetime.now(UTC) + timedelta(days=left), t=env["tid"])
            await _sql(env, "UPDATE notifications SET data_json = jsonb_set(data_json::jsonb, '{ends}', to_jsonb(CAST(:d AS text))) "
                            "WHERE tenant_id = :t AND data_json::jsonb ? 'ends'", d=(clock.today() + timedelta(days=left)).isoformat(), t=env["tid"])
            await asyncio.gather(open_the_bell("cashier"), open_the_bell("manager"), open_the_bell("cashier"))
            assert await told() == [(owner, s) for s in steps], left
        assert end
        mine = (await c.get("/notifications", headers=env["h"]["cashier"])).json()
        assert "ينتهي الاشتراك" not in str(mine)
