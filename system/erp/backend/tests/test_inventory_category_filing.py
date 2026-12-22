"""Inventory filing (v145): a product is filed under a category, and optionally refined by one of
that category's subcategories.

Two things this locks down, both found by the rebuild proof run on a fresh workspace:

- the parent/child relation (INV-9): a subcategory created through the API is a child of the
  category it was created under. It is not another top-level category, the category count does not
  move, and the same name at the top level is refused - the run read a child named like its parent
  as a duplicate category.
- the product-category assignment: a product filed under a plain category - a catalogue with no
  subcategories at all, which is the shape a fresh workspace starts with - saves, reads back, and
  is found by the catalogue's category filter. That is the case that left thirteen products
  uncategorised: the product form's picker only ever offered subcategories, so a workspace with
  six plain categories had nothing to pick.
"""
import asyncio
import json
import os
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.activities.general.modules.inventory.models.product import Category, Subcategory
from app.db.base import AsyncSessionLocal
from app.models.registry import load_all_models
from app.platform.auth.models.user import User
from app.platform.auth.security import create_access_token, hash_password
from app.platform.permissions.access import assign_roles
from app.platform.permissions.roles import standard_permissions
from app.platform.tenancy.context import bind_tenant, current_tenant_id, install_tenancy_events
from app.platform.tenancy.models import Tenant
from main import app

load_all_models()
install_tenancy_events()

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

MODULES = ["sales", "pos", "shifts", "inventory", "operations", "finance", "contacts", "purchases"]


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
    """Leave the database as we found it, before any later file runs: these workspaces exist only
    for these tests, and a product left behind is a product another suite's scan can count."""
    yield
    if CREATED:
        asyncio.run(_delete_tenants(list(CREATED)))
        CREATED.clear()


async def _env() -> dict:
    """A workspace with a manager, two plain categories (no subcategories, the fresh shape) and one
    subcategory under the first."""
    t = uuid.uuid4()
    CREATED.append(t)
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        s.add(Tenant(id=t, name=f"F {t.hex[:6]}", slug=f"filing-{t.hex[:8]}", status="active",
                     active_modules=MODULES))
        await s.flush()
        monitors = Category(id=uuid.uuid4(), tenant_id=t, name="شاشات")
        laptops = Category(id=uuid.uuid4(), tenant_id=t, name="لابتوبات")
        sub = Subcategory(id=uuid.uuid4(), tenant_id=t, category_id=monitors.id, name="شاشات مكتبية")
        manager = User(id=uuid.uuid4(), tenant_id=t, username=f"mgr_{t.hex[:8]}", full_name="manager",
                       role="manager", password_hash=hash_password("Pass123!"), is_manager=True,
                       permissions=standard_permissions("manager"), is_active=True)
        s.add_all([monitors, laptops, sub, manager])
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
    return {
        "tenant_id": t,
        "monitors": monitors.id,
        "laptops": laptops.id,
        "sub": sub.id,
        "h": {"Authorization": "Bearer " + create_access_token(
            {"sub": str(manager.id), "role": manager.role, "username": manager.username, "tid": str(t)})},
    }


def _client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _sql(env, sql: str, **params):
    current_tenant_id.set(env["tenant_id"])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        r = await s.execute(text(sql), params)
        value = r.scalar() if r.returns_rows else None
        await s.commit()
        return value


def _product_body(env, **kw):
    return {"category_id": str(env["monitors"]), "name": "شاشة جديدة", "retail_price": "500",
            "cost_price": "400", **kw}


# ── the parent/child relation ────────────────────────────────────────────────────────────────────

async def test_a_subcategory_is_a_child_of_the_category_it_was_created_under():
    env = await _env()
    h = env["h"]
    before = await _sql(env, "SELECT COUNT(*) FROM categories")
    async with _client() as c:
        r = await c.post("/subcategories", json={"category_id": str(env["monitors"]), "name": "شاشات 27"},
                         headers=h)
        assert r.status_code == 200, r.text
        child = r.json()
        assert child["category_id"] == str(env["monitors"])

        # It is a child, not another top-level category: the categories did not grow.
        assert await _sql(env, "SELECT COUNT(*) FROM categories") == before
        assert await _sql(env, "SELECT COUNT(*) FROM categories WHERE name = 'شاشات 27'") == 0

        # The listing is grouped by the parent it belongs to.
        listed = (await c.get(f"/subcategories?category_id={env['monitors']}", headers=h)).json()
        assert child["id"] in [s["id"] for s in listed]
        assert (await c.get(f"/subcategories?category_id={env['laptops']}", headers=h)).json() == []

        # The same name at the top level is refused, so a child can never become a second category.
        r = await c.post("/categories", json={"name": "شاشات"}, headers=h)
        assert r.status_code == 409, r.text


