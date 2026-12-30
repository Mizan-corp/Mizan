"""Website permissions by area (ERP-GAPS G6, PLAN E1-02).

One `site.manage` used to gate publishing, orders, delivery, customers with their sign-in codes,
repair tracking and messages, so a counter clerk who moves orders could also publish the site and
read sign-in codes. It is now five:

- `site.design`: pages, the Studio (both modes), media, the look, menus, what the site shows, publishing;
- `site.orders`: website orders and repair tracking;
- `site.customers`: the site's customers and their pending sign-in codes;
- `site.messages`: what visitors send through the site's forms;
- `site.settings`: delivery (later payments and analytics ids).

Migration v159 gives every role that held `site.manage` all five, so nobody loses access.
"""
import json
import os
import uuid

import pytest
from sqlalchemy import text

from app.activities.general.modules.inventory.models.product import Product
from app.activities.general.modules.inventory.models.warehouse import Warehouse
from app.activities.general.modules.storefront.models import StorefrontOrder, StorefrontOrderItem
from app.db.base import AsyncSessionLocal
from app.models.registry import load_all_models
from app.platform.auth.models.user import User, user_warehouses
from app.platform.auth.security import hash_password
from app.platform.permissions.roles import SITE_AREAS, standard_permissions
from app.platform.settings.models import StoreSetting
from app.platform.tenancy.context import bind_tenant, current_tenant_id, install_tenancy_events
from app.platform.tenancy.models import Tenant
from tests.conftest import give_roles
from tests.test_reporting import _auth, _client

load_all_models()
install_tenancy_events()

AREAS = ("site.design", "site.orders", "site.customers", "site.messages", "site.settings")

needs_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


def test_the_site_module_declares_the_five_areas_and_no_site_manage():
    from app.framework.loader import manifest_index

    site = {p["id"]: p for p in manifest_index()["site"]["permissions"]}
    assert tuple(site) == AREAS == SITE_AREAS
    assert all(p["name"] and p["name_en"] for p in site.values())
    every = {p["id"] if isinstance(p, dict) else p for m in manifest_index().values() for p in m.get("permissions", [])}
    assert "site.manage" not in every


def _route_perms() -> dict[tuple[str, str], set[str]]:
    """Every authenticated /site route and the permissions its require_perm guards accept."""
    from fastapi.routing import APIRoute

    from main import app

    def perms_of(dependant) -> list[set[str]]:
        found = []
        for d in dependant.dependencies:
            call = d.call
            if getattr(call, "__qualname__", "").startswith("require_perm."):
                found.append(set(call.__closure__[0].cell_contents))
            found += perms_of(d)
        return found

    out = {}
    for r in app.routes:
        if isinstance(r, APIRoute) and r.path.startswith("/site/"):
            for method in r.methods:
                guards = [g for g in perms_of(r.dependant) if g & set(AREAS) or "site.manage" in g]
                if guards:
                    out[(method, r.path)] = set().union(*[g & set(AREAS) | (g & {"site.manage"}) for g in guards])
    return out


def test_every_site_route_is_guarded_by_its_own_area():
    routes = _route_perms()
    assert routes, "no /site routes found"
    assert not [k for k, v in routes.items() if "site.manage" in v]

    def area(path: str) -> str:
        if path.startswith("/site/orders"):
            return "site.orders"
        if path.startswith("/site/customers"):
            return "site.customers"
        if path.startswith("/site/forms"):
            return "site.messages"
        if path.startswith("/site/delivery"):
            return "site.settings"
        return "site.design"

    # /site/maintenance is the repairs module's (its paths before v169), on its own permissions.
    by_kind = ("/site/simple/today", "/site/simple/today/seen", "/site/waiting", "/site/closed")
    wrong = {f"{m} {p}": sorted(v) for (m, p), v in routes.items() if p not in by_kind and not p.startswith("/site/maintenance") and v != {area(p)}}
    assert not wrong, wrong
    # «النهارده في موقعك» shows each kind to whoever may see it (Help Desk requests on helpdesk:view).
    assert routes[("GET", "/site/simple/today")] == {"site.orders", "site.messages"}
    # So does the menu's count.
    assert routes[("GET", "/site/waiting")] == {"site.orders", "site.messages"}
    # Closing the site is a setting; whoever designs it only sees that it is closed.
    assert routes[("GET", "/site/closed")] == {"site.design", "site.settings"}
    assert routes[("PUT", "/site/closed")] == {"site.settings"}
    # The Website tab's main entry points are all covered.
    for key in [("GET", "/site/orders"), ("POST", "/site/orders/{order_id}/status"), ("GET", "/site/pages"),
                ("POST", "/site/pages/{page_id}/publish"), ("POST", "/site/simple/publish"),
                ("GET", "/site/customers/pending-codes"), ("GET", "/site/forms/submissions"),
                ("GET", "/site/delivery")]:
        assert key in routes, key


