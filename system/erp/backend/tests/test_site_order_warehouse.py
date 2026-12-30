"""A website order on a brand-new shop (round-6 owner trial): the workspace has no warehouse
yet and the owner is an admin employee with no default warehouse.

- Confirming says, with a 409, that the warehouse is missing (it was a 400 the screens could
  not act on); the owner may make the first warehouse in one step (Inventory's own service,
  `settings`, the plan limit) and it becomes their default; the same confirm then goes through.
- With warehouses but no default, the owner picks one (only one they may use).
- Confirm → prepare → out for delivery → delivered takes the goods out once; cancelling from
  any taken step puts them back, in the warehouse they left from, at the cost they left at,
  and an untracked product stays untracked (so the next order is not refused for stock).
- A tracked product with stock goes 5 → 4 → 5.
"""
import os
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import text

from app.activities.general.modules.inventory.models.product import Product
from app.activities.general.modules.inventory.models.stock import MovementType
from app.activities.general.modules.inventory.models.warehouse import Warehouse
from app.activities.general.modules.inventory.services.stock import apply_movement
from app.activities.general.modules.storefront.models import StorefrontOrder, StorefrontOrderItem
from app.db.base import AsyncSessionLocal
from app.models.registry import load_all_models
from app.platform.auth.models.user import User, user_warehouses
from app.platform.auth.security import hash_password
from app.platform.permissions.roles import standard_permissions
from app.platform.tenancy.context import bind_tenant, current_tenant_id, install_tenancy_events
from app.platform.tenancy.models import Tenant
from tests.conftest import give_roles
from tests.test_reporting import _auth, _client

load_all_models()
install_tenancy_events()

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


async def _shop() -> dict:
    """A fresh shop: no warehouse, an admin employee (no default warehouse), a clerk with
    site.orders only, and two products: one never stocked (untracked) and one tracked."""
    t = uuid.uuid4()
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        s.add(Tenant(id=t, name=f"Shop {t.hex[:6]}", slug=f"shop-{t.hex[:8]}", status="active",
                     active_modules=["inventory", "website", "sales"]))
        await s.flush()
        admin = User(id=uuid.uuid4(), tenant_id=t, username=f"adm_{t.hex[:8]}", full_name="Admin", role="admin",
                     password_hash=hash_password("Pass12345!"), permissions=standard_permissions("admin"),
                     is_active=True)
        clerk = User(id=uuid.uuid4(), tenant_id=t, username=f"clk_{t.hex[:8]}", full_name="Clerk", role="cashier",
                     password_hash=hash_password("Pass12345!"), permissions=["site.orders"], is_active=True)
        mouse = Product(id=uuid.uuid4(), tenant_id=t, name="ماوس", code=f"M-{t.hex[:6]}",
                        retail_price=Decimal("265"), cost_price=Decimal("200"), stock_status="untracked", is_active=True)
        cable = Product(id=uuid.uuid4(), tenant_id=t, name="كابل", code=f"C-{t.hex[:6]}",
                        retail_price=Decimal("50"), cost_price=Decimal("30"), stock_status="untracked", is_active=True)
        s.add_all([admin, clerk, mouse, cable])
        await give_roles(s)
        await s.commit()
    current_tenant_id.set(t)
    return {"tenant_id": t, "admin": admin.id, "clerk": clerk.id, "mouse": mouse.id, "cable": cable.id}


async def _order(env: dict, product: str, qty: int = 1, price: str = "265") -> uuid.UUID:
    oid = uuid.uuid4()
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        s.add(StorefrontOrder(
            id=oid, tenant_id=env["tenant_id"], order_number=f"ORD-{oid.hex[:6]}", customer_name="زائر",
            customer_phone="01012345678", delivery_type="delivery", delivery_address="السويس",
            subtotal=float(price) * qty, total_amount=float(price) * qty, status="pending",
            payment_method="cod", payment_status="unpaid",
            items=[StorefrontOrderItem(product_id=env[product], product_name=product, unit_price=float(price),
                                       quantity=qty, total_price=float(price) * qty)]))
        await s.commit()
    return oid


async def _q(env: dict, sql: str, **params):
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        return (await s.execute(text(sql), params)).all()


async def _balance(env, product, warehouse) -> Decimal:
    rows = await _q(env, "SELECT qty FROM stock_balances WHERE product_id = :p AND warehouse_id = :w",
                    p=env[product], w=warehouse)
    return Decimal(rows[0][0]) if rows else Decimal("0")


