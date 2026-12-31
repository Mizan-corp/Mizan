"""The nightly digest tells the owner the day's sales and how many products reached their reorder point.

Sales: it added up every row in `sales` since midnight UTC, so drafts, quotations and cancelled
invoices counted as sales and a return was added. It now follows the reports' rule (confirmed sales
less returns, without VAT; reporting/service.py), for the day that just ended in the shop's time: the
job runs at Cairo's midnight, when "today" has no sales yet. The date is written.

Low stock: it counted every active product that has a reorder point, whatever its stock, and said they "reached
the reorder level and need restocking". It now counts by the rule of the purchase suggestions screen
(inventory/services/stock.LOW_STOCK): active, tracked, and all branches' stock at or below the
reorder point, or run out when there is none. The job runs with no workspace bound, so the count names its
workspace itself (#517).
"""
import os
import uuid
from datetime import UTC, datetime
from unittest.mock import patch

import pytest
from sqlalchemy import text

from app.activities.general.modules.inventory.models.product import Product
from app.activities.general.modules.inventory.models.stock_balance import StockBalance
from app.activities.general.modules.inventory.services.stock import mark_known
from app.db.base import AsyncSessionLocal
from app.activities.general.modules.sales.models.sale import Sale, SaleStatus
from app.platform.automation_worker import runner
from app.platform.automation_worker.runner import run_job
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from tests.test_c_stock_pur import _client, _env, _exec, _rows, cleanup_db_connections  # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


async def _shop_env() -> dict:
    """The stock tests' workspace, without its product that has no stock at all (it would be low)."""
    env = await _env()
    await _exec(env, "UPDATE products SET stock_status = 'untracked' WHERE id = :p", p=env["other"])
    return env


async def _product(env, name: str, point, stock: dict, *, tracked=True, active=True) -> None:
    current_tenant_id.set(env["tenant_id"])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        product = Product(id=uuid.uuid4(), tenant_id=env["tenant_id"], name=name, code=f"D-{uuid.uuid4().hex[:8]}",
                          retail_price=10, cost_price=5, stock_status="tracked" if tracked else "untracked",
                          is_active=active, reorder_point=point)
        s.add(product)
        await s.flush()
        if tracked:
            await mark_known(s, product.id, [env[w] for w in stock])
        for warehouse, qty in stock.items():
            s.add(StockBalance(tenant_id=env["tenant_id"], product_id=product.id, warehouse_id=env[warehouse], qty=qty))
        await s.commit()


async def _sale(env, at: str, net: str, status=SaleStatus.confirmed, *, tax="0", return_of=None) -> uuid.UUID:
    current_tenant_id.set(env["tenant_id"])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        sid = uuid.uuid4()
        s.add(Sale(id=sid, tenant_id=env["tenant_id"], invoice_number=f"D-{sid.hex[:10]}", warehouse_id=env["a"],
                   cashier_id=env["users"]["manager"], status=status, total=net, net_total=net, tax_amount=tax,
                   return_of=return_of, created_at=datetime.fromisoformat(at)))
        await s.commit()
    return sid


async def _digest(*envs, at: str | None = None) -> list:
    """Each workspace's digest, written by one run of the job with no workspace bound, at the time
    `at` (now when None)."""
    current_tenant_id.set(None)
    clock = datetime.fromisoformat(at) if at else datetime.now(UTC)
    async with AsyncSessionLocal() as s:
        with patch.object(runner, "_now", lambda: clock):
            out = await run_job("generate_daily_metrics_digest", s)
    assert out["status"] == "success", out
    found = []
    for env in envs:
        rows = await _rows(env, "SELECT body, body_en FROM notifications WHERE type = 'system' ORDER BY created_at DESC LIMIT 1")
        found.append(rows[0])
    return found


async def test_the_digest_counts_the_products_at_or_below_their_reorder_point():
    env = await _shop_env()
    await _product(env, "فوق الحد", 10, {"a": 11})
    await _product(env, "عند الحد", 10, {"a": 10})
    await _product(env, "تحت الحد", 10, {"a": 3})
    await _product(env, "من غير حد", 0, {"a": 0})
    await _product(env, "نفد", 5, {})                           # never stocked: nothing in any warehouse
    await _product(env, "كفاية في الفرعين", 10, {"a": 6, "b": 6})  # low on each branch's shelf, enough in all
    await _product(env, "خدمة", 10, {}, tracked=False)
    await _product(env, "موقوف", 10, {"a": 1}, active=False)
    [note] = await _digest(env)
    assert "محتاج توريد: 5 أصناف عند حد الطلب أو أقل." in note.body
    assert note.body_en.endswith("5 items reached their reorder point or ran out and need restocking.")

    # The purchase suggestions list what is low in all the branches together: a branch's shelf alone is filled from another.
    async with _client() as c:
        r = await c.get("/purchases/suggestions", headers=env["h"]["manager"])
    assert r.status_code == 200, r.text
    assert {p["name"] for p in r.json()} == {"عند الحد", "تحت الحد", "نفد", "من غير حد"}


