"""A notification in both languages on the database (E1-06b, v170).

The system scan and the alert after a sale write their title and body in Arabic and in English, the
English naming products by their English names (or as written when they have none).
GET /notifications sends `title_en` and `body_en`; a notification written before v170 has none and
keeps its Arabic. A notification sent by hand carries the sender's English when they give one.
"""
import os

import pytest

from app.activities.general.modules.inventory.services.stock import check_low_stock_and_notify, mark_known
from app.db.base import AsyncSessionLocal
from app.platform.tenancy.context import bind_tenant
from tests.test_c_stock_pur import _client, _env, _exec, _rows, cleanup_db_connections  # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


async def _listed(env, who="manager") -> dict:
    async with _client() as c:
        r = await c.get("/notifications", headers=env["h"][who])
    assert r.status_code == 200, r.text
    return {n["type"]: n for n in r.json()["items"]}


async def test_the_system_scan_writes_low_stock_in_both_languages():
    env = await _env()
    await _exec(env, "UPDATE products SET reorder_point = 40, name_en = 'Stocked item' WHERE id = :p", p=env["product"])
    await _exec(env, "UPDATE products SET stock_status = 'untracked' WHERE id = :p", p=env["other"])
    async with _client() as c:
        assert (await c.post("/notifications/generate-system-alerts", headers=env["h"]["manager"])).status_code == 200
    low = (await _listed(env))["low_stock"]
    assert low["title"] == "تنبيه: أصناف قاربت على النفاد بالمستودع"
    assert low["title_en"] == "Products running low in stock"
    assert "صنف مخزن" in low["body"]
    assert low["body"].startswith("منتج واحد عند حد إعادة الطلب أو أقل: ")
    assert low["body_en"] == "1 product at or below the reorder point: \u2068Stocked item\u2069. Please raise a purchase order."


async def test_the_alert_after_a_sale_names_products_in_english_or_as_written():
    env = await _env()
    await _exec(env, "UPDATE products SET reorder_point = 50 WHERE id = ANY(:ps)", ps=[env["product"], env["other"]])
    await _exec(env, "UPDATE products SET name_en = 'Stocked item' WHERE id = :p", p=env["product"])
    await _exec(env, "INSERT INTO stock_balances (product_id, warehouse_id, qty) VALUES (:p, :w, 3)",
                p=env["other"], w=env["a"])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        await mark_known(s, env["other"], [env["a"]])
        await check_low_stock_and_notify(s, env["tenant_id"], [env["product"], env["other"]], env["a"])
    row = (await _rows(env, "SELECT title, title_en, body_en FROM notifications WHERE type = 'low_stock'"))[0]
    assert row.title == "تنبيه: أصناف وصلت لحد إعادة الطلب أو نفدت"
    assert row.title_en == "Products at their reorder point or out of stock"
    assert row.body_en.startswith("2 products at or below the reorder point: ")
    assert "\u2068Stocked item\u2069 (in stock: 30)" in row.body_en and "\u2068صنف آخر\u2069 (in stock: 3)" in row.body_en
    assert row.body_en.endswith(". Check the stock and order more.")


async def test_an_older_notification_keeps_its_arabic_and_one_sent_by_hand_its_senders_english():
    env = await _env()
    await _exec(env, "INSERT INTO notifications (id, tenant_id, type, severity, title, body, is_read)"
                     " VALUES (gen_random_uuid(), :t, 'system', 'info', 'إشعار قديم', 'نص قديم', false)")
    async with _client() as c:
        r = await c.post("/notifications/create", headers=env["h"]["manager"],
                         json={"type": "billing_alert", "title": "اجتماع", "body": "غداً", "title_en": "Meeting",
                               "body_en": "Tomorrow"})
        assert r.status_code == 200, r.text
        r = await c.post("/notifications/create", headers=env["h"]["manager"],
                         json={"type": "shift_alert", "title": "تنبيه", "body": "بدون إنجليزي"})
        assert r.status_code == 200, r.text
    listed = await _listed(env)
    assert (listed["system"]["title"], listed["system"]["title_en"], listed["system"]["body_en"]) == ("إشعار قديم", None, None)
    assert (listed["billing_alert"]["title_en"], listed["billing_alert"]["body_en"]) == ("Meeting", "Tomorrow")
    assert (listed["shift_alert"]["title_en"], listed["shift_alert"]["body_en"]) == (None, None)