async def test_first_confirm_on_a_shop_without_a_warehouse_makes_one_then_goes_through():
    env = await _shop()
    admin = _auth(env["admin"], env["tenant_id"])
    oid = await _order(env, "mouse")
    async with _client() as c:
        r = await c.post(f"/site/orders/{oid}/status", json={"status": "confirmed"}, headers=admin)
        assert r.status_code == 409, r.text
        assert "المخزن" in r.json()["detail"]
        state = (await c.get("/site/orders/stock-warehouse", headers=admin)).json()
        assert state == {"warehouse": None, "warehouses": [], "any_warehouse": False, "can_create": True,
                         "suggested_name": "المحل"}

        # A clerk with site.orders only may not make a warehouse (Inventory's `settings`).
        clerk = _auth(env["clerk"], env["tenant_id"])
        assert (await c.get("/site/orders/stock-warehouse", headers=clerk)).json()["can_create"] is False
        r = await c.post("/site/orders/stock-warehouse", json={"create": True}, headers=clerk)
        assert r.status_code == 403 and "الإعدادات" in r.json()["detail"]

        r = await c.post("/site/orders/stock-warehouse", json={"create": True, "name": "المحل"}, headers=admin)
        assert r.status_code == 200, r.text
        made = r.json()
        assert made["warehouse"]["name"] == "المحل" and made["any_warehouse"] and not made["can_create"]
        wid = uuid.UUID(made["warehouse"]["id"])
        # A second tap does not make a second warehouse.
        assert (await c.post("/site/orders/stock-warehouse", json={"create": True}, headers=admin)).status_code == 409
        assert [w["name"] for w in (await c.get("/stock/warehouses", headers=admin)).json()] == ["المحل"]
        me = (await c.get("/auth/me", headers=admin)).json()
        assert me["default_warehouse_id"] == str(wid)

        # The same confirm now goes through, then the steps, the goods leaving once.
        for step in ("confirmed", "preparing", "out_for_delivery", "completed"):
            r = await c.post(f"/site/orders/{oid}/status", json={"status": step}, headers=admin)
            assert r.status_code == 200, (step, r.text)
            assert r.json()["status"] == step
        assert r.json()["payment_status"] == "paid"
    moves = await _q(env, "SELECT movement_type::text, qty, warehouse_id FROM stock_movements WHERE ref_id = :o",
                     o=oid)
    # Nobody counted it: what left had been there, so it is taken in first and the balance stays at zero.
    assert sorted((m[0], Decimal(m[1]), m[2]) for m in moves) == [("opening_stock", Decimal("1"), wid), ("sale", Decimal("1"), wid)]
    assert await _balance(env, "mouse", wid) == Decimal("0")
    audit = await _q(env, "SELECT action_type FROM audit_log WHERE entity_type = 'warehouse' AND entity_id = :w", w=wid)
    assert [a[0] for a in audit] == ["create"]


async def test_cancel_from_any_taken_step_puts_the_goods_back_and_keeps_untracked_untracked():
    env = await _shop()
    admin = _auth(env["admin"], env["tenant_id"])
    async with _client() as c:
        wid = uuid.UUID((await c.post("/site/orders/stock-warehouse", json={"create": True},
                                      headers=admin)).json()["warehouse"]["id"])
        for path in (("confirmed",), ("confirmed", "preparing"), ("confirmed", "preparing", "out_for_delivery"),
                     ("preparing",)):  # a new order moved straight to «preparing» is taken on too
            oid = await _order(env, "mouse", qty=2)
            for step in path:
                assert (await c.post(f"/site/orders/{oid}/status", json={"status": step}, headers=admin)).status_code == 200
            assert await _balance(env, "mouse", wid) == Decimal("0"), path  # not counted: never below zero
            r = await c.post(f"/site/orders/{oid}/status", json={"status": "cancelled"}, headers=admin)
            assert r.status_code == 200 and r.json()["status"] == "cancelled", r.text
            assert await _balance(env, "mouse", wid) == Decimal("2"), path
            # A second cancel is refused (it's cancelled already: ERP-GAPS G3) and restores nothing.
            assert (await c.post(f"/site/orders/{oid}/status", json={"status": "cancelled"}, headers=admin)).status_code == 409
            assert await _balance(env, "mouse", wid) == Decimal("2"), path
        status = await _q(env, "SELECT stock_status FROM products WHERE id = :p", p=env["mouse"])
        assert status[0][0] == "untracked"
        # The next order of the same product is not refused for stock.
        oid = await _order(env, "mouse")
        assert (await c.post(f"/site/orders/{oid}/status", json={"status": "confirmed"}, headers=admin)).status_code == 200
        # A pending order cancelled moves nothing.
        oid = await _order(env, "mouse")
        assert (await c.post(f"/site/orders/{oid}/status", json={"status": "cancelled"}, headers=admin)).status_code == 200
        assert not await _q(env, "SELECT 1 FROM stock_movements WHERE ref_id = :o", o=oid)


