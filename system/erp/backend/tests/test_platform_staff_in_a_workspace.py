"""Platform staff have accounts of their own (ADR-022, v174). The workspace login a platform admin had before is
an ordinary one: its workspace manages it, and it opens nothing beyond that workspace."""
import os
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.core.config import settings
from app.db.base import AsyncSessionLocal
from app.platform.auth.models.user import User
from app.platform.auth.services.auth import issue_token
from app.platform.tenancy.models import Tenant
from main import app
from tests.conftest import give_roles

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture(autouse=True)
async def fresh_engine():
    from app.db.base import engine

    await engine.dispose()
    yield
    await engine.dispose()


async def _workspace(**staff) -> tuple[User, User]:
    """A workspace with its admin, who manages its users, and a platform admin's login."""
    tag = uuid.uuid4().hex[:8]
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        tenant = Tenant(id=uuid.uuid4(), name=f"Clinic {tag}", slug=f"clinic-{tag}")
        db.add(tenant)
        await db.flush()
        admin = User(id=uuid.uuid4(), tenant_id=tenant.id, username=f"admin-{tag}", full_name="Clinic admin", role="admin",
                     permissions=["*"], password_hash="x")
        platform = User(id=uuid.uuid4(), tenant_id=tenant.id, username=f"staff-{tag}", full_name="Platform admin",
                        permissions=["*"], password_hash="untouched", **staff)
        db.add_all([admin, platform])
        await give_roles(db)
        await db.commit()
        return admin, platform


def _bearer(user: User) -> dict:
    return {"Authorization": f"Bearer {issue_token(user)['access_token']}"}


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_the_old_flag_gives_an_erp_session_nothing():
    """`is_superadmin` stays on old logins for one release, unread: it opens no suspended workspace, and nothing
    in the ERP acts on every workspace."""
    _admin, old = await _workspace(is_superadmin=True, role="superadmin")
    async with _client() as c:
        me = await c.get("/auth/me", headers=_bearer(old))
        assert me.status_code == 200 and "is_superadmin" not in me.json()
        for path in ("/modules/automation/run/measure_storage", "/modules/automation/run-all"):
            assert (await c.post(path, headers=_bearer(old))).status_code in (404, 405)
        assert (await c.get("/settings/layout-studio/activities", headers=_bearer(old))).status_code == 404
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await db.execute(text("UPDATE tenants SET status = 'suspended' WHERE id = :t"), {"t": old.tenant_id})
            await db.commit()
        assert (await c.get("/auth/me", headers=_bearer(old))).status_code == 403


async def test_the_workspace_manages_an_old_staff_login_like_any_other():
    admin, old = await _workspace(is_superadmin=True, role="admin")
    async with _client() as c:
        assert (await c.post(f"/users/{old.id}/reset-password", headers=_bearer(admin), json={"new_password": "Another-one-9!"})).status_code == 204
        assert (await c.delete(f"/users/{old.id}", headers=_bearer(admin))).status_code == 204


async def test_the_scheduler_still_runs_jobs(monkeypatch):
    monkeypatch.setattr(settings, "CRON_SECRET", "the-scheduler")
    async with _client() as c:
        url = "/modules/automation/cron/cleanup_system_stale_data"
        assert (await c.post(url, headers={"X-Cron-Secret": "the-scheduler"})).status_code == 200
        assert (await c.post(url, headers={"X-Cron-Secret": "wrong"})).status_code == 403
