"""Website orders reach the books (ADR-020 P2-D5), against the database.

A website order placed for 2 standard-rated items at 114 and 1 exempt item at 50, plus a 57
delivery fee (VAT-inclusive, standard-rated), in a VAT-registered workspace:
- confirming it takes the goods out of stock at average cost (60 each) and posts nothing;
- completing it posts one balanced entry: Dr cash on delivery to collect 335 / Cr sales 250
  (200 + 50) / Cr delivery income 50 / Cr VAT output 35 (28 + 7) / Dr COGS 180 / Cr inventory 180;
- completing again posts nothing more; a step back or a cancel after completion posts the
  reversal, and completing again posts a fresh entry;
- a workspace that is not VAT-registered books no VAT: the fee is delivery income whole;
- without accounting, nothing is posted and the order still completes.
"""
import uuid
from decimal import Decimal as D

import pytest
from sqlalchemy import text

from app.activities.general.modules.storefront.models import StorefrontOrder, StorefrontOrderItem
from app.db.base import AsyncSessionLocal
from app.platform.auth.models.user import User
from app.platform.auth.security import hash_password
from app.platform.permissions.roles import standard_permissions
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from tests.conftest import give_roles
from tests.test_accounting_vat import _env
from tests.test_product_image_website_card import pytestmark  # noqa: F401
from tests.test_reporting import _auth, _client


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


async def _shop(registered=True, accounting=True) -> dict:
    env = await _env(registered=registered)
    async with AsyncSessionLocal() as s:
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        modules = ["sales", "pos", "shifts", "inventory", "finance", "contacts", "purchases", "website"] + (
            ["accounting"] if accounting else [])
        await s.execute(text("UPDATE tenants SET active_modules = CAST(:m AS jsonb) WHERE id = :t"),
                        {"m": __import__("json").dumps(modules), "t": env["tenant_id"]})
        owner = User(id=uuid.uuid4(), tenant_id=env["tenant_id"], username=f"own_{env['tenant_id'].hex[:8]}",
                     full_name="Owner", role="admin", password_hash=hash_password("Pass12345!"),
                     permissions=standard_permissions("admin"), is_active=True, is_manager=True,
                     default_warehouse_id=env["warehouse_id"])
        s.add(owner)
        await give_roles(s)
        await s.commit()
    current_tenant_id.set(env["tenant_id"])
    return {**env, "h": _auth(owner.id, env["tenant_id"])}


async def _order(env, fee="57") -> uuid.UUID:
    oid = uuid.uuid4()
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        subtotal = D("114") * 2 + D("50")
        s.add(StorefrontOrder(
            id=oid, tenant_id=env["tenant_id"], order_number=f"ORD-202612-{oid.hex[:4]}", customer_name="منى",
            customer_phone="01001234567", delivery_type="delivery", delivery_address="السويس",
            subtotal=float(subtotal), delivery_fee=float(D(fee)), discount_amount=0.0,
            total_amount=float(subtotal + D(fee)), status="pending", payment_method="cod", payment_status="unpaid",
            items=[StorefrontOrderItem(product_id=env["product_id"], product_name="صنف خاضع", unit_price=114.0,
                                       quantity=2, total_price=228.0),
                   StorefrontOrderItem(product_id=env["exempt_id"], product_name="صنف معفى", unit_price=50.0,
                                       quantity=1, total_price=50.0)]))
        await s.commit()
    return oid


async def _move(env, oid, status, expect=200, **notes):
    async with _client() as c:
        r = await c.post(f"/site/orders/{oid}/status", json={"status": status, **notes}, headers=env["h"])
    assert r.status_code == expect, r.text
    return r.json()


async def _entries(env) -> list:
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        return (await s.execute(text(
            "SELECT e.id, e.event, e.memo, e.reverses_id, SUM(l.debit) AS dr, SUM(l.credit) AS cr FROM acc_entries e "
            "JOIN acc_lines l ON l.entry_id = e.id WHERE e.source_type = 'sale' "
            "GROUP BY e.id ORDER BY e.created_at, e.number"))).all()


async def _balances(env) -> dict:
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        rows = (await s.execute(text(
            "SELECT a.role, SUM(l.debit - l.credit) AS bal FROM acc_lines l JOIN acc_accounts a ON a.id = l.account_id "
            "JOIN acc_entries e ON e.id = l.entry_id WHERE e.source_type = 'sale' GROUP BY a.role"))).all()
    return {r.role: r.bal for r in rows if r.bal}


