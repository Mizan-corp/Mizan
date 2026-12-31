"""The repairs module (its own since v169): a shop needs no website; its permissions and paths; the
paths and the table name from before it, which the previous release still uses during a deploy or
after a rollback, as the application's database role; and what v169 turns on, and for whom.
Runs on a real, migrated Postgres (DATABASE_URL)."""
import json
import os
import uuid

import pytest
from sqlalchemy import delete, text

import main  # noqa: F401  (every model and route)
from app.db.migrations import MIGRATIONS

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")
TICKET = {"customer_name": "منى", "customer_phone": "01012345678", "device_label": "لابتوب Dell", "fault": "مش بيفتح"}
BYPASS = "SELECT set_config('app.bypass', 'on', true)"
V169 = dict(MIGRATIONS)["v169_repairs_module"]


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    from app.platform.tenancy.context import current_tenant_id

    await engine.dispose()
    current_tenant_id.set(None)
    yield
    current_tenant_id.set(None)
    await engine.dispose()


@pytest.fixture
async def shops():
    """Make a workspace with one user per permission list; dropped afterwards."""
    from app.db.base import AsyncSessionLocal
    from app.platform.auth.models.user import User
    from app.platform.auth.security import create_access_token, hash_password
    from app.platform.permissions.access import set_access
    from app.platform.tenancy.context import bind_tenant, current_tenant_id
    from app.platform.tenancy.models import Tenant

    made = []

    async def make(modules, **people):
        t = uuid.uuid4()
        made.append(t)
        current_tenant_id.set(None)
        async with AsyncSessionLocal() as s:
            s.add(Tenant(id=t, name="Repairs", slug=f"rep-{t.hex[:8]}", status="active", active_modules=modules))
            await s.flush()
            await bind_tenant(s, t)
            headers = {}
            for name, perms in people.items():
                u = User(id=uuid.uuid4(), tenant_id=t, username=f"{name}_{t.hex[:8]}", full_name=name, role="cashier",
                         password_hash=hash_password("Pass12345!"), permissions=perms, is_active=True)
                s.add(u)
                await s.flush()
                await set_access(s, u, "cashier", perms)
                headers[name] = {"Authorization": "Bearer " + create_access_token(
                    {"sub": str(u.id), "role": u.role, "username": u.username, "tid": str(t)})}
            await s.commit()
        current_tenant_id.set(None)
        return t, headers

    yield make
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        await s.execute(text(BYPASS))
        await s.execute(text("DELETE FROM record_stage_events WHERE tenant_id = ANY(:t)"), {"t": made})
        await s.execute(delete(Tenant).where(Tenant.id.in_(made)))
        await s.commit()


def _client():
    from httpx import ASGITransport, AsyncClient

    return AsyncClient(transport=ASGITransport(app=main.app), base_url="http://test")


async def test_a_shop_with_no_website_books_and_moves_tickets(shops):
    _, h = await shops(["core", "repairs"], desk=["repairs:view", "repairs:manage"], viewer=["repairs:view"], seller=["sales"])
    async with _client() as c:
        r = await c.post("/repairs/tickets", json=TICKET, headers=h["desk"])
        assert r.status_code == 200, r.text
        ticket = r.json()["item"]
        path = f"/repairs/tickets/{ticket['id']}"
        assert ticket["tracking_code"].startswith("MNT-") and ticket["stage"] == "received"
        moved = await c.post(f"{path}/stage", json={"stage": "diagnosis", "public_note": "بنفحصه"}, headers=h["desk"])
        assert moved.json()["item"]["stage"] == "diagnosis"

        # Reading needs repairs:view; booking and moving need repairs:manage.
        one = (await c.get(path, headers=h["viewer"])).json()
        assert (one["item"]["public_note"], sum(not s["hidden"] for s in one["stages"])) == ("بنفحصه", 8)
        assert [m["to"] for m in (await c.get(f"{path}/history", headers=h["viewer"])).json()["items"]] == ["diagnosis"]
        for who, method, p, body in [("viewer", "POST", "/repairs/tickets", TICKET), ("viewer", "POST", f"{path}/cancel", {}),
                                     ("seller", "GET", "/repairs/tickets", None), ("seller", "GET", path, None)]:
            assert (await c.request(method, p, json=body, headers=h[who])).status_code == 403, (who, method, p)


