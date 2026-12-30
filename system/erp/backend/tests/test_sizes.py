"""Sizes of an activity (ADR-024 D8): what one may declare, what it turns on in a new shop, and that nothing asks it afterwards. On a shop's own
computer: `test_onprem_key.py`."""
import os
import re
import uuid
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select, text

from app.catalog import activities
from app.db.base import AsyncSessionLocal, engine
from app.framework import features, loader, sizes
from app.framework.features import WorkspaceChoice, of_workspace
from app.platform.licensing.services.licences import payload
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from app.platform.tenancy.models import Tenant
from app.platform.tenancy.service import create_workspace
from tests.test_features import at_base

needs_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
WORDS = {"name": "كبير", "name_en": "Big"}
# What may say the size: where it is picked, kept and shown. ADR-024: it has no power of its own.
MAY_SAY = {"framework/sizes.py", "platform/tenancy/service.py", "platform/tenancy/activity_change.py", "platform/licensing/services/licences.py", "onprem/setup.py"}


def test_what_the_activities_declare_is_right():
    assert not (wrong := sizes.problems()), "\n".join(wrong)


@pytest.mark.parametrize(("size", "says"), [
    ({"id": "Big One", **WORDS, "on": ["pos"]}, "the id must be"),
    ({"id": "small", **WORDS, "on": ["pos"]}, "used twice"),
    ({"id": "big", "name": "كبير", "on": ["pos"]}, "'name_en' is missing"),
    ({"id": "big", **WORDS, "on": []}, "names the modules"),
    ({"id": "big", **WORDS, "on": ["pos"], "extends": "small"}, "unknown key 'extends'"),
    ({"id": "big", **WORDS, "on": ["nothing"]}, "'nothing', which nothing declares"),
    ({"id": "big", **WORDS, "on": ["restaurant", "restaurant.nothing"]}, "'restaurant.nothing', which nothing declares"),
    ({"id": "big", **WORDS, "on": ["restaurant.tables"]}, "doesn't name its module"),
])
def test_a_wrong_size_is_said(monkeypatch, size, says):
    given = {**activities(), "restaurant": {**activities()["restaurant"], "sizes": [{"id": "small", **WORDS, "on": ["pos"]}, size]}}
    monkeypatch.setattr(sizes, "activities", lambda: given)
    assert any(says in p for p in sizes.problems()), sizes.problems()


def test_a_size_that_is_merged_stays():
    before = {a["id"]: a["sizes"] for a in at_base('"sizes": *\\[', "activity.json")}
    now = {a: sizes.of(a) for a in activities()}
    assert not (broken := sizes.broken_since(before, now)), "\n".join(broken)
    assert sizes.broken_since({"clinic": [{"id": "single"}], "gone": [{"id": "one"}]}, {"clinic": []}) == ["clinic/single: a size's id is for good"]


def test_nothing_asks_the_size_afterwards():
    said = {str(f.relative_to(loader.APP_DIR)) for f in Path(loader.APP_DIR).rglob("*.py") if re.search(r"\b[Tt]enant\.size\b", f.read_text(encoding="utf-8"))}
    assert said <= MAY_SAY, "a size is only for showing: ask features.of_workspace what is on"


def test_a_size_answers_for_every_feature_of_its_modules_and_no_others():
    theirs = {name for name, f in features.declared().features.items() if f.module == "restaurant"}
    for size, tables in (("tables", True), ("takeaway", False)):
        found = dict(sizes.effect("restaurant", size))
        assert set(found) == {"restaurant", *theirs} and found["restaurant.tables"] is tables and not found["restaurant.stations"]
    assert sizes.effect("restaurant", "nothing") == sizes.effect("retail", None) == []


def test_only_an_activity_with_a_choice_asks():
    assert [s["id"] for s in sizes.asked(["restaurant", "retail"])["restaurant"]] == ["tables", "takeaway"]
    assert "retail" not in sizes.asked(["restaurant", "retail"])


@pytest.fixture
async def new_shop():
    await engine.dispose()
    made = []

    async def make(sector: str, **more) -> Tenant:
        current_tenant_id.set(None)
        async with AsyncSessionLocal() as db:
            tag = uuid.uuid4().hex[:8]
            tenant, _ = await create_workspace(db, name=f"Size {tag}", sector=sector, scale="small", admin_username=f"size_{tag}",
                                               admin_full_name="Owner", admin_password_hash="x", **more)
            await db.commit()
            made.append(tenant.id)
            return tenant

    yield make
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        await db.execute(delete(Tenant).where(Tenant.id.in_(made)))
        await db.commit()
    await engine.dispose()


@needs_db
@pytest.mark.parametrize(("size", "kept", "tables"), [("tables", "tables", True), ("takeaway", "takeaway", False), (None, "tables", True)])
async def test_a_new_shop_starts_with_what_its_size_turns_on(new_shop, size, kept, tables):
    shop = await new_shop("restaurant", size=size)
    async with AsyncSessionLocal() as db:
        await bind_tenant(db, shop.id)
        branch = await db.scalar(text("SELECT id FROM warehouses WHERE tenant_id = :t"), {"t": shop.id})
        assert shop.size == kept and (await of_workspace(db)).has("restaurant.tables", branch) is tables
        rows = (await db.execute(select(WorkspaceChoice.name, WorkspaceChoice.value, WorkspaceChoice.source, WorkspaceChoice.place_id).where(WorkspaceChoice.tenant_id == shop.id))).all()
        assert {r.name: r.value for r in rows} == {name: "on" if on else "off" for name, on in sizes.effect("restaurant", kept) if "." in name}
        assert {(r.source, r.place_id) for r in rows} == {("size", shop.id)}


@needs_db
async def test_an_activity_without_sizes_writes_nothing(new_shop):
    shop = await new_shop("retail")
    async with AsyncSessionLocal() as db:
        await bind_tenant(db, shop.id)
        assert shop.size is None and not (await db.execute(select(WorkspaceChoice.name).where(WorkspaceChoice.tenant_id == shop.id))).all()
    for sector in ("retail", "restaurant"):
        with pytest.raises(HTTPException) as refused:
            await new_shop(sector, size="group")
        assert refused.value.status_code == 422


@needs_db
async def test_the_key_of_a_shop_on_its_own_computer_carries_the_size(new_shop):
    from app.platform.licensing.services.licences import ensure_licence

    shop = await new_shop("restaurant", size="takeaway", deployment_mode="desktop")
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        tenant = await db.get(Tenant, shop.id)
        assert (await payload(db, tenant, await ensure_licence(db, tenant)))["workspace"]["size"] == "takeaway"
