"""Deleting a workspace deletes its users, so one a platform admin signs in through is refused, by name."""
import os
import uuid

import pytest
from sqlalchemy import text

from app.db.base import AsyncSessionLocal
from tests.test_workspace_slugs import admin_headers, client, fresh_engine  # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


async def _sql(statement: str, **params):
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        result = await db.execute(text(statement), params)
        value = result.scalar() if result.returns_rows else None
        await db.commit()
        return value


async def test_a_workspace_with_platform_staff_is_not_deleted():
    tag = uuid.uuid4().hex[:6]
    headers = await admin_headers(tag)  # whose own login lives in plat-slugs-<tag>
    home = await _sql("SELECT id FROM tenants WHERE slug = :s", s=f"plat-slugs-{tag}")
    async with client() as c:
        refused = await c.delete(f"/admoon/tenants/{home}", headers=headers, params={"confirm": f"plat-slugs-{tag}"})
        assert await _sql("SELECT count(*) FROM users WHERE username = :u", u=f"plat-slugs-{tag}") == 1
        assert refused.status_code == 409 and f"plat-slugs-{tag}" in refused.json()["detail"], refused.text

        other = uuid.uuid4()
        await _sql("INSERT INTO tenants (id, name, slug, status) VALUES (:t, 'No staff', :s, 'active')", t=other, s=f"no-staff-{tag}")
        gone = await c.delete(f"/admoon/tenants/{other}", headers=headers, params={"confirm": f"no-staff-{tag}"})
        assert gone.status_code == 200, gone.text
        assert await _sql("SELECT count(*) FROM tenants WHERE id = :t", t=other) == 0