async def test_a_completed_order_posts_revenue_vat_fee_and_cost_once():
    env = await _shop()
    oid = await _order(env)
    assert (await _move(env, oid, "confirmed"))["below_zero"] == []
    assert await _entries(env) == []          # stock left at average cost; nothing posted yet
    out = await _move(env, oid, "completed")
    assert out["payment_status"] == "paid"
    entries = await _entries(env)
    assert len(entries) == 1 and entries[0].dr == entries[0].cr == D("515.00")
    assert "INV-" in entries[0].memo     # the order's invoice (M2-20)
    assert await _balances(env) == {
        "cod_receivable": D("335.00"),       # what the customer pays: 228 + 50 + 57
        "sales": D("-250.00"),               # 228 / 1.14 = 200, plus the exempt 50
        "delivery_income": D("-50.00"),      # 57 / 1.14
        "vat_output": D("-35.00"),           # 28 on the goods, 7 on the fee
        "cogs": D("180.00"),                 # 3 units left stock at 60
        "inventory": D("-180.00"),
    }
    # The total the ledger receives is the order's own total.
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        total = await s.scalar(text("SELECT total_amount FROM storefront_orders WHERE id = :id"), {"id": oid})
    assert D(str(total)) == D("335")
    # Completing again (the same stage twice) is refused and posts nothing more.
    await _move(env, oid, "completed", expect=409)
    assert len(await _entries(env)) == 1


async def test_taking_a_completed_order_back_reverses_and_completing_again_posts_anew():
    env = await _shop()
    oid = await _order(env)
    await _move(env, oid, "completed")
    await _move(env, oid, "out_for_delivery", internal_note="العميل رجّع الطلب")
    entries = await _entries(env)
    assert [e.event for e in entries] == ["confirm", "reverse"] and entries[1].reverses_id == entries[0].id
    assert await _balances(env) == {}
    await _move(env, oid, "completed")
    assert [e.event for e in await _entries(env)] == ["confirm", "reverse", "confirm"]
    assert (await _balances(env))["cod_receivable"] == D("335.00")
    # A cancel after delivery: a done order steps back first (the reversal), then is cancelled
    # (ERP-GAPS G3) and the goods come back into stock.
    await _move(env, oid, "cancelled", expect=409)
    await _move(env, oid, "out_for_delivery", internal_note="مرتجع")
    await _move(env, oid, "cancelled")
    assert await _balances(env) == {}
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        back = await s.scalar(text("SELECT count(*) FROM stock_movements WHERE ref_type = 'site_order_cancel'"))
    assert back == 2


async def test_without_vat_the_fee_is_delivery_income_whole():
    env = await _shop(registered=False)
    oid = await _order(env, fee="50")
    await _move(env, oid, "completed")
    assert await _balances(env) == {"cod_receivable": D("328.00"), "sales": D("-278.00"), "delivery_income": D("-50.00"),
                                    "cogs": D("180.00"), "inventory": D("-180.00")}


async def test_without_accounting_nothing_is_posted_and_the_order_completes():
    env = await _shop(accounting=False)
    oid = await _order(env)
    assert (await _move(env, oid, "completed"))["status"] == "completed"
    assert await _entries(env) == []


async def test_taking_on_an_order_that_leaves_stock_below_zero_says_which():
    # sf2 trial: a product went to -1 without a word. Only a counted one can (v177), where the shop allows it.
    from app.activities.general.modules.inventory.models.product import Product
    from app.activities.general.modules.inventory.services.stock import mark_known
    from app.framework.loader import registry
    env = await _shop(accounting=False)
    pid, oid = uuid.uuid4(), uuid.uuid4()
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        s.add(Product(id=pid, tenant_id=env["tenant_id"], name="ماوس لوجيتك B100", code=f"B-{pid.hex[:6]}",
                      retail_price=D("265"), is_active=True))
        await s.flush()
        await mark_known(s, pid, [env["warehouse_id"]])
        await registry.save_settings(s, "inventory", {"prevent_negative_stock": False})
        s.add(StorefrontOrder(
            id=oid, tenant_id=env["tenant_id"], order_number=f"ORD-202612-{oid.hex[:4]}", customer_name="منى",
            customer_phone="01001234567", delivery_type="pickup", subtotal=265.0, delivery_fee=0.0,
            discount_amount=0.0, total_amount=265.0, status="pending", payment_method="cod", payment_status="unpaid",
            items=[StorefrontOrderItem(product_id=pid, product_name="ماوس لوجيتك B100", unit_price=265.0, quantity=1,
                                       total_price=265.0)]))
        await s.commit()
    out = await _move(env, oid, "confirmed")
    assert out["status"] == "confirmed"
    assert out["below_zero"] == [{"product_id": str(pid), "name": "ماوس لوجيتك B100", "qty": -1}]
    # Moving along without stock moving again says nothing.
    assert (await _move(env, oid, "completed"))["below_zero"] == []
