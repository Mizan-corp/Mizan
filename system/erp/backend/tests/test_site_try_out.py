"""The try-out link from the ERP (platform/site/tryout_router.py): who gets one, for which shop, and that asking for it
writes nothing. What the link opens is in the website's test_tryout_pg.py."""
import json
import os
from unittest.mock import patch

import pytest

from app.core.config import settings
from app.models.registry import load_all_models
from app.platform.site import passes, tryout
from app.platform.tenancy.context import current_tenant_id, install_tenancy_events
from tests.test_reporting import _auth, _client, _sql
from tests.test_site_order_warehouse import _shop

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


async def _home(env, tree):
    slug = f"shop-{env['tenant_id'].hex[:8]}"
    await _sql(env, "INSERT INTO site_pages (id, tenant_id, slug, titles, kind, status, published_tree, is_home) VALUES"
                    " (gen_random_uuid(), :t, 'home', '{}', 'page', 'published', CAST(:tree AS jsonb), true)", t=env["tenant_id"], tree=json.dumps(tree))
    await _sql(env, "INSERT INTO site_activation (tenant_id, host, slug, page_path, enabled, allow_connected_data, theme) VALUES"
                    " (:t, :h, :s, 'home', true, false, '{}')", t=env["tenant_id"], h=f"{slug}-c.example", s=slug)
    return f"https://{slug}-c.example/_try/"


async def test_the_link_is_for_a_live_site_of_the_older_kind_and_whoever_designs_it():
    env = await _shop()
    admin, clerk = _auth(env["admin"], env["tenant_id"]), _auth(env["clerk"], env["tenant_id"])
    with patch.object(settings, "PUBLIC_SITE_HOST", "{slug}-c.example"):
        async with _client() as c:
            assert (await c.get("/site/try-out", headers=admin)).json() == {"offered": False}
            assert (await c.post("/site/try-out", headers=admin)).status_code == 409
            address = await _home(env, {"type": "section", "children": []})
            assert (await c.get("/site/try-out", headers=admin)).json() == {"offered": True}
            assert (await c.post("/site/try-out", headers=clerk)).status_code == 403
            link = (await c.post("/site/try-out", headers=admin)).json()
            assert link["minutes"] == 10 and link["url"].startswith(address)
            assert passes.read(link["url"].removeprefix(address), tryout.LINK).tenant_id == env["tenant_id"]
            await _sql(env, "UPDATE site_pages SET published_tree = '{\"schema\": 2}' WHERE tenant_id = :t", t=env["tenant_id"])
            assert (await c.get("/site/try-out", headers=admin)).json() == {"offered": False}, "already built from sections"


async def test_the_editors_preview_is_signed_for_the_editor_that_asks():
    env = await _shop()
    admin, clerk = _auth(env["admin"], env["tenant_id"]), _auth(env["clerk"], env["tenant_id"])
    with patch.object(settings, "PUBLIC_SITE_HOST", "{slug}-c.example"), patch.object(settings, "CORS_ORIGINS", ["https://allmizan.live"]):
        async with _client() as c:
            out = (await c.post("/site/preview", headers={**admin, "Origin": "https://allmizan.live"})).json()
            start, value = out["base"].rsplit("/", 1)
            assert start == f"https://shop-{env['tenant_id'].hex[:8]}-c.example/_preview" and out["minutes"] == 60
            assert passes.read(value, "preview") == passes.Pass(env["tenant_id"], "https://allmizan.live")
            for origin in ("https://evil.example", f"https://shop-{env['tenant_id'].hex[:8]}-c.example"):
                assert (await c.post("/site/preview", headers={**admin, "Origin": origin})).status_code == 400
            assert (await c.post("/site/preview", headers={**clerk, "Origin": "https://allmizan.live"})).status_code == 403
