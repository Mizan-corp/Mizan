"""The workspace's logo travels on the tenant payload every surface reads.

The owner uploads it once (POST /settings/upload-logo, which stores StoreSetting "logo_url"); the
sign-in page and the shell read it from the tenant payload rather than each fetching settings.
A workspace that has not uploaded one gets an empty value, and the surfaces fall back to the
workspace's own name or its initial, never to the platform's mark.
"""
import uuid

import main  # noqa: F401


async def test_the_resolved_tenant_carries_the_workspace_logo():
    from httpx import ASGITransport, AsyncClient
    from sqlalchemy import text

    from app.db.base import AsyncSessionLocal
    from app.platform.settings.models import StoreSetting
    from app.platform.tenancy.context import bind_tenant, current_tenant_id
    from app.platform.tenancy.models import Tenant

    tid = uuid.uuid4()
    slug = f"logo-{tid.hex[:8]}"
    async with AsyncSessionLocal() as db:
        db.add(Tenant(id=tid, name="Logo Co", slug=slug, status="active", sector="retail"))
        await db.commit()
    try:
        async with AsyncClient(transport=ASGITransport(app=main.app), base_url="http://test") as c:
            before = (await c.get(f"/tenants/resolve/{slug}")).json()
            # Nothing uploaded yet: the shell and the sign-in page show "L", not Mizan's mark.
            assert before["name"] == "Logo Co" and before["logo_url"] is None

            async with AsyncSessionLocal() as db:
                await bind_tenant(db, tid)
                db.add(StoreSetting(key="logo_url", value="/files/logo/abc.png"))
                await db.commit()
            current_tenant_id.set(None)

            after = (await c.get(f"/tenants/resolve/{slug}")).json()
            assert after["logo_url"] == "/files/logo/abc.png"
            assert after["login_config"]["logo_url"] == "/files/logo/abc.png"
    finally:
        current_tenant_id.set(None)
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await db.execute(text("DELETE FROM tenants WHERE id = :t"), {"t": tid})
            await db.commit()
