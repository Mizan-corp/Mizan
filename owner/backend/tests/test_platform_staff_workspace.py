"""An owner can't delete the workspace a platform admin's login lives in: `users` goes with its workspace,
so the admin panel would lose that admin, their staff address and their authenticator."""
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


@pytest.mark.parametrize("is_superadmin, role", [(True, "admin"), (False, "superadmin")])
async def test_a_workspace_with_platform_staff_is_not_deleted(is_superadmin, role):
    owner, tenant = await make_owner()
    staff = uuid.uuid4()
    await _sql("UPDATE tenants SET trial_ends_at = :past WHERE id = :t", past=datetime.now(UTC) - timedelta(days=30), t=tenant.id)
    await _sql("INSERT INTO users (id, tenant_id, username, full_name, role, is_superadmin, is_active, password_hash) "
               "VALUES (:u, :t, :name, 'Platform admin', :role, :super, true, 'x')",
               u=staff, t=tenant.id, name=f"staff-{staff.hex[:8]}", role=role, super=is_superadmin)
    await _sql("INSERT INTO admin_two_step (user_id, email) VALUES (:u, 'staff@example.test')", u=staff)

    headers = await login(owner)
    async with client() as c:
        answer = await c.delete(f"/account/workspaces/{tenant.id}", headers=headers, params={"confirm": tenant.name})

    left = [len(await _sql(f"SELECT 1 FROM {table} WHERE {key} = :u", u=staff))
            for table, key in (("users", "id"), ("admin_two_step", "user_id"))]
    assert (answer.status_code, left) == (409, [1, 1]), "the platform admin went with the workspace"
    # The owner is told what to do, not that a platform admin's login is in there.
    assert answer.json()["detail"] == "لا يمكن حذف مساحة العمل هذه من هنا. تواصل مع دعم ميزان."
