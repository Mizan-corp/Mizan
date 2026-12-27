"""An on-site install's name is saved as the owner wrote it. Setup used to save it JSON-encoded, so
the header and every printed invoice showed it in quotes; an update puts those right."""
import os
import uuid

import pytest
from sqlalchemy import delete, select, text

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.mark.parametrize("before, after", [
    (None, "محل الأمير"),
    ('"محل الأمير"', "محل الأمير"),
    ("الأمير للأدوات", "الأمير للأدوات"),
])
async def test_setup_saves_the_name_without_quotes_and_keeps_the_owners_own(before, after):
    from app.db.base import AsyncSessionLocal, engine
    from app.models.registry import load_all_models
    from app.onprem import setup
    from app.platform.settings.models import StoreSetting
    from app.platform.tenancy.context import current_tenant_id
    from app.platform.tenancy.models import Tenant

    load_all_models()
    setup.install_tenancy_events()  # as setup.run does
    await engine.dispose()
    current_tenant_id.set(None)
    tid = uuid.uuid4()
    payload = {"mode": "desktop", "plan": "enterprise", "limits": {}, "workspace": {
        "id": str(tid), "name": "محل الأمير", "slug": f"amir-{tid.hex[:8]}", "sector": "retail", "modules": ["core"]}}
    try:
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            db.add(Tenant(id=tid, name="x", slug=f"x-{tid.hex[:8]}", status="active"))
            await db.flush()
            if before is not None:
                db.add(StoreSetting(tenant_id=tid, key="store_name", value=before))
            await db.commit()
        await setup.create_workspace(payload, admin_username=f"amir_{tid.hex[:8]}", admin_password="Secret123!",
                                     admin_name="Owner", demo=False)
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            saved = dict((await db.execute(select(StoreSetting.key, StoreSetting.value).where(
                StoreSetting.tenant_id == tid, StoreSetting.key.in_(("store_name", "currency"))))).all())
        assert saved == {"store_name": after, "currency": "EGP"}
    finally:
        current_tenant_id.set(None)
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await db.execute(delete(Tenant).where(Tenant.id == tid))
            await db.commit()
        await engine.dispose()
