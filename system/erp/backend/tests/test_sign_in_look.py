"""The sign-in page's look (`login_look`): one of three, chosen by who may change the settings, and told to
the page before anyone signs in. The page never lists the staff."""
import os

import pytest

from app.platform.settings.branding import SIGN_IN_LOOKS
from tests.test_c_stock_pur import _client, _env, _exec, _scalar, cleanup_db_connections  # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


async def test_the_look_is_one_of_three_and_the_page_is_told():
    env = await _env()
    slug = await _scalar(env, "SELECT slug FROM tenants WHERE id = :t", t=env["tenant_id"])

    async with _client() as c:
        async def told():
            r = await c.get(f"/tenants/resolve/{slug}")
            assert r.status_code == 200, r.text
            return r.json()["login_config"]["look"]

        async def choose(look, who="manager"):
            return (await c.put("/settings", json={"login_look": look}, headers=env["h"][who])).status_code

        assert await told() == "people"  # a shop that never chose
        for look in SIGN_IN_LOOKS:
            assert await choose(look) == 200
            assert await told() == look
        for wrong in ("names", "", None, ["card"]):
            assert await choose(wrong) == 422
        assert await choose("people", who="cashier") == 403
        assert await told() == "card"

        await _exec(env, "UPDATE store_settings SET value = 'gone' WHERE tenant_id = :t AND key = 'login_look'")
        assert await told() == "people"
