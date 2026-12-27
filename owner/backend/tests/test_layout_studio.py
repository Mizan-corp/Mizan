"""Layout Studio in the owner panel: the owner edits their workspace's per-role layout
(draft → publish → reset) through /account/workspaces/{id}/layout."""
import os
import uuid

import pytest
from httpx import ASGITransport, AsyncClient

from app.db.base import AsyncSessionLocal
from app.framework.screens import catalogue
from app.platform.auth.models.owner import OwnerAccount
from app.platform.auth.models.user import User
from app.platform.auth.security import hash_password
from app.platform.permissions.models import SysRole
from app.platform.tenancy.models import Tenant
from main import app
from tests.sessions import open_session

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture(autouse=True)
async def fresh_engine():
    from app.db.base import engine

    await engine.dispose()
    yield
    await engine.dispose()


def client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def erp_login_client() -> AsyncClient:
    from fastapi import FastAPI

    from app.platform.auth.routes import owner_login as owner_login

    erp = FastAPI()
    erp.include_router(owner_login.router)
    erp.dependency_overrides[owner_login.login_limiter] = lambda: None
    return AsyncClient(transport=ASGITransport(app=erp), base_url="http://test")


async def make_owner(password: str = "secret123") -> tuple[OwnerAccount, Tenant]:
    async with AsyncSessionLocal() as db:
        from sqlalchemy import text

        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        tag = uuid.uuid4().hex[:8]
        owner = OwnerAccount(id=uuid.uuid4(), login=f"lay-{tag}", full_name="Layout Owner", password_hash=hash_password(password))
        db.add(owner)
        await db.flush()
        tenant = Tenant(id=uuid.uuid4(), name=f"Layout WS {tag}", slug=f"layout-ws-{tag}", plan="trial", owner_account_id=owner.id)
        db.add(tenant)
        await db.flush()  # insert the tenant before the user (no ORM FK; flush order is not guaranteed)
        db.add(User(id=uuid.uuid4(), tenant_id=tenant.id, username=f"lay-{tag}", full_name="Layout Owner", role="admin",
                    permissions=["*"], password_hash=owner.password_hash, owner_account_id=owner.id))
        if (await db.execute(text("SELECT 1 FROM sys_roles WHERE tenant_id IS NULL AND code = 'manager'"))).first() is None:
            db.add(SysRole(id=uuid.uuid4(), tenant_id=None, code="manager", name="مشرف", name_en="Manager", is_system=True))
        await db.commit()
        return owner, tenant


async def login(owner: OwnerAccount, password: str = "secret123") -> dict:
    async with erp_login_client() as erp:
        r = await erp.post("/account/login", json={"login": owner.login, "password": password})
    assert r.status_code == 200 and "exchange" in r.json(), r.text
    async with client() as c:
        return await open_session(c, r.json()["exchange"])


def a_draft() -> dict:
    screen = next(iter(catalogue()[0]))
    return {"menu": [{"id": "g1", "label": "الرئيسية", "items": [{"screen": screen}]}]}


async def test_owner_draft_publish_reset_cycle():
    owner, tenant = await make_owner()
    h = await login(owner)
    base = f"/account/workspaces/{tenant.id}/layout"
    async with client() as c:
        roles = await c.get(f"{base}/roles", headers=h)
        assert roles.status_code == 200 and any(r["code"] == "manager" for r in roles.json())

        r = await c.get(base, params={"role": "manager"}, headers=h)
        assert r.status_code == 200, r.text
        state = r.json()
        assert state["draft"] is None and state["published"] is None
        assert state["defaults"] and state["effective"] == state["defaults"]
        assert state["library"]["screens"] and state["workspace"]["name"] == tenant.name

        draft = a_draft()
        r = await c.put(f"{base}/draft", params={"role": "manager"}, json={"layout": draft}, headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["draft"]["menu"][0]["label"] == "الرئيسية"
        assert r.json()["effective"] == state["defaults"]  # a draft changes nothing live

        r = await c.post(f"{base}/publish", params={"role": "manager"}, headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["published"]["menu"][0]["label"] == "الرئيسية"
        assert r.json()["draft"] is None
        assert r.json()["effective"]["menu"][0]["label"] == "الرئيسية"

        assert (await c.post(f"{base}/publish", params={"role": "manager"}, headers=h)).status_code == 409

        r = await c.post(f"{base}/reset", params={"role": "manager"}, headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["published"] is None and r.json()["effective"] == state["defaults"]


async def test_draft_validation_and_scope():
    owner, tenant = await make_owner()
    h = await login(owner)
    base = f"/account/workspaces/{tenant.id}/layout"
    async with client() as c:
        bad = {"menu": [{"id": "g1", "label": "x", "items": [{"screen": "no.such.screen"}]}]}
        assert (await c.put(f"{base}/draft", params={"role": "manager"}, json={"layout": bad}, headers=h)).status_code == 422
        assert (await c.get(base, params={"role": "wizard"}, headers=h)).status_code == 404

        other, _ = await make_owner()
        assert (await c.get(base, params={"role": "manager"}, headers=await login(other))).status_code == 404
        assert (await c.get(base, params={"role": "manager"})).status_code == 401
