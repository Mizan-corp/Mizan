"""At an address a workspace had before, the app still finds it and its staff still sign in: a till there
may hold sales to send (platform/tenancy/addresses.py)."""
import os
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.db.base import AsyncSessionLocal
from app.platform.auth.models.user import User
from app.platform.auth.security import hash_password
from app.platform.tenancy.addresses import is_taken, moved_workspace
from app.platform.tenancy.models import Tenant
from main import app

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture(autouse=True)
async def fresh_engine():
    from app.db.base import engine

    await engine.dispose()
    yield
    await engine.dispose()


async def test_the_old_address_finds_the_workspace_and_a_custom_domain_is_untouched():
    tag = uuid.uuid4().hex[:8]
    old, new, domain, tid = f"was-{tag}", f"now-{tag}", f"erp-{tag}.example.com", uuid.uuid4()
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        db.add(Tenant(id=tid, name="Moved", slug=old, custom_domain=domain, plan="trial"))
        await db.flush()
        db.add(User(id=uuid.uuid4(), tenant_id=tid, username="cashier", full_name="C", role="admin",
                    permissions=["*"], password_hash=hash_password("Pass12345!")))
        await db.commit()
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            async def seen(name):
                r = await c.get(f"/tenants/resolve/{name}")
                return (r.json()["slug"], r.json()["moved"], r.json()["id"]) if r.status_code == 200 else r.status_code

            assert await seen(old) == (old, False, str(tid))
            async with AsyncSessionLocal() as db:
                await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
                (await db.get(Tenant, tid)).slug = new
                await db.commit()
            assert await seen(old) == (new, True, str(tid))
            assert await seen(new) == (new, False, str(tid))
            assert await seen(domain) == (new, False, str(tid))
            assert await seen(f"never-{tag}") == 404
            for slug, status in ((old, 200), (new, 200), (f"never-{tag}", 401)):
                r = await c.post("/auth/login", json={"username": "cashier", "password": "Pass12345!", "tenant_slug": slug})
                assert r.status_code == status, (slug, r.text)
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await db.execute(text("DELETE FROM tenants WHERE id = :t"), {"t": tid})
            await db.commit()


async def test_names_are_isolated_and_still_found_from_another_workspace():
    """As the app's own database role, bound to one workspace: it can't list another's names, and asking
    whose one name is still answers, without leaving the isolation off afterwards."""
    tag = uuid.uuid4().hex[:8]
    a, b = uuid.uuid4(), uuid.uuid4()
    async with AsyncSessionLocal() as db:
        db.add_all([Tenant(id=a, name="A", slug=f"a-{tag}", plan="trial"), Tenant(id=b, name="B", slug=f"b-{tag}", plan="trial")])
        await db.flush()
        (await db.get(Tenant, b)).slug = f"b2-{tag}"
        await db.flush()
        await db.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(a)})
        await db.execute(text("SELECT set_config('app.bypass', 'off', true)"))
        await db.execute(text("SET LOCAL ROLE mizan_app"))

        async def listed():
            return set((await db.scalars(text("SELECT slug FROM workspace_addresses WHERE slug LIKE :l"), {"l": f"%-{tag}"})).all())

        assert await listed() == {f"a-{tag}"}
        assert await is_taken(db, f"b-{tag}") and await is_taken(db, f"b-{tag}", by_other_than=a)
        assert not await is_taken(db, f"b-{tag}", by_other_than=b) and not await is_taken(db, f"free-{tag}")
        assert (await moved_workspace(db, f"b-{tag}")).id == b
        await db.execute(text("UPDATE tenants SET slug = :s WHERE id = :t"), {"s": f"a2-{tag}", "t": a})
        assert await listed() == {f"a-{tag}", f"a2-{tag}"}
        await db.rollback()
