"""The nightly digest tells the owner how many products reached their reorder point.

It counted every active product that has a reorder point, whatever its stock, and said they "reached
the reorder level and need restocking". It now counts by the rule of the purchase suggestions screen
(inventory/services/stock.AT_REORDER_POINT): active, tracked, with a reorder point, and with all
warehouses' stock at or below it. The job runs with no workspace bound, so the count names its
workspace itself (#517).
"""
import os
import uuid

import pytest
from sqlalchemy import text

from app.activities.general.modules.inventory.models.product import Product
from app.activities.general.modules.inventory.models.stock_balance import StockBalance
from app.db.base import AsyncSessionLocal
from app.platform.automation_worker.runner import run_job
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from tests.test_c_stock_pur import _client, _env, _rows, cleanup_db_connections  # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


async def _product(env, name: str, point, stock: dict, *, tracked=True, active=True) -> None:
    current_tenant_id.set(env["tenant_id"])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        product = Product(id=uuid.uuid4(), tenant_id=env["tenant_id"], name=name, code=f"D-{uuid.uuid4().hex[:8]}",
                          retail_price=10, cost_price=5, stock_status="tracked" if tracked else "untracked",
                          is_active=active, reorder_point=point)
        s.add(product)
        await s.flush()
        for warehouse, qty in stock.items():
            s.add(StockBalance(tenant_id=env["tenant_id"], product_id=product.id, warehouse_id=env[warehouse], qty=qty))
        await s.commit()


async def _digest(*envs) -> list:
    """Each workspace's digest, written by one run of the job with no workspace bound."""
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        out = await run_job("generate_daily_metrics_digest", s)
    assert out["status"] == "success", out
    found = []
    for env in envs:
        rows = await _rows(env, "SELECT body, body_en FROM notifications WHERE type = 'system' ORDER BY created_at DESC LIMIT 1")
        found.append(rows[0])
    return found


async def test_the_digest_counts_the_products_at_or_below_their_reorder_point():
    env = await _env()  # its own two products have no reorder point
    await _product(env, "فوق الحد", 10, {"a": 11})
    await _product(env, "عند الحد", 10, {"a": 10})
    await _product(env, "تحت الحد", 10, {"a": 3})
    await _product(env, "من غير حد", 0, {"a": 0})
    await _product(env, "نفد", 5, {})                           # never stocked: nothing in any warehouse
    await _product(env, "كفاية في الفرعين", 10, {"a": 6, "b": 6})  # low in each branch, enough in all
    await _product(env, "خدمة", 10, {}, tracked=False)
    await _product(env, "موقوف", 10, {"a": 1}, active=False)
    [note] = await _digest(env)
    assert "يوجد 3 أصناف وصلت لحد إعادة الطلب وتحتاج تزويد." in note.body
    assert note.body_en.endswith("3 items reached the reorder point and need restocking.")

    # The same products the purchase suggestions screen lists.
    async with _client() as c:
        r = await c.get("/purchases/suggestions", headers=env["h"]["manager"])
    assert r.status_code == 200, r.text
    assert {p["name"] for p in r.json()} == {"عند الحد", "تحت الحد", "نفد"}


async def test_the_digest_says_so_when_nothing_needs_restocking():
    env = await _env()
    await _product(env, "فوق الحد", 10, {"a": 11})
    [note] = await _digest(env)
    assert note.body.endswith("لا توجد أصناف وصلت لحد إعادة الطلب.")
    assert note.body_en.endswith("No items have reached their reorder point.")


async def test_each_workspaces_digest_counts_its_own_products():
    one, two = await _env(), await _env()
    await _product(one, "تحت الحد", 10, {"a": 3})
    for n in range(2):
        await _product(two, f"تحت الحد {n}", 10, {"a": 3})
    first, second = await _digest(one, two)
    assert "1 item reached the reorder point and needs restocking." in first.body_en
    assert "2 items reached the reorder point and need restocking." in second.body_en


async def test_the_count_reads_one_workspace_whether_or_not_another_is_bound():
    from app.activities.general.modules.inventory.services.stock import count_at_reorder_point

    one, two = await _env(), await _env()
    await _product(one, "تحت الحد", 10, {"a": 3})
    async with AsyncSessionLocal() as s:
        current_tenant_id.set(None)
        assert await count_at_reorder_point(s, one["tenant_id"]) == 1
        assert await count_at_reorder_point(s, two["tenant_id"]) == 0
        await bind_tenant(s, two["tenant_id"])
        await s.execute(text("SELECT 1"))
        assert await count_at_reorder_point(s, two["tenant_id"]) == 0
