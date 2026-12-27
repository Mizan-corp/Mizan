"""A platform admin's login lives in a workspace until platform staff have their own table (ADR-022).
That workspace's people can't change it, and an ERP session, a password alone, opens nothing that acts on
every workspace: only the admin panel's session, with its second step, does (E1-12)."""
import os
import re
import uuid

import pytest
from fastapi.routing import APIRoute
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.core.config import settings
from app.db.base import AsyncSessionLocal
from app.dependencies import require_superadmin
from app.platform.auth.models.user import User
from app.platform.auth.services.auth import issue_token
from app.platform.tenancy.models import Tenant
from main import app
from tests.conftest import give_roles
from tests.route_sweep import dependency_calls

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


@pytest.mark.parametrize("staff", [{"is_superadmin": True, "role": "admin"}, {"is_superadmin": False, "role": "superadmin"}])
async def test_the_workspace_cannot_change_a_platform_admins_login(staff):
    admin, platform = await _workspace(**staff)
    async with _client() as c:
        answers = [
            await c.post(f"/users/{platform.id}/reset-password", headers=_bearer(admin), json={"new_password": "Taken-over-9!"}),
            await c.put(f"/users/{platform.id}", headers=_bearer(admin), json={"role": "cashier"}),
            await c.delete(f"/users/{platform.id}", headers=_bearer(admin)),
        ]
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        now = await db.get(User, platform.id)
        assert (now.password_hash, now.role, now.is_active) == ("untouched", staff["role"], True)
    assert [a.status_code for a in answers] == [403, 403, 403]
    assert "ميزان" in answers[0].json()["detail"] and "منصة" not in answers[0].json()["detail"]


def _platform_wide() -> list[tuple[str, str]]:
    return [(method, route.path) for route in app.routes if isinstance(route, APIRoute)
            and require_superadmin in dependency_calls(route.dependant) for method in sorted(route.methods)]


def test_every_platform_wide_route_asks_for_the_admin_panel():
    open_ = [route.path for route in app.routes if isinstance(route, APIRoute)
             and require_superadmin in dependency_calls(route.dependant)
             and "require_admin_panel" not in {getattr(c, "__name__", "") for c in dependency_calls(route.dependant)}]
    assert not open_


async def test_an_erp_session_opens_no_platform_wide_route():
    _admin, platform = await _workspace(is_superadmin=True, role="superadmin")
    routes = _platform_wide()
    assert len(routes) >= 8
    async with _client() as c:
        answers = {f"{method} {path}": (await c.request(
            method, re.sub(r"\{job_name\}", "measure_storage", path).replace("{activity_id}", "retail") + "?role=admin",
            headers=_bearer(platform), json={"layout": {}} if method == "PUT" else None)).status_code for method, path in routes}
    assert set(answers.values()) == {403}, answers


async def test_the_scheduler_still_runs_jobs(monkeypatch):
    monkeypatch.setattr(settings, "CRON_SECRET", "the-scheduler")
    async with _client() as c:
        url = "/modules/automation/cron/cleanup_system_stale_data"
        assert (await c.post(url, headers={"X-Cron-Secret": "the-scheduler"})).status_code == 200
        assert (await c.post(url, headers={"X-Cron-Secret": "wrong"})).status_code == 403