async def test_tracked_stock_goes_out_and_back_in_the_warehouse_it_left_from():
    env = await _shop()
    admin = _auth(env["admin"], env["tenant_id"])
    async with _client() as c:
        first = uuid.UUID((await c.post("/site/orders/stock-warehouse", json={"create": True},
                                        headers=admin)).json()["warehouse"]["id"])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        await apply_movement(s, product_id=env["cable"], warehouse_id=first, movement_type=MovementType.opening_stock,
                             qty=Decimal("5"), unit_cost=Decimal("30"), created_by=env["admin"])
        second = Warehouse(id=uuid.uuid4(), tenant_id=env["tenant_id"], code="W2", name="المخزن التاني", is_active=True)
        s.add(second)
        await s.commit()
    oid = await _order(env, "cable", price="50")
    async with _client() as c:
        assert (await c.post(f"/site/orders/{oid}/status", json={"status": "confirmed"}, headers=admin)).status_code == 200
        assert await _balance(env, "cable", first) == Decimal("4")
        # The default changes to the second warehouse: the cancel still puts the cable back where it left from.
        r = await c.post("/site/orders/stock-warehouse", json={"warehouse_id": str(second.id)}, headers=admin)
        assert r.status_code == 200 and r.json()["warehouse"]["id"] == str(second.id)
        assert (await c.post(f"/site/orders/{oid}/status", json={"status": "cancelled"}, headers=admin)).status_code == 200
    assert await _balance(env, "cable", first) == Decimal("5")
    assert await _balance(env, "cable", second.id) == Decimal("0")
    back = await _q(env, "SELECT unit_cost FROM stock_movements WHERE ref_id = :o AND movement_type::text = 'return_in'",
                    o=oid)
    assert Decimal(back[0][0]) == Decimal("30")


async def test_with_warehouses_and_no_default_the_owner_picks_one_they_may_use():
    env = await _shop()
    t = env["tenant_id"]
    a, b = uuid.uuid4(), uuid.uuid4()
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, t)
        s.add_all([Warehouse(id=a, tenant_id=t, code="A", name="فرع أ", is_active=True),
                   Warehouse(id=b, tenant_id=t, code="B", name="فرع ب", is_active=True)])
        await s.flush()
        await s.execute(user_warehouses.insert().values(user_id=env["clerk"], warehouse_id=a))
        await s.commit()
    admin, clerk = _auth(env["admin"], t), _auth(env["clerk"], t)
    oid = await _order(env, "mouse")
    async with _client() as c:
        assert (await c.post(f"/site/orders/{oid}/status", json={"status": "confirmed"}, headers=admin)).status_code == 409
        state = (await c.get("/site/orders/stock-warehouse", headers=admin)).json()
        assert state["warehouse"] is None and not state["can_create"] and state["any_warehouse"]
        assert {w["name"] for w in state["warehouses"]} == {"فرع أ", "فرع ب"}
        # The clerk sees and may pick only their own branch.
        assert [w["id"] for w in (await c.get("/site/orders/stock-warehouse", headers=clerk)).json()["warehouses"]] == [str(a)]
        assert (await c.post("/site/orders/stock-warehouse", json={"warehouse_id": str(b)}, headers=clerk)).status_code == 403
        assert (await c.post("/site/orders/stock-warehouse", json={"warehouse_id": str(uuid.uuid4())},
                             headers=admin)).status_code == 404
        assert (await c.post("/site/orders/stock-warehouse", json={"create": True}, headers=admin)).status_code == 409
        r = await c.post("/site/orders/stock-warehouse", json={"warehouse_id": str(b)}, headers=admin)
        assert r.status_code == 200 and r.json()["warehouse"] == {"id": str(b), "name": "فرع ب"}
        assert (await c.post(f"/site/orders/{oid}/status", json={"status": "confirmed"}, headers=admin)).status_code == 200
    assert [m[0] for m in await _q(env, "SELECT warehouse_id FROM stock_movements WHERE ref_id = :o AND movement_type::text = 'sale'", o=oid)] == [b]


async def test_cookie_session_writes_need_the_csrf_header_bearer_ones_do_not():
    """What the ERP's Website tab hit (round 6): a cookie-only POST with no X-CSRF-Token is the
    403 «CSRF token missing or invalid»; the same POST with the session's Bearer token passes."""
    env = await _shop()
    oid = await _order(env, "mouse")
    token = _auth(env["admin"], env["tenant_id"])["Authorization"].removeprefix("Bearer ")
    async with _client() as c:
        c.cookies.set("access_token", token)
        c.cookies.set("csrf_token", "abc")
        r = await c.post(f"/site/orders/{oid}/status", json={"status": "cancelled"})
        assert r.status_code == 403 and r.json()["detail"] == "CSRF token missing or invalid"
        r = await c.post(f"/site/orders/{oid}/status", json={"status": "cancelled"},
                         headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 200, r.text


async def test_an_order_already_in_is_finished_while_the_website_is_off():
    """The site was switched off with an order in it (QA, 29 December 2026): the shop still reads it and moves it on."""
    env = await _shop()
    oid = await _order(env, "mouse")
    async with AsyncSessionLocal() as s:
        await s.execute(text("UPDATE tenants SET active_modules = '[\"inventory\", \"sales\"]' WHERE id = :t"), {"t": env["tenant_id"]})
        await s.commit()
    async with _client() as c:
        h = _auth(env["admin"], env["tenant_id"])
        listed = await c.get("/site/orders", headers=h)
        assert listed.status_code == 200 and [o["id"] for o in listed.json()["items"]] == [str(oid)]
        made = await c.post("/site/orders/stock-warehouse", json={"create": True, "name": "المحل"}, headers=h)
        assert made.status_code == 200, made.text
        for status in ("confirmed", "completed"):
            r = await c.post(f"/site/orders/{oid}/status", json={"status": status}, headers=h)
            assert r.status_code == 200, r.text
