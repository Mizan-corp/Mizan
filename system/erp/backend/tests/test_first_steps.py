"""«جهّز محلك» on a new shop's home: each step is ticked by what the shop did, never by a sample."""
import os
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.core.config import settings
from app.platform.auth.security import create_access_token
from main import app
from tests.test_empty_start import _new, _rows, made  # noqa: F401  (the fixture cleans up)

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


async def _exec(tid, sql, **p):
    from app.db.base import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        await db.execute(text(sql), {"t": tid, **p})
        await db.commit()


def _done(body):
    return [s["id"] for s in body["steps"] if s["done"]]


async def test_each_step_is_ticked_by_the_shop_itself(made):  # noqa: F811
    tid, h = await _new(made)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        async def steps():
            r = await c.get("/platform/first-steps", headers=h)
            assert r.status_code == 200, r.text
            return r.json()

        new = await steps()
        assert new["show"] and not new["shift_open"] and _done(new) == []
        assert [s["id"] for s in new["steps"]] == ["product", "printer", "sale", "website"]

        wh = (await c.get("/stock/warehouses", headers=h)).json()
        wh = (wh if isinstance(wh, list) else wh["items"])[0]["id"]
        pid = (await c.post("/products", headers=h, json={"name": "كراسة", "retail_price": "15"})).json()["id"]
        assert _done(await steps()) == ["product"]

        # Looking at the printer's paper isn't setting it up; saving it is, the width it had too.
        width = (await c.get("/sales/receipt/paper", headers=h)).json()["width"]
        assert _done(await steps()) == ["product"]
        assert (await c.put("/sales/receipt/paper", headers=h, json={"width": width})).status_code == 200
        assert _done(await steps()) == ["product", "printer"]

        await c.post("/stock/movements", headers=h, json={"product_id": pid, "warehouse_id": wh, "movement_type": "opening_stock", "qty": "5"})
        await c.post("/shifts/open", headers=h, json={"warehouse_id": wh, "initial_amount": "0"})
        assert (await steps())["shift_open"]
        r = await c.post("/sales", headers=h, json={"warehouse_id": wh, "sale_mode": "retail", "payment_method": "cash",
                                                    "items": [{"product_id": pid, "qty": "1", "unit_price": "15"}]})
        assert r.status_code == 200, r.text
        assert _done(await steps()) == ["product", "printer", "sale"] and (await steps())["show"]

        # Two weeks on, a shop that sells needs no list, even without a website.
        await _exec(tid, "UPDATE tenants SET created_at = now() - interval '15 days' WHERE id = :t")
        assert not (await steps())["show"]
        await _exec(tid, "UPDATE tenants SET created_at = now() WHERE id = :t")
        # New here, and selling for a month: it brought its sales from another program.
        await _exec(tid, "UPDATE sales SET created_at = now() - interval '31 days' WHERE tenant_id = :t")
        assert not (await steps())["show"]
        await _exec(tid, "UPDATE sales SET created_at = now() WHERE tenant_id = :t")
        assert (await steps())["show"]
        await _exec(tid, "INSERT INTO site_activation (id, tenant_id, host, slug, page_path, enabled) VALUES (gen_random_uuid(), :t, :h, :h, 'home', true)",
                    h=f"x{uuid.uuid4().hex[:10]}.example")
        assert _done(await steps()) == ["product", "printer", "sale", "website"] and not (await steps())["show"]


async def test_a_shop_that_repairs_takes_in_its_first_device(made):  # noqa: F811
    tid, h = await _new(made, sector="electronics", demo_data=True)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        async def steps():
            return (await c.get("/platform/first-steps", headers=h)).json()

        assert [s["id"] for s in (await steps())["steps"]] == ["product", "printer", "sale", "repair", "website"]
        assert _done(await steps()) == [], "a sample ticket is no device of the shop's"
        r = await c.post("/repairs/tickets", headers=h, json={"customer_name": "منى", "customer_phone": "01000000009",
                                                              "device_label": "لابتوب", "fault": "مش بيفتح"})
        assert r.status_code in (200, 201), r.text
        assert _done(await steps()) == ["repair"]


async def test_samples_tick_nothing_and_hiding_is_for_everyone(made, monkeypatch):  # noqa: F811
    tid, h = await _new(made, demo_data=True)
    clerk = uuid.uuid4()
    await _exec(tid, "INSERT INTO users (id, tenant_id, username, full_name, role, is_active, password_hash) VALUES (:i, :t, :n, 'كاشير', 'cashier', true, 'x')",
                i=clerk, n=f"clerk_{clerk.hex[:8]}")
    ch = {"Authorization": "Bearer " + create_access_token({"sub": str(clerk), "role": "cashier", "username": "x", "tid": str(tid)})}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        body = (await c.get("/platform/first-steps", headers=h)).json()
        assert body["show"] and body["products"] == 0 and _done(body) == []
        monkeypatch.setattr(settings, "MIZAN_MODE", "lan")  # an installed copy has no public site to publish
        assert "website" not in [s["id"] for s in (await c.get("/platform/first-steps", headers=h)).json()["steps"]]
        assert (await c.get("/platform/first-steps", headers=ch)).status_code == 403
        assert (await c.post("/platform/first-steps/hide", headers=ch)).status_code == 403
        assert (await c.post("/platform/first-steps/hide", headers=h)).status_code == 204
        assert not (await c.get("/platform/first-steps", headers=h)).json()["show"]
