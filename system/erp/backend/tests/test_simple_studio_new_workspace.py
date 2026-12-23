"""The Simple Studio is on by default for new workspaces (ADR-017 D6): `create_workspace` writes the
opt-in row, so a new workspace has the Simple Studio with no server setting, while a workspace
made before (no row) stays as it was. Real, migrated Postgres (DATABASE_URL)."""
import json
import os
import uuid
from unittest.mock import patch

import pytest
from sqlalchemy import delete, select, text

from app.models.registry import load_all_models

load_all_models()

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


async def test_a_new_workspace_has_the_simple_studio_and_an_older_one_does_not():
    from app.db.base import AsyncSessionLocal, engine
    from app.platform.settings.models import StoreSetting
    from app.platform.site import simple_flag
    from app.platform.tenancy.context import bind_tenant, current_tenant_id
    from app.platform.tenancy.models import Tenant
    from app.platform.tenancy.service import create_workspace

    await engine.dispose()
    current_tenant_id.set(None)
    older = uuid.uuid4()
    created = [older]
    try:
        with patch.object(simple_flag.settings, "SIMPLE_STUDIO_WORKSPACES", ""):
            async with AsyncSessionLocal() as db:
                await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
                db.add(Tenant(id=older, name="Older", slug=f"older-{older.hex[:8]}", status="active"))
                await db.commit()
            async with AsyncSessionLocal() as db:
                tenant, _ = await create_workspace(
                    db, name=f"New {uuid.uuid4().hex[:6]}", sector="retail", scale="small",
                    admin_username=f"new_{uuid.uuid4().hex[:8]}", admin_full_name="Owner",
                    admin_password_hash="x", demo_data=False)
                await db.commit()
                created.append(tenant.id)
            async with AsyncSessionLocal() as db:
                await bind_tenant(db, tenant.id)
                raw = await db.scalar(select(StoreSetting.value).where(StoreSetting.key == simple_flag.OPT_IN_KEY))
                assert json.loads(raw) == {"enabled": True}
                assert await simple_flag.simple_studio_enabled(db, tenant.id)
            async with AsyncSessionLocal() as db:
                await bind_tenant(db, older)
                assert await db.scalar(select(StoreSetting.value).where(StoreSetting.key == simple_flag.OPT_IN_KEY)) is None
                assert not await simple_flag.simple_studio_enabled(db, older)
    finally:
        current_tenant_id.set(None)
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await db.execute(delete(Tenant).where(Tenant.id.in_(created)))
            await db.commit()
        await engine.dispose()