def test_a_user_who_held_site_manage_before_roles_keeps_every_area():
    from app.platform.permissions.migrate import access_before

    assert set(AREAS) <= set(access_before("cashier", ["site.manage", "sales"], False))
    assert "site.manage" not in access_before("cashier", ["site.manage"], False)
    assert set(AREAS) <= set(standard_permissions("admin"))


async def _shop() -> dict:
    """A shop with a warehouse the website takes stock from, an admin, and one clerk per area."""
    t = uuid.uuid4()
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        s.add(Tenant(id=t, name=f"Shop {t.hex[:6]}", slug=f"shop-{t.hex[:8]}", status="active",
                     active_modules=["inventory", "website", "sales"]))
        await s.flush()
        users = {"admin": User(id=uuid.uuid4(), tenant_id=t, username=f"adm_{t.hex[:8]}", full_name="Admin",
                               role="admin", password_hash=hash_password("Pass12345!"),
                               permissions=standard_permissions("admin"), is_active=True)}
        for perm in AREAS:
            name = perm.split(".")[1]
            users[name] = User(id=uuid.uuid4(), tenant_id=t, username=f"{name[:4]}_{t.hex[:8]}", full_name=name,
                               role="cashier", password_hash=hash_password("Pass12345!"), permissions=[perm],
                               is_active=True)
        wid = uuid.uuid4()
        mouse = Product(id=uuid.uuid4(), tenant_id=t, name="ماوس", code=f"M-{t.hex[:6]}", retail_price=265,
                        cost_price=200, stock_status="untracked", is_active=True)
        s.add_all([*users.values(), mouse, Warehouse(id=wid, tenant_id=t, code="A", name="المحل", is_active=True),
                   StoreSetting(tenant_id=t, key="site.simple_studio", value=json.dumps({"enabled": True}))])
        await s.flush()
        await s.execute(user_warehouses.insert().values(user_id=users["orders"].id, warehouse_id=wid))
        await give_roles(s)
        await s.commit()
    current_tenant_id.set(t)
    return {"tenant_id": t, "warehouse": wid, "mouse": mouse.id, **{k: u.id for k, u in users.items()}}


async def _order(env: dict) -> uuid.UUID:
    oid = uuid.uuid4()
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        s.add(StorefrontOrder(
            id=oid, tenant_id=env["tenant_id"], order_number=f"ORD-{oid.hex[:6]}", customer_name="زائر",
            customer_phone="01012345678", delivery_type="delivery", delivery_address="السويس",
            subtotal=265, total_amount=265, status="pending", payment_method="cod", payment_status="unpaid",
            items=[StorefrontOrderItem(product_id=env["mouse"], product_name="ماوس", unit_price=265,
                                       quantity=1, total_price=265)]))
        await s.commit()
    return oid


@needs_db
async def test_a_role_with_only_site_orders_moves_orders_but_cannot_publish_or_read_codes():
    env = await _shop()
    t = env["tenant_id"]
    admin, clerk = _auth(env["admin"], t), _auth(env["orders"], t)
    oid = await _order(env)
    page = uuid.uuid4()
    async with _client() as c:
        r = await c.post("/site/orders/stock-warehouse", json={"warehouse_id": str(env["warehouse"])}, headers=admin)
        assert r.status_code == 200, r.text

        # Sees and moves orders; repair tickets are the repairs module's.
        r = await c.get("/site/orders", headers=clerk)
        assert r.status_code == 200 and str(oid) in r.text
        r = await c.post(f"/site/orders/{oid}/status", json={"status": "confirmed"}, headers=clerk)
        assert r.status_code == 200, r.text
        for path in ("/repairs/tickets", "/site/maintenance"):
            assert (await c.get(path, headers=clerk)).status_code == 403, path

        # No «انشر»: neither the Simple Studio nor a page publishes for them, and the Studio's
        # front door does not open.
        for method, path in [("POST", "/site/simple/publish"), ("GET", "/site/simple/publish"),
                             ("GET", "/site/simple/state"), ("POST", f"/site/pages/{page}/publish"),
                             ("GET", "/site/pages"), ("PUT", "/site/settings"), ("GET", "/site/media")]:
            r = await c.request(method, path, json={} if method != "GET" else None, headers=clerk)
            assert r.status_code == 403, (method, path, r.status_code)

        # No sign-in codes, customers, messages or delivery settings.
        for path in ("/site/customers/pending-codes", "/site/customers", "/site/forms/submissions", "/site/delivery"):
            assert (await c.get(path, headers=clerk)).status_code == 403, path

        # «النهارده في موقعك» shows them the orders, not the messages or the repair tracking.
        r = await c.get("/site/simple/today", headers=clerk)
        assert r.status_code == 200, r.text
        sections = r.json()["sections"]
        assert sections["orders"]["allowed"] and sections["tracking"] == {"allowed": False}
        assert sections["messages"] == {"allowed": False}
        assert r.json()["suggestions"] == []


