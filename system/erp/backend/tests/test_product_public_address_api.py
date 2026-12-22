"""The product's public address (`slug`, «عنوان الصفحة») through the products API, on a real database.

Acceptance run, 22 Dec 2026: the product form had no address field, so every product page was
addressed by the product's Arabic name. This pins the API the form now uses: a typed address is
normalized and stored, refused when it has no letter or digit or when another product answers on
it (its own address or its name's), checked live by GET /products/public-address, and never moved
by a rename. Clearing it puts the product back on its name's address.
"""
import asyncio
import json
import os
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.db.base import AsyncSessionLocal
from app.models.registry import load_all_models
from app.platform.auth.models.user import User
from app.platform.auth.security import create_access_token, hash_password
from app.platform.permissions.access import assign_roles
from app.platform.permissions.roles import standard_permissions
from app.platform.tenancy.context import current_tenant_id, install_tenancy_events
from app.platform.tenancy.models import Tenant
from main import app

load_all_models()
install_tenancy_events()

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

CREATED: list[uuid.UUID] = []


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine

    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


async def _delete_tenants(ids: list[uuid.UUID]) -> None:
    from app.db.base import engine

    await engine.dispose()
    async with engine.begin() as conn:
        await conn.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        await conn.execute(text("DELETE FROM tenants WHERE id = ANY(:ids)"), {"ids": ids})
    await engine.dispose()


@pytest.fixture(scope="module", autouse=True)
def remove_this_module_workspaces():
    yield
    if CREATED:
        asyncio.run(_delete_tenants(list(CREATED)))
        CREATED.clear()


async def _env() -> dict:
    t = uuid.uuid4()
    CREATED.append(t)
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        s.add(Tenant(id=t, name=f"A {t.hex[:6]}", slug=f"address-{t.hex[:8]}", status="active",
                     active_modules=["inventory", "sales", "pos", "purchases", "contacts", "finance"]))
        await s.flush()
        manager = User(id=uuid.uuid4(), tenant_id=t, username=f"mgr_{t.hex[:8]}", full_name="manager",
                       role="manager", password_hash=hash_password("Pass123!"), is_manager=True,
                       permissions=standard_permissions("manager"), is_active=True)
        s.add(manager)
        await s.flush()
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        rid = uuid.uuid4()
        await s.execute(text(
            "INSERT INTO sys_roles (id, tenant_id, code, name, name_en, is_system, is_clinical, grants) "
            "VALUES (:id, :t, :c, :c, :c, false, false, CAST(:g AS jsonb))"),
            {"id": rid, "t": t, "c": f"manager-{rid.hex[:8]}", "g": json.dumps(standard_permissions("manager"))})
        await assign_roles(s, manager, [rid])
        await s.commit()
    current_tenant_id.set(t)
    return {"Authorization": "Bearer " + create_access_token(
        {"sub": str(manager.id), "role": manager.role, "username": manager.username, "tid": str(t)})}


def _client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_the_address_is_normalized_checked_and_kept_through_a_rename():
    h = await _env()
    async with _client() as c:
        r = await c.post("/products", json={"name": "ماوس لوجيتك B100 سلك", "retail_price": "265",
                                            "slug": "  Logitech B100 Wired "}, headers=h)
        assert r.status_code == 200, r.text
        mouse = r.json()
        assert mouse["slug"] == "logitech-b100-wired"

        # A rename alone never moves the page.
        r = await c.put(f"/products/{mouse['id']}", json={"name": "ماوس لوجيتك B100"}, headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["slug"] == "logitech-b100-wired"
        # Neither does the form's save, which resends the stored address with the new name.
        r = await c.put(f"/products/{mouse['id']}", json={"name": "ماوس لوجيتك", "slug": "logitech-b100-wired"},
                        headers=h)
        assert r.json()["slug"] == "logitech-b100-wired"

        # A second product cannot take that address.
        r = await c.post("/products", json={"name": "كيبورد", "retail_price": "300", "slug": "Logitech-B100-Wired"},
                         headers=h)
        assert r.status_code == 409, r.text
        assert r.json()["detail"] == "عنوان الصفحة «logitech-b100-wired» مستخدم للصنف «ماوس لوجيتك»"

        # Nor another product's name address: a stored address would win over it and move that page.
        r = await c.post("/products", json={"name": "Keyboard K120", "retail_price": "300"}, headers=h)
        keyboard = r.json()
        assert keyboard["slug"] is None
        r = await c.post("/products", json={"name": "سماعة", "retail_price": "300", "slug": "keyboard k120"},
                         headers=h)
        assert r.status_code == 409, r.text
        assert "«Keyboard K120»" in r.json()["detail"]

        # Typed with nothing addressable left: refused, never silently dropped.
        r = await c.put(f"/products/{keyboard['id']}", json={"slug": "---"}, headers=h)
        assert r.status_code == 422, r.text
        assert "حروفًا أو أرقامًا" in r.json()["detail"]

        # The form's live check says the same before any save.
        q = await c.get("/products/public-address", params={"slug": "Logitech B100 Wired", "product_id": keyboard["id"]},
                        headers=h)
        assert q.status_code == 200, q.text
        assert q.json()["slug"] == "logitech-b100-wired"
        assert "مستخدم للصنف «ماوس لوجيتك»" in q.json()["error"]
        # ...and accepts the product's own address.
        q = await c.get("/products/public-address", params={"slug": "logitech-b100-wired", "product_id": mouse["id"]},
                        headers=h)
        assert q.json()["error"] is None
        # Without an address the hint shows the name's one.
        q = await c.get("/products/public-address", params={"name": "ماوس لوجيتك B100 (سلك)"}, headers=h)
        assert q.json() | {"base": None} == {"base": None, "slug": "ماوس-لوجيتك-b100-سلك", "from_name": True, "error": None}

        # Clearing it puts the product back on its name's address.
        r = await c.put(f"/products/{mouse['id']}", json={"slug": ""}, headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["slug"] is None


async def test_the_live_check_needs_the_inventory_permission():
    await _env()
    async with _client() as c:
        r = await c.get("/products/public-address", params={"slug": "x"})
        assert r.status_code == 401
