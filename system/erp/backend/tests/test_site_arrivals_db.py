"""What waits on the shop from its site (platform/site/arrivals.py) and what an order's ready WhatsApp message
needs, in the ERP, against the database. What a visitor's order, message or request sets off is in the
website's test_site_arrivals_pg.py."""
import os

import pytest

from app.models.registry import load_all_models
from app.platform.tenancy.context import current_tenant_id, install_tenancy_events
from tests.test_reporting import _auth, _client, _sql
from tests.test_site_order_warehouse import _order, _shop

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


async def _message(env):
    await _sql(env, "INSERT INTO site_pages (id, tenant_id, slug, titles, kind, status, draft_tree) VALUES"
                    " (gen_random_uuid(), :t, 'contact', '{}', 'page', 'draft', '{}') ON CONFLICT DO NOTHING", t=env["tenant_id"])
    await _sql(env, "INSERT INTO site_form_submissions (id, tenant_id, page_id, block_id, payload) SELECT gen_random_uuid(), :t, id,"
                    " 'n_form', '{\"message\": \"x\"}' FROM site_pages WHERE tenant_id = :t", t=env["tenant_id"])


async def test_the_menu_counts_what_waits_for_who_handles_it():
    env, other = await _shop(), await _shop()
    admin, clerk = _auth(env["admin"], env["tenant_id"]), _auth(env["clerk"], env["tenant_id"])
    first, _ = await _order(env, "mouse"), await _order(env, "cable")
    await _order(other, "mouse")
    await _message(env)
    async with _client() as c:
        assert (await c.get("/site/waiting", headers=admin)).json() == {"orders": 2, "messages": 1, "requests": 0}
        # The clerk handles orders only.
        assert (await c.get("/site/waiting", headers=clerk)).json() == {"orders": 2, "messages": 0, "requests": 0}
        await c.post("/site/orders/stock-warehouse", json={"create": True}, headers=admin)
        r = await c.post(f"/site/orders/{first}/status", json={"status": "confirmed"}, headers=admin)
        assert r.status_code == 200, r.text
        assert (await c.get("/site/waiting", headers=clerk)).json()["orders"] == 1, "taken on: it no longer waits"
        # Without the website module nothing of it is on the menu.
        await _sql(env, "UPDATE tenants SET active_modules = '[\"inventory\", \"sales\"]' WHERE id = :t", t=env["tenant_id"])
        assert (await c.get("/site/waiting", headers=admin)).json()["orders"] == 0


async def test_an_order_carries_what_its_ready_message_needs():
    env = await _shop()
    await _order(env, "mouse")
    async with _client() as c:
        out = (await c.get("/site/orders", headers=_auth(env["clerk"], env["tenant_id"]))).json()
    said = out["items"][0]["messages"]
    assert (said["whatsapp"], said["lang"], said["suggested"]) == ("201012345678", "ar", "order.received")
    assert "معاك Shop " in said["items"][0]["text"] and "this is Shop " in said["items"][0]["text_en"]