async def test_managers_and_the_front_desk_take_devices_in_by_default():
    from app.platform.permissions.roles import ROLE_LABELS, standard_permissions

    holds = {r for r in ROLE_LABELS if {"repairs:view", "repairs:manage"} <= set(standard_permissions(r))}
    assert holds == {"admin", "manager", "receptionist", "repairs_desk", "repairs_technician"}


async def test_a_shop_without_the_module_and_another_shop_see_nothing(shops):
    _, a = await shops(["core", "repairs"], desk=["repairs:view", "repairs:manage"])
    _, b = await shops(["core", "repairs"], desk=["repairs:view", "repairs:manage"])
    _, off = await shops(["core", "sales"], desk=["repairs:view", "repairs:manage"])
    async with _client() as c:
        ticket = (await c.post("/repairs/tickets", json=TICKET, headers=a["desk"])).json()["item"]
        assert (await c.get("/repairs/tickets", headers=b["desk"])).json()["items"] == []
        assert (await c.get(f"/repairs/tickets/{ticket['id']}", headers=b["desk"])).status_code == 404
        assert (await c.post(f"/repairs/tickets/{ticket['id']}/cancel", headers=b["desk"])).status_code == 404
        assert (await c.get("/repairs/tickets", headers=off["desk"])).status_code == 403


async def test_the_paths_before_the_module_answer_the_same(shops):
    _, h = await shops(["core", "repairs"], desk=["repairs:view", "repairs:manage"])
    async with _client() as c:
        ticket = (await c.post("/site/maintenance", json=TICKET, headers=h["desk"])).json()["item"]
        old, new = f"/site/maintenance/{ticket['id']}", f"/repairs/tickets/{ticket['id']}"
        assert (await c.post(f"{old}/stage", json={"stage": "repairing"}, headers=h["desk"])).status_code == 200
        assert (await c.get("/site/maintenance", headers=h["desk"])).json() == (await c.get("/repairs/tickets", headers=h["desk"])).json()
        assert (await c.get(f"{old}/history", headers=h["desk"])).json() == (await c.get(f"{new}/history", headers=h["desk"])).json()