@needs_db
async def test_each_area_opens_its_own_screens_only():
    env = await _shop()
    t = env["tenant_id"]
    page = uuid.uuid4()
    own = {
        "design": [("GET", "/site/pages"), ("GET", "/site/settings"), ("GET", "/site/media"),
                   ("GET", "/site/simple/state"), ("GET", "/site/simple/publish")],
        "customers": [("GET", "/site/customers"), ("GET", "/site/customers/pending-codes")],
        "messages": [("GET", "/site/forms/submissions")],
        "settings": [("GET", "/site/delivery")],
        "orders": [("GET", "/site/orders")],
    }
    async with _client() as c:
        for who, paths in own.items():
            h = _auth(env[who], t)
            for method, path in paths:
                r = await c.request(method, path, headers=h)
                assert r.status_code == 200, (who, path, r.status_code, r.text[:200])
            for other, theirs in own.items():
                if other != who:
                    for method, path in theirs:
                        assert (await c.request(method, path, headers=h)).status_code == 403, (who, path)
        # Only design publishes a page (404: the page does not exist, but the permission passed).
        assert (await c.post(f"/site/pages/{page}/publish", headers=_auth(env["design"], t))).status_code == 404
        # The admin holds all five.
        admin = _auth(env["admin"], t)
        for paths in own.values():
            for method, path in paths:
                assert (await c.request(method, path, headers=admin)).status_code == 200, path


@needs_db
async def test_migration_gives_roles_that_held_site_manage_all_five_areas():
    from app.db.migrations import MIGRATIONS, split_statements

    sql = dict(MIGRATIONS)["v159_site_permissions"]
    env = await _shop()
    t = env["tenant_id"]
    role, plain, legacy_user = uuid.uuid4(), uuid.uuid4(), env["orders"]
    async with AsyncSessionLocal() as s:
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        await s.execute(text(
            "INSERT INTO sys_roles (id, tenant_id, code, name, name_en, is_system, is_clinical, grants) VALUES"
            " (:r, :t, :c1, 'موقع', 'site', false, false, '[\"sales\", \"site.manage\"]'::jsonb),"
            " (:p, :t, :c2, 'بيع', 'sales', false, false, '[\"sales\"]'::jsonb)"),
            {"r": role, "p": plain, "t": t, "c1": f"site-{role.hex[:8]}", "c2": f"sales-{plain.hex[:8]}"})
        await s.execute(text("UPDATE users SET permissions = '[\"site.manage\"]'::jsonb WHERE id = :u"),
                        {"u": legacy_user})
        for stmt in split_statements(sql):
            await s.execute(text(stmt))
        grants = dict((await s.execute(text("SELECT id, grants FROM sys_roles WHERE id IN (:r, :p)"),
                                       {"r": role, "p": plain})).all())
        legacy = await s.scalar(text("SELECT permissions FROM users WHERE id = :u"), {"u": legacy_user})
        # Twice is the same as once.
        for stmt in split_statements(sql):
            await s.execute(text(stmt))
        again = await s.scalar(text("SELECT grants FROM sys_roles WHERE id = :r"), {"r": role})
        await s.rollback()
    assert grants[role] == sorted(["sales", *AREAS]) == again
    assert grants[plain] == ["sales"]
    assert sorted(legacy) == sorted(AREAS)
