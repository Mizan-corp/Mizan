"""The restaurant the tests work in."""
import uuid

import pytest

from app.activities.general.modules.inventory.models import Warehouse
from app.db.base import AsyncSessionLocal, engine
from app.framework.features import WorkspaceChoice
from app.platform.tenancy.context import current_tenant_id
from tests.test_route_security_sweep import _user, _workspace


@pytest.fixture
async def shop():
    """A workspace with two branches and its manager; Tables and More stations are on in the first branch only."""
    await engine.dispose()
    tid = await _workspace()
    here, there = uuid.uuid4(), uuid.uuid4()
    async with AsyncSessionLocal() as db:
        db.add_all([Warehouse(id=here, tenant_id=tid, code="A", name="فرع المعادي"), Warehouse(id=there, tenant_id=tid, code="B", name="فرع الدقي")])
        await db.flush()
        db.add_all(WorkspaceChoice(tenant_id=tid, name=f"restaurant.{f}", place_id=here, value="on") for f in ("tables", "stations"))
        await db.commit()
    yield {"id": tid, "here": str(here), "there": str(there), "h": await _user(tid, "admin")}
    current_tenant_id.set(None)
    await engine.dispose()
