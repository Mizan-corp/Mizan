"""A new shop starts empty and can sell from its first minute; sample data only when asked for,
and never more branches than the plan allows."""
import os
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.db.base import AsyncSessionLocal
from app.models.registry import load_all_models
from app.platform.auth.security import create_access_token, hash_password
from app.platform.tenancy.context import current_tenant_id, install_tenancy_events
from app.platform.tenancy.service import create_workspace
from main import app

load_all_models()
install_tenancy_events()

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

SAMPLED = ("products", "categories", "customers", "suppliers", "sales", "sale_items", "stock_balances", "payment_wallets")


@pytest.fixture(autouse=True)
async def made():
    from app.db.base import engine

    await engine.dispose()
    current_tenant_id.set(None)
    ids: list = []
    yield ids
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        await db.execute(text("DELETE FROM tenants WHERE id = ANY(:i)"), {"i": ids})
        await db.commit()
    await engine.dispose()


async def _new(made, sector="retail", **kw):
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as db:
        tenant, admin = await create_workspace(
            db, name=f"New {uuid.uuid4().hex[:6]}", sector=sector, admin_username=f"new_{uuid.uuid4().hex[:8]}",
            admin_full_name="صاحب المحل", admin_password_hash=hash_password("Pass12345!"), **{"scale": "small", **kw})
        await db.commit()
    made.append(tenant.id)
    return tenant.id, {"Authorization": "Bearer " + create_access_token(
        {"sub": str(admin.id), "role": admin.role, "username": admin.username, "tid": str(tenant.id)})}


async def _rows(tid, sql):
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        return (await db.execute(text(sql), {"t": tid})).all()


async def test_a_new_shop_is_empty_with_one_branch_of_its_own(made):
    tid, _ = await _new(made)
    for table in SAMPLED:
        assert (await _rows(tid, f"SELECT count(*) FROM {table} WHERE tenant_id = :t"))[0][0] == 0, table
    assert await _rows(tid, "SELECT code, name, is_demo FROM warehouses WHERE tenant_id = :t") == [("WH1", "الفرع الرئيسي", False)]
    assert (await _rows(tid, "SELECT balance FROM safes WHERE tenant_id = :t"))[0][0] == 0


async def test_an_empty_shop_adds_a_product_opens_a_shift_and_sells(made):
    tid, h = await _new(made)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        wh = (await c.get("/stock/warehouses", headers=h)).json()
        assert [w["name"] for w in wh] == ["الفرع الرئيسي"]
        r = await c.post("/products", headers=h, json={"name": "كراسة", "retail_price": "15", "cost_price": "10"})
        assert r.status_code == 200, r.text
        r2 = await c.post("/stock/movements", headers=h, json={"product_id": r.json()["id"], "warehouse_id": wh[0]["id"],
                                                         "movement_type": "opening_stock", "qty": "10"})
        assert r2.status_code == 200, r2.text
        s = await c.post("/shifts/open", headers=h, json={"warehouse_id": wh[0]["id"], "initial_amount": "0"})
        assert s.status_code == 200, s.text
        sale = await c.post("/sales", headers=h, json={"warehouse_id": wh[0]["id"], "sale_mode": "retail", "payment_method": "cash",
                                                       "items": [{"product_id": r.json()["id"], "qty": "2", "unit_price": "15"}]})
        assert sale.status_code == 200, sale.text
    assert (await _rows(tid, "SELECT qty FROM stock_balances WHERE tenant_id = :t"))[0][0] == 8


@pytest.mark.parametrize("plan,scale,branches", [("trial", "large", 1), ("starter", "medium", 1), ("pro", "large", 3), ("trial", "small", 1)])
async def test_sample_branches_stay_inside_the_plan(made, plan, scale, branches):
    tid, _ = await _new(made, plan=plan, scale=scale, demo_data=True)
    rows = await _rows(tid, "SELECT name, is_demo FROM warehouses WHERE tenant_id = :t ORDER BY code")
    assert len(rows) == branches
    # The main branch is the shop's own: removing the samples must leave somewhere to sell from.
    assert rows[0] == ("الفرع الرئيسي", False) and all(r.is_demo for r in rows[1:])
    assert (await _rows(tid, "SELECT count(*) FROM sales WHERE tenant_id = :t AND is_demo"))[0][0] > 0


async def test_a_pharmacys_form_has_no_bare_quantity(made):
    """Its stock comes in with a batch and an expiry, so the form doesn't ask for a number the server would refuse."""
    for sector, asked in (("retail", True), ("pharmacy", False)):
        _, h = await _new(made, sector=sector)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            form = (await c.get("/settings/forms/product", headers=h)).json()
        keys = {f["key"] for s in form["sections"] for f in s["fields"]} | {f["key"] for f in form["hidden"]}
        assert ("opening_qty" in keys) is asked and "cost_price" in keys
