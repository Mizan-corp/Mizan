"""A shared notification (no user_id: the whole workspace sees it) is read and removed per user.

Its read flag lived on the shared row, so one user's "read", "read all" or delete changed it for
everyone. Each user's state of a shared notification is now their own row in
notification_user_states (read, hidden). Removing a shared notification for everyone needs
`settings`, the permission that sends notifications by hand. A user's own notifications behave as
before.
"""
import os

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from main import app
from app.db.base import AsyncSessionLocal
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from tests.test_route_security_sweep import _user, _workspace

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _send(c: AsyncClient, admin: dict, title: str, to: dict | None = None) -> str:
    """A notification sent by hand: to everyone, or to the user `to` signs in as."""
    body = {"title": title, "body": "نص"}
    if to is not None:
        body["user_id"] = (await c.get("/auth/me", headers=to)).json()["id"]
    r = await c.post("/notifications/create", headers=admin, json=body)
    assert r.status_code == 200, r.text
    return r.json()["id"]


async def _view(c: AsyncClient, who: dict) -> tuple[dict, dict]:
    """(the list's counts, {id: item}) as `who` sees them."""
    r = await c.get("/notifications", headers=who)
    assert r.status_code == 200, r.text
    data = r.json()
    return {"unread": data["unread_count"], "total": data["total_count"]}, {n["id"]: n for n in data["items"]}


async def _three() -> tuple[dict, dict, dict]:
    tid = await _workspace()
    return await _user(tid, "admin"), await _user(tid, "cashier"), await _user(tid, "cashier")


async def test_reading_a_shared_notification_marks_it_read_for_that_user_only():
    admin, ali, mona = await _three()
    async with _client() as c:
        shared = await _send(c, admin, "للجميع")
        assert (await c.post(f"/notifications/{shared}/read", headers=ali)).status_code == 200

        counts, items = await _view(c, ali)
        assert items[shared]["is_read"] is True and items[shared]["read_at"]
        assert counts["unread"] == 0
        for other in (mona, admin):
            counts, items = await _view(c, other)
            assert items[shared]["is_read"] is False and items[shared]["read_at"] is None
            assert counts["unread"] == 1
        # unread_only follows the same per-user answer.
        r = await c.get("/notifications", headers=ali, params={"unread_only": True})
        assert shared not in {n["id"] for n in r.json()["items"]}
        r = await c.get("/notifications", headers=mona, params={"unread_only": True})
        assert shared in {n["id"] for n in r.json()["items"]}


async def test_read_all_marks_shared_notifications_for_that_user_only():
    admin, ali, mona = await _three()
    async with _client() as c:
        await _send(c, admin, "أول")
        await _send(c, admin, "ثان")
        await _send(c, admin, "لعلي وحده", to=ali)
        r = await c.post("/notifications/read-all", headers=ali)
        assert r.status_code == 200 and r.json()["marked_count"] == 3
        assert (await _view(c, ali))[0]["unread"] == 0
        assert (await _view(c, mona))[0] == {"unread": 2, "total": 2}
        assert (await c.post("/notifications/read-all", headers=ali)).json()["marked_count"] == 0


async def test_deleting_a_shared_notification_hides_it_for_that_user_only():
    admin, ali, mona = await _three()
    async with _client() as c:
        shared = await _send(c, admin, "للجميع")
        assert (await c.delete(f"/notifications/{shared}", headers=ali)).status_code == 200

        counts, items = await _view(c, ali)
        assert shared not in items and counts == {"unread": 0, "total": 0}
        assert (await c.delete(f"/notifications/{shared}", headers=ali)).status_code == 404
        assert (await c.post(f"/notifications/{shared}/read", headers=ali)).status_code == 404
        r = await c.get("/notifications", headers=ali, params={"unread_only": True})
        assert r.json()["items"] == []

        counts, items = await _view(c, mona)
        assert shared in items and counts == {"unread": 1, "total": 1}


async def test_removing_a_shared_notification_for_everyone_needs_settings():
    """`settings` is what sends notifications by hand: admin and manager among the standard roles,
    or a workspace role granted it."""
    admin, ali, mona = await _three()
    async with _client() as c:
        shared = await _send(c, admin, "للجميع")
        assert (await c.delete(f"/notifications/{shared}/everyone", headers=ali)).status_code == 403
        assert shared in (await _view(c, mona))[1]

        assert (await c.delete(f"/notifications/{shared}/everyone", headers=admin)).status_code == 200
        for who in (admin, ali, mona):
            assert shared not in (await _view(c, who))[1]
        assert (await c.delete(f"/notifications/{shared}/everyone", headers=admin)).status_code == 404

        # One's own notification is not a shared one: its owner deletes it.
        own = await _send(c, admin, "لمنى وحدها", to=mona)
        assert (await c.delete(f"/notifications/{own}/everyone", headers=admin)).status_code == 404
        assert own in (await _view(c, mona))[1]


async def test_a_role_holding_settings_alone_removes_a_shared_notification_for_everyone():
    tid = await _workspace()
    admin, clerk, ali = await _user(tid, "admin"), await _user(tid, "cashier", ["settings"]), await _user(tid, "cashier")
    async with _client() as c:
        shared = await _send(c, admin, "للجميع")
        assert (await c.post(f"/notifications/{shared}/read", headers=ali)).status_code == 200
        assert (await c.delete(f"/notifications/{shared}/everyone", headers=clerk)).status_code == 200
        assert shared not in (await _view(c, ali))[1]


async def test_ones_own_notifications_behave_as_before():
    admin, ali, mona = await _three()
    async with _client() as c:
        own = await _send(c, admin, "لعلي وحده", to=ali)
        assert own not in (await _view(c, mona))[1]
        assert (await c.post(f"/notifications/{own}/read", headers=mona)).status_code == 404
        assert (await c.delete(f"/notifications/{own}", headers=mona)).status_code == 404

        assert (await c.post(f"/notifications/{own}/read", headers=ali)).status_code == 200
        counts, items = await _view(c, ali)
        assert items[own]["is_read"] is True and counts["unread"] == 0
        assert (await c.delete(f"/notifications/{own}", headers=ali)).status_code == 200
        assert own not in (await _view(c, ali))[1]
    async with AsyncSessionLocal() as s:
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        assert await s.scalar(text("SELECT count(*) FROM notifications WHERE id = :i"), {"i": own}) == 0


async def test_a_users_notification_state_is_row_level_secured():
    """notification_user_states is a workspace table: RLS forced, and a bound workspace sees only
    its own rows."""
    tids = []
    async with _client() as c:
        for _ in range(2):
            tid = await _workspace()
            admin, ali = await _user(tid, "admin"), await _user(tid, "cashier")
            shared = await _send(c, admin, "للجميع")
            assert (await c.post(f"/notifications/{shared}/read", headers=ali)).status_code == 200
            tids.append(tid)
    async with AsyncSessionLocal() as s:
        forced = await s.scalar(text("""SELECT relrowsecurity AND relforcerowsecurity FROM pg_class
                                        WHERE relname = 'notification_user_states'"""))
        policies = await s.scalar(text("SELECT count(*) FROM pg_policies WHERE tablename = 'notification_user_states'"))
        assert forced is True and policies == 1
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, tids[0])
        seen = set((await s.execute(text("SELECT DISTINCT tenant_id FROM notification_user_states"))).scalars())
        assert seen == {tids[0]}
    current_tenant_id.set(None)
