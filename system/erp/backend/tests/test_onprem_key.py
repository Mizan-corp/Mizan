"""What a licence key changes on a shop's own computer. Its plan applies as soon as the key does. Its modules and
colours are for the first setup: an update runs setup again, and used to undo what the shop had chosen since."""
import os
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, text, update

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture
async def shop(tmp_path, monkeypatch):
    from app.core.config import settings
    from app.db.base import AsyncSessionLocal, engine
    from app.models.registry import load_all_models
    from app.onprem import licence, setup
    from app.platform.billing.plans import get_plan_limits
    from app.platform.licensing import keys
    from app.platform.tenancy.context import current_tenant_id
    from app.platform.tenancy.models import Tenant

    monkeypatch.setattr(settings, "MIZAN_DATA_DIR", str(tmp_path))
    load_all_models()
    setup.install_tenancy_events()  # as setup.run does
    await engine.dispose()
    tid = uuid.uuid4()

    @asynccontextmanager
    async def row():
        current_tenant_id.set(None)
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            yield await db.get(Tenant, tid)
            await db.commit()

    class Shop:
        @staticmethod
        def key(plan="trial", sector="retail", modules=("core", "pos", "inventory", "sales", "finance", "hr"), days=30, size=None):
            return keys.sign({"v": 1, "lid": str(uuid.uuid4()), "mode": "desktop", "plan": plan, "limits": get_plan_limits(plan),
                              "valid_until": (datetime.now(UTC) + timedelta(days=days)).isoformat(),
                              "workspace": {"id": str(tid), "name": "محل", "slug": f"key-{tid.hex[:8]}", "sector": sector, "size": size,
                                            "modules": list(modules), "palette": {"name": "mizan"}}})

        @staticmethod
        async def set_up(key):
            """The first setup, and what each update runs again."""
            payload = licence.accept_key(key)
            current_tenant_id.set(None)
            await setup.create_workspace(payload, admin_username=f"key_{tid.hex[:8]}", admin_password="Secret123!",
                                         admin_name="Owner", demo=False)

        workspace = staticmethod(row)

        @staticmethod
        async def served():
            from app.framework.activation import get_active_modules
            from app.platform.tenancy.context import bind_tenant

            async with AsyncSessionLocal() as db:
                await bind_tenant(db, tid)
                return await get_active_modules(db)

    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        db.add(Tenant(id=tid, name="x", slug=f"x-{tid.hex[:8]}", status="active"))
        await db.commit()
    yield Shop
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        await db.execute(delete(Tenant).where(Tenant.id == tid))
        await db.commit()
    await engine.dispose()


async def test_an_update_keeps_the_modules_and_colours_the_shop_chose(shop):
    await shop.set_up(shop.key())
    async with shop.workspace() as t:
        assert "hr" in t.active_modules and "accounting" not in t.active_modules  # the key's
        t.active_modules = [m for m in t.active_modules if m != "hr"] + ["accounting"]
        t.palette = {"name": "ocean"}
    await shop.set_up(shop.key("starter"))
    async with shop.workspace() as t:
        assert "accounting" in t.active_modules and "hr" not in t.active_modules
        assert (t.palette, t.plan) == ({"name": "ocean"}, "starter")
    # What the app and the till ask for (`GET /modules`), and what routes and events go by.
    served = await shop.served()
    assert "accounting" in served and "hr" not in served


async def test_a_changed_activity_still_reaches_the_shop_through_its_key(shop):
    await shop.set_up(shop.key())
    await shop.set_up(shop.key(sector="pharmacy", modules=("core", "pos", "inventory", "pharmacy")))
    async with shop.workspace() as t:
        assert t.sector == t.business_type == "pharmacy" and "pharmacy" in t.active_modules


RESTAURANT = {"sector": "restaurant", "modules": ("core", "pos", "sales", "inventory", "finance", "restaurant")}


async def test_the_size_in_the_key_is_for_the_first_setup_only(shop):
    from app.db.base import AsyncSessionLocal
    from app.framework.features import WorkspaceChoice, of_workspace
    from app.platform.tenancy.context import bind_tenant

    async def tables():
        async with shop.workspace() as t, AsyncSessionLocal() as db:
            await bind_tenant(db, t.id)
            return t.size, (await of_workspace(db)).anywhere("restaurant.tables")

    await shop.set_up(shop.key(**RESTAURANT, size="tables"))
    assert await tables() == ("tables", True)
    async with AsyncSessionLocal() as db, shop.workspace() as t:  # turned off since, by hand
        await bind_tenant(db, t.id)
        await db.execute(update(WorkspaceChoice).where(WorkspaceChoice.tenant_id == t.id, WorkspaceChoice.name == "restaurant.tables").values(value="off", source="hand"))
        await db.commit()
    await shop.set_up(shop.key("starter", **RESTAURANT, size="tables"))
    assert await tables() == ("tables", False)


@pytest.mark.parametrize("size", ["from_a_later_version", None])
async def test_a_size_this_version_does_not_know_never_stops_a_setup(shop, size):
    await shop.set_up(shop.key(**RESTAURANT, size=size))
    async with shop.workspace() as t:
        assert t.size is None and "restaurant" in t.active_modules


async def test_a_bigger_plan_raises_the_limits_without_an_update(shop):
    from app.onprem import licence
    from app.platform.billing.plans import get_plan_limits

    await shop.set_up(shop.key())
    licence.accept_key(shop.key("pro"))
    await licence.apply_plan()
    async with shop.workspace() as t:
        assert t.plan == "pro" and t.limits["max_users"] == get_plan_limits("pro")["max_users"]
        assert "hr" in t.active_modules


async def test_a_smaller_plan_or_an_ended_licence_hides_no_module(shop):
    """No plan holds a module, so none is taken away: a smaller plan lowers the limits, and an ended licence makes
    the whole shop read-only, which the app says (READ_ONLY_DETAIL and the licence banner)."""
    from app.onprem import licence
    from app.platform.billing.plans import get_plan_limits

    await shop.set_up(shop.key("pro"))
    before = await shop.served()
    licence.accept_key(shop.key("starter", modules=("core",), days=-1))
    await licence.apply_plan()
    async with shop.workspace() as t:
        assert t.plan == "starter" and t.limits["max_users"] == get_plan_limits("starter")["max_users"]
    assert await shop.served() == before
    assert licence.current()["status"] == "expired" and not licence.is_writable()


@pytest.mark.parametrize("call", ["typed in", "checked in"])
async def test_every_way_a_key_arrives_applies_its_plan(monkeypatch, call):
    from app.onprem import checkin, licence, server

    seen = []

    async def apply_plan():
        seen.append(call)

    async def check_in_once():
        return {"ok": True}

    monkeypatch.setattr(licence, "apply_plan", apply_plan)
    monkeypatch.setattr(licence, "accept_key", lambda key: {"valid_until": "2027-01-01T00:00:00+00:00"})
    monkeypatch.setattr(checkin, "check_in_once", check_in_once)
    if call == "typed in":
        await server.set_licence(server.LicenceKey(key="MZN1.something"), None)
    else:
        assert await server.check_in_now(None) == {"ok": True}
    assert seen == [call]