async def test_moving_a_subcategory_moves_it_under_its_new_parent():
    env = await _env()
    h = env["h"]
    async with _client() as c:
        r = await c.put(f"/subcategories/{env['sub']}",
                        json={"category_id": str(env["laptops"]), "name": "شاشات مكتبية"}, headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["category_id"] == str(env["laptops"])


# ── the product-category assignment ──────────────────────────────────────────────────────────────

async def test_a_product_files_under_a_plain_category():
    env = await _env()
    h = env["h"]
    async with _client() as c:
        r = await c.post("/products", json=_product_body(env), headers=h)
        assert r.status_code == 200, r.text
        product = r.json()
        assert product["category_id"] == str(env["monitors"])
        assert product["subcategory_id"] is None

        got = (await c.get(f"/products/{product['id']}", headers=h)).json()
        assert got["category_id"] == str(env["monitors"])

        # The catalogue's category filter finds it, which is what fills a storefront category page.
        page = (await c.get(f"/products?category_id={env['monitors']}", headers=h)).json()
        assert product["id"] in [p["id"] for p in page["items"]]
        other = (await c.get(f"/products?category_id={env['laptops']}", headers=h)).json()
        assert product["id"] not in [p["id"] for p in other["items"]]


async def test_a_subcategory_decides_the_category_it_is_filed_under():
    env = await _env()
    h = env["h"]
    async with _client() as c:
        # A category sent next to a subcategory of another category cannot win: the pair is always
        # the subcategory's own category.
        r = await c.post("/products", json=_product_body(env, subcategory_id=str(env["sub"]),
                                                         category_id=str(env["laptops"])), headers=h)
        assert r.status_code == 200, r.text
        product = r.json()
        assert product["subcategory_id"] == str(env["sub"])
        assert product["category_id"] == str(env["monitors"])


async def test_refiling_a_product_drops_a_subcategory_that_no_longer_belongs():
    env = await _env()
    h = env["h"]
    async with _client() as c:
        product = (await c.post("/products", json=_product_body(env, subcategory_id=str(env["sub"])),
                                headers=h)).json()
        r = await c.put(f"/products/{product['id']}", json={"category_id": str(env["laptops"])}, headers=h)
        assert r.status_code == 200, r.text
        moved = r.json()
        assert moved["category_id"] == str(env["laptops"])
        assert moved["subcategory_id"] is None


async def test_unfiling_a_product_clears_both_levels():
    env = await _env()
    h = env["h"]
    async with _client() as c:
        product = (await c.post("/products", json=_product_body(env, subcategory_id=str(env["sub"])),
                                headers=h)).json()
        r = await c.put(f"/products/{product['id']}", json={"clear_category": True}, headers=h)
        assert r.status_code == 200, r.text
        cleared = r.json()
        assert cleared["category_id"] is None
        assert cleared["subcategory_id"] is None


async def test_an_unknown_category_is_a_not_found():
    env = await _env()
    async with _client() as c:
        r = await c.post("/products", json=_product_body(env, category_id=str(uuid.uuid4())), headers=env["h"])
        assert r.status_code == 404, r.text


async def test_a_category_holding_an_active_product_cannot_be_deleted():
    env = await _env()
    h = env["h"]
    async with _client() as c:
        await c.post("/products", json=_product_body(env), headers=h)
        r = await c.delete(f"/categories/{env['monitors']}", headers=h)
        assert r.status_code in (400, 409), r.text


# ── the storefront read is keyed on the product's category ───────────────────────────────────────

async def test_the_filed_row_carries_the_category_itself():
    """The category is a column on the product, not something only its subcategory knows: that is
    what lets a category page and the catalogue filter read a plain-category catalogue."""
    env = await _env()
    h = env["h"]
    async with _client() as c:
        plain = (await c.post("/products", json=_product_body(env), headers=h)).json()
        refined = (await c.post("/products", json=_product_body(env, subcategory_id=str(env["sub"]),
                                                               name="شاشة 27 بوصة"), headers=h)).json()
    assert await _sql(env, "SELECT category_id FROM products WHERE id = :p", p=plain["id"]) == env["monitors"]
    assert await _sql(env, "SELECT subcategory_id FROM products WHERE id = :p", p=plain["id"]) is None
    # A product under a child carries the parent category too, so the parent's page lists it.
    assert await _sql(env, "SELECT category_id FROM products WHERE id = :p", p=refined["id"]) == env["monitors"]
    assert await _sql(env, "SELECT subcategory_id FROM products WHERE id = :p", p=refined["id"]) == env["sub"]