async def test_the_digest_says_so_when_nothing_needs_restocking():
    env = await _shop_env()
    await _product(env, "فوق الحد", 10, {"a": 11})
    [note] = await _digest(env)
    assert note.body.endswith("مفيش أصناف محتاجة توريد.")
    assert note.body_en.endswith("No items need restocking.")


async def test_each_workspaces_digest_counts_its_own_products():
    one, two = await _shop_env(), await _shop_env()
    await _product(one, "تحت الحد", 10, {"a": 3})
    for n in range(2):
        await _product(two, f"تحت الحد {n}", 10, {"a": 3})
    first, second = await _digest(one, two)
    assert "1 item reached its reorder point or ran out and needs restocking." in first.body_en
    assert "2 items reached their reorder point or ran out and need restocking." in second.body_en


async def test_the_count_reads_one_workspace_whether_or_not_another_is_bound():
    from app.activities.general.modules.inventory.services.stock import count_low_stock

    one, two = await _shop_env(), await _shop_env()
    await _product(one, "تحت الحد", 10, {"a": 3})
    async with AsyncSessionLocal() as s:
        current_tenant_id.set(None)
        assert await count_low_stock(s, one["tenant_id"]) == 1
        assert await count_low_stock(s, two["tenant_id"]) == 0
        await bind_tenant(s, two["tenant_id"])
        await s.execute(text("SELECT 1"))
        assert await count_low_stock(s, two["tenant_id"]) == 0


# 20 December 2026 in Cairo (UTC+2) runs from 22:00 UTC on the 19th to 22:00 UTC on the 20th.
NIGHTLY = "2026-12-20T22:00:05+00:00"  # deploy/server/mizan-cron-nightly.timer: Cairo's midnight


async def test_the_digest_gives_the_days_sales_as_the_reports_do():
    env = await _shop_env()
    sold = await _sale(env, "2026-12-20T09:00:00+00:00", "1000")
    await _sale(env, "2026-12-20T10:00:00+00:00", "114", tax="14")              # 100 without VAT
    await _sale(env, "2026-12-20T11:00:00+00:00", "250", SaleStatus.returned, return_of=sold)
    for status in (SaleStatus.draft, SaleStatus.quotation, SaleStatus.cancelled):
        await _sale(env, "2026-12-20T12:00:00+00:00", "5000", status)
    [note] = await _digest(env, at=NIGHTLY)
    assert note.body.startswith("يوم 20/12/2026: صافي المبيعات \u2068850.00 ج.م\u2069 من فاتورتين، بعد خصم مرتجع واحد بقيمة \u2068250.00 ج.م\u2069.")
    assert note.body_en.startswith("20/12/2026: net sales of \u2068850.00 EGP\u2069 from 2 invoices, after 1 return worth \u2068250.00 EGP\u2069.")

    # The number the sales report and the home's card give for that day.
    async with _client() as c:
        r = await c.get("/reports/sales/daily", params={"target_date": "2026-12-20"}, headers=env["h"]["manager"])
    assert r.status_code == 200, r.text
    assert (r.json()["total_sales"], r.json()["invoice_count"], r.json()["returns_total"]) == ("850.00", 2, "250.00")


async def test_the_digest_is_for_the_shops_day_that_just_ended():
    env = await _shop_env()
    await _sale(env, "2026-12-19T21:59:00+00:00", "7")    # 23:59 on the 19th in Cairo
    await _sale(env, "2026-12-19T22:30:00+00:00", "100")  # 00:30 on the 20th
    await _sale(env, "2026-12-20T21:59:00+00:00", "20")   # 23:59 on the 20th
    await _sale(env, "2026-12-20T22:00:02+00:00", "3")    # already the 21st when the job runs
    [note] = await _digest(env, at=NIGHTLY)
    assert "يوم 20/12/2026: صافي المبيعات \u2068120.00 ج.م\u2069 من فاتورتين." in note.body
    # Run by hand in the afternoon, it is that day so far; in summer the job runs at 01:00 (UTC+3).
    [note] = await _digest(env, at="2026-12-20T13:00:00+00:00")
    assert "يوم 20/12/2026: صافي المبيعات \u2068120.00 ج.م\u2069" in note.body
    await _sale(env, "2026-07-10T20:30:00+00:00", "55")   # 23:30 on the 10th
    [note] = await _digest(env, at="2026-07-10T22:00:05+00:00")
    assert "يوم 10/07/2026: صافي المبيعات \u206855.00 ج.م\u2069 من فاتورة واحدة." in note.body


async def test_each_workspaces_digest_counts_its_own_sales():
    one, two = await _shop_env(), await _shop_env()
    await _sale(one, "2026-12-20T09:00:00+00:00", "10")
    await _sale(two, "2026-12-20T09:00:00+00:00", "300")
    first, second = await _digest(one, two, at=NIGHTLY)
    assert "net sales of \u206810.00 EGP\u2069 from 1 invoice." in first.body_en
    assert "net sales of \u2068300.00 EGP\u2069 from 1 invoice." in second.body_en


async def test_a_day_without_sales_says_so():
    env = await _shop_env()
    [note] = await _digest(env, at=NIGHTLY)
    assert note.body.startswith("يوم 20/12/2026: مفيش مبيعات.")
    assert note.body_en.startswith("20/12/2026: no sales.")
