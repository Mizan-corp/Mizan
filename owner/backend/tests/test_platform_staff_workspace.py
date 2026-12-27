"""An owner can delete the workspace that held a platform admin's old login (v174, ADR-022): platform staff have
accounts of their own, which stay."""
import os
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from app.db.base import AsyncSessionLocal
from tests.test_layout_studio import client, fresh_engine, login, make_owner  # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


async def _sql(statement: str, **params):
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        result = await db.execute(text(statement), params)
        rows = result.all() if result.returns_rows else None
        await db.commit()
        return rows


async def test_deleting_the_workspace_keeps_the_staff_account():
    owner, tenant = await make_owner()
    person = uuid.uuid4()
    await _sql("UPDATE tenants SET trial_ends_at = :past WHERE id = :t", past=datetime.now(UTC) - timedelta(days=30), t=tenant.id)
    await _sql("INSERT INTO users (id, tenant_id, username, full_name, role, is_superadmin, is_active, password_hash) "
               "VALUES (:u, :t, :name, 'Platform admin', 'admin', true, true, 'x')", u=person, t=tenant.id, name=f"staff-{person.hex[:8]}")
    await _sql("INSERT INTO platform_staff (id, username, full_name, password_hash) VALUES (:u, :name, 'Platform admin', 'x')",
               u=person, name=f"staff-{person.hex[:8]}")
    await _sql("INSERT INTO admin_two_step (user_id) VALUES (:u)", u=person)
    try:
        headers = await login(owner)
        async with client() as c:
            answer = await c.delete(f"/account/workspaces/{tenant.id}", headers=headers, params={"confirm": tenant.name})
        left = [len(await _sql(f"SELECT 1 FROM {table} WHERE {key} = :u", u=person))
                for table, key in (("users", "id"), ("platform_staff", "id"), ("admin_two_step", "user_id"))]
        assert (answer.status_code, left) == (204, [0, 1, 1]), answer.text
    finally:
        await _sql("DELETE FROM platform_staff WHERE id = :u", u=person)