async def test_the_previous_release_reads_and_writes_through_the_view_in_its_own_workspace_only(shops):
    """The SQL of the release before v169, as the role the application's requests run as."""
    from app.db.base import engine
    from app.platform.tenancy.context import APP_ROLE

    a, h = await shops(["core", "repairs"], desk=["repairs:view", "repairs:manage"])
    b, _ = await shops(["core", "repairs"])
    insert = text("INSERT INTO site_maintenance_requests (id, tenant_id, tracking_code, customer_name, customer_phone,"
                  " device_label, fault, step, stage, extra) VALUES (:id, :t, :c, 'x', '010', 'd', '', 0, 'received', '{}')"
                  " RETURNING tracking_code")
    async with _client() as c:
        mine = (await c.post("/repairs/tickets", json=TICKET, headers=h["desk"])).json()["item"]
    async with engine.connect() as conn:
        tx = await conn.begin()
        await conn.execute(text(BYPASS))
        await conn.execute(insert, {"id": uuid.uuid4(), "t": b, "c": "MNT-BBBBBBBB"})
        await tx.commit()

        tx = await conn.begin()
        await conn.execute(text(f"SET LOCAL ROLE {APP_ROLE}"))
        await conn.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(a)})
        assert (await conn.execute(text("SELECT tracking_code FROM site_maintenance_requests"))).scalars().all() == [mine["tracking_code"]]
        assert (await conn.execute(insert, {"id": uuid.uuid4(), "t": a, "c": "MNT-AAAAAAAA"})).scalar() == "MNT-AAAAAAAA"
        changed = await conn.execute(text("UPDATE site_maintenance_requests SET stage = 'ready', step = 4, updated_at = now()"
                                          " RETURNING tracking_code"))
        assert set(changed.scalars()) == {mine["tracking_code"], "MNT-AAAAAAAA"}, "its own two, not the other shop's"
        assert (await conn.execute(text("SELECT stage FROM site_maintenance_requests WHERE id = :i FOR UPDATE"),
                                   {"i": uuid.UUID(mine["id"])})).scalar() == "ready"
        await tx.commit()

        tx = await conn.begin()
        await conn.execute(text(f"SET LOCAL ROLE {APP_ROLE}"))
        await conn.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(a)})
        with pytest.raises(Exception, match="row-level security"):
            await conn.execute(insert, {"id": uuid.uuid4(), "t": b, "c": "MNT-CCCCCCCC"})
        await tx.rollback()
    async with _client() as c:  # what the old release wrote is what the new one reads
        items = (await c.get("/repairs/tickets", headers=h["desk"])).json()["items"]
    assert {(i["tracking_code"], i["stage"]) for i in items} == {(mine["tracking_code"], "ready"), ("MNT-AAAAAAAA", "ready")}


async def test_v169_turns_the_module_on_where_repairs_are_used_and_gives_its_permissions_there(shops):
    from app.db.base import engine

    used, _ = await shops(["core", "website"], desk=["site.orders", "sales"], design=["site.design"])
    page, _ = await shops(["core", "website"])
    live, _ = await shops(["core", "website"])
    clothes, _ = await shops(["core", "website"], desk=["site.orders", "sales"])
    async with engine.connect() as conn:
        tx = await conn.begin()
        try:
            await conn.execute(text(BYPASS))
            await conn.execute(text("INSERT INTO repair_tickets (tenant_id, tracking_code, customer_name, customer_phone, device_label)"
                                    " VALUES (:t, 'MNT-DDDDDDDD', 'x', '010', 'd')"), {"t": used})
            await conn.execute(text("INSERT INTO site_pages (id, tenant_id, slug, titles, draft_tree, status) VALUES"
                                    " (gen_random_uuid(), :t, 'track', '{}', CAST(:d AS jsonb), 'draft')"),
                               {"t": page, "d": json.dumps({"type": "page", "children": [{"type": "maintenance_track", "id": "n1"}]})})
            await conn.execute(text("INSERT INTO site_pages (id, tenant_id, slug, titles, published_tree, status) VALUES"
                                    " (gen_random_uuid(), :t, 'track', '{}', CAST(:d AS jsonb), 'published')"),
                               {"t": live, "d": json.dumps({"type": "page", "children": [{"type": "maintenance_track", "id": "n1"}]})})
            for statement in V169[V169.index("UPDATE tenants t SET active_modules"):].split(";\n"):
                if statement.strip():
                    await conn.exec_driver_sql(statement)
            on = dict((await conn.execute(text("SELECT id, active_modules @> '[\"repairs\"]' FROM tenants WHERE id = ANY(:t)"),
                                          {"t": [used, page, live, clothes]})).all())
            assert on == {used: True, page: True, live: True, clothes: False}
            grants = (await conn.execute(text("SELECT tenant_id, grants FROM sys_roles WHERE tenant_id = ANY(:t)"),
                                         {"t": [used, clothes]})).all()
            got = {(t, "site.orders" in g): sorted(set(g) & {"repairs:view", "repairs:manage"}) for t, g in grants}
            assert got == {(used, True): ["repairs:manage", "repairs:view"], (used, False): [], (clothes, True): []}
        finally:
            await tx.rollback()
