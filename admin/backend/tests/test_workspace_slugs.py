"""The admin panel can't give a workspace a URL name that is a shop site's host (PUBLIC_SITE_HOST):
with shop sites at {slug}-c.allmizan.live, `shop-c` would live at the shop site of `shop`."""
import os
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.core.config import settings
from app.db.base import AsyncSessionLocal
from app.platform.tenancy.models import Tenant
from main import app
from tests.sessions import admin_session_headers, staff_member

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

SITE_HOST_EN = "This URL name is reserved for shop sites; choose another"


@pytest.fixture(autouse=True)
async def fresh_engine():
    from app.db.base import engine

    await engine.dispose()
    yield
    await engine.dispose()


@pytest.fixture
def shop_hosts(monkeypatch):
    monkeypatch.setattr(settings, "PUBLIC_SITE_HOST", "{slug}-c.allmizan.live")


def client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def admin_headers(tag: str) -> dict:
    return admin_session_headers(await staff_member(username=f"plat-slugs-{tag}"))


async def _forget(tag: str, login: str) -> None:
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        owners = "SELECT id FROM owner_accounts WHERE login = :l"
        await db.execute(text(f"DELETE FROM tenants WHERE owner_account_id IN ({owners}) OR slug = :home"),
                         {"l": login, "home": f"plat-slugs-{tag}"})
        await db.execute(text("DELETE FROM owner_accounts WHERE login = :l"), {"l": login})
        await db.commit()


async def test_creating_or_renaming_a_workspace_to_a_shop_host_is_refused(shop_hosts):
    tag = uuid.uuid4().hex[:6]
    h = await admin_headers(tag)
    login = f"slug-own-{tag}"
    body = {"company_name": f"Shop{tag} C", "sector": "retail", "owner_full_name": "Owner",
            "owner_username": login, "owner_password": "secret123"}
    try:
        async with client() as c:
            r = await c.post("/admoon/tenants", headers=h, json={**body, "slug": f"shop{tag}-c"})
            assert r.status_code == 422, r.text
            assert r.json()["detail"] == SITE_HOST_EN

            # Without a URL name, the one derived from "Shop<tag> C" skips the shop host.
            r = await c.post("/admoon/tenants", headers=h, json=body)
            assert r.status_code == 201, r.text
            tenant_id, slug = r.json()["id"], r.json()["slug"]
            assert slug == f"shop{tag}-c-2"

            r = await c.patch(f"/admoon/tenants/{tenant_id}", headers=h, json={"slug": f"other{tag}-c"})
            assert r.status_code == 422, r.text
            assert r.json()["detail"] == SITE_HOST_EN
            async with AsyncSessionLocal() as db:
                await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
                await db.execute(text("INSERT INTO site_activation (tenant_id, host, slug, page_path, enabled)"
                                      " VALUES (:t, :h, :s, 'home', true)"),
                                 {"t": tenant_id, "h": f"{slug}-c.allmizan.live", "s": slug})
                await db.commit()
            r = await c.patch(f"/admoon/tenants/{tenant_id}", headers=h, json={"slug": f"other{tag}-cc"})
            assert r.status_code == 200, r.text
            async with AsyncSessionLocal() as db:  # its site went along
                await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
                assert await db.scalar(text("SELECT host FROM site_activation WHERE tenant_id = :t"),
                                       {"t": tenant_id}) == f"other{tag}-cc-c.allmizan.live"
    finally:
        await _forget(tag, login)


async def test_a_name_whose_shop_site_is_another_workspaces_address_is_refused(shop_hosts):
    """The reverse case: `x` while a workspace `x-c` exists (made before the rule): x's shop site
    would be x-c's address. Creating or renaming to `x` is refused with the same message."""
    tag = uuid.uuid4().hex[:6]
    h = await admin_headers(tag)
    login = f"slug-rev-{tag}"
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        db.add(Tenant(id=uuid.uuid4(), name=f"Before the rule {tag}", slug=f"x{tag}-c"))
        await db.commit()
    body = {"company_name": f"X{tag}", "sector": "retail", "owner_full_name": "Owner",
            "owner_username": login, "owner_password": "secret123"}
    try:
        async with client() as c:
            r = await c.post("/admoon/tenants", headers=h, json={**body, "slug": f"x{tag}"})
            assert r.status_code == 422, r.text
            assert r.json()["detail"] == SITE_HOST_EN

            r = await c.post("/admoon/tenants", headers=h, json=body)  # derived from "X<tag>"
            assert r.status_code == 201, r.text
            tenant_id, slug = r.json()["id"], r.json()["slug"]
            assert slug == f"x{tag}-2"

            r = await c.patch(f"/admoon/tenants/{tenant_id}", headers=h, json={"slug": f"x{tag}"})
            assert r.status_code == 422 and r.json()["detail"] == SITE_HOST_EN, r.text
            r = await c.patch(f"/admoon/tenants/{tenant_id}", headers=h, json={"name": "Renamed", "slug": slug})
            assert r.status_code == 200, r.text  # keeping its own name
    finally:
        await _forget(tag, login)
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await db.execute(text("DELETE FROM tenants WHERE slug = :s"), {"s": f"x{tag}-c"})
            await db.commit()
