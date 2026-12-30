"""«اقفل الموقع» (platform/site/closing.py): who closes the site and opens it, and that it is written once and recorded.
What visitors then find is in the website's test_public_site_off_pg.py."""
import os

import pytest

from app.models.registry import load_all_models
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


async def test_whoever_has_the_sites_settings_closes_it_and_opens_it():
    env, other = await _shop(), await _shop()
    admin, clerk = _auth(env["admin"], env["tenant_id"]), _auth(env["clerk"], env["tenant_id"])
    async with _client() as c:
        assert (await c.get("/site/closed", headers=admin)).json() == {"closed": False}
        assert (await c.get("/site/closed", headers=clerk)).status_code == 403
        assert (await c.put("/site/closed", headers=clerk, json={"closed": True})).status_code == 403
        assert (await c.put("/site/closed", headers=admin, json={"closed": True, "for": "ever"})).status_code == 422
        for closed in (True, True, False):
            assert (await c.put("/site/closed", headers=admin, json={"closed": closed})).json() == {"closed": closed}
            assert (await c.get("/site/closed", headers=admin)).json() == {"closed": closed}
            assert (await c.get("/site/closed", headers=_auth(other["admin"], other["tenant_id"]))).json() == {"closed": False}
    rows = await _sql(env, "SELECT action_type FROM audit_log WHERE tenant_id = :t AND entity_type = 'site_closed' ORDER BY created_at", t=env["tenant_id"])
    assert [r[0] for r in rows] == ["close", "open"], "pressing it twice is one closing"
