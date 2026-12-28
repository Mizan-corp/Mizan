"""Workspaces of the removed activity prototypes keep opening (ADR-023, migration v175).

The migration moves them to `general` (field maintenance to `electronics`), takes the removed
modules out of their lists and the removed permissions out of roles, and records what it changed.
A list that still names a removed module (a licence issued earlier, a restored backup) is read
without it. The workspace tests run on a real, migrated Postgres (DATABASE_URL)."""
import json
import os
import re
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.catalog import activities, canonical_activity, canonical_modules, legacy_activities, removed_modules
from app.db.base import AsyncSessionLocal
from app.db.migrate import _execute_script
from app.db.migrations import MIGRATIONS
from app.framework.loader import manifest_index
from app.platform.auth.models.user import User
from app.platform.auth.security import create_access_token, hash_password
from app.platform.permissions.access import all_permissions
from app.platform.tenancy.context import current_tenant_id
from app.platform.tenancy.models import Tenant
from main import app
from tests.conftest import give_roles

needs_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")
V175 = dict(MIGRATIONS)["v175_remove_activity_prototypes"]
BASE = ["core", "site", "contacts", "inventory", "operations", "sales", "purchases", "finance", "pos", "hr"]
GONE_PERMISSIONS = ["mfg.view", "prn.jobs.create", "helpdesk:work:view", "helpdesk:cost:manage", "helpdesk:selling:manage"]


@pytest.fixture(autouse=True)
async def fresh_engine():
    from app.db.base import engine

    await engine.dispose()
    yield
    current_tenant_id.set(None)
    await engine.dispose()


# ── the lists (no database) ────────────────────────────────────────────────────────────────────

# The hospital prototypes, removed after v175 ran. They were on from 7 to 14 November 2026, so a list may still
# name one: it is read without it.
HOSPITAL = {
    "admissions", "appointments", "beds", "consultation", "electronic_prescriptions", "emergency", "emr",
    "equipment_maintenance", "facility_management", "health_insurance", "hospital_analytics", "hospital_pharmacy",
    "laboratory", "medical_accounting", "medical_billing", "medical_staff", "medical_supplies", "medical_workforce",
    "nursing", "patient_identity", "patient_notifications", "patient_portal", "radiology", "surgery", "telemedicine",
}


def _array_after(marker: str) -> set[str]:
    """The ids of the ARRAY literal that ends with `marker` in v175."""
    return set(re.findall(r"'([\w.:-]+)'", V175[:V175.index(marker)].rsplit("ARRAY[", 1)[1]))


def test_a_removed_module_or_activity_is_not_a_current_one():
    assert not removed_modules() & set(manifest_index())
    assert not set(legacy_activities()) & set(activities())
    assert set(legacy_activities().values()) <= set(activities())
    assert canonical_activity("travel") == "general" and canonical_activity("law_firm") == "general"
    assert canonical_activity("maintenance") == canonical_activity("field_service") == "electronics"


def test_a_list_that_names_a_removed_module_is_read_without_it():
    assert canonical_modules(["core", "travel", "pos", "cst", "hot_pms", "healthcare_clinic"]) == ["core", "pos", "clinic"]
    assert canonical_modules(["clinic", *HOSPITAL, "hlt_emr"]) == ["clinic"]


def test_the_migration_and_the_catalogue_name_the_same_ids():
    # field_service is the one with a successor: a list that names it is read as `repairs`.
    since = HOSPITAL | {m for m in removed_modules() if m.startswith("hlt_")}
    assert _array_after("]::text[] AS modules") == (removed_modules() - since) | {"field_service"}
    assert HOSPITAL <= removed_modules()
    assert canonical_modules(["core", "field_service"]) == ["core", "repairs"]
    assert _array_after("]::text[] AS activities") == set(legacy_activities())
    gone = _array_after("]::text[] AS ids")
    assert len(gone) == 30 and set(GONE_PERMISSIONS) <= gone
    assert not gone & set(all_permissions()), "a permission v175 takes from roles is declared again"


# ── workspaces ─────────────────────────────────────────────────────────────────────────────────

async def _workspace(sector: str, modules: list[str]) -> tuple[uuid.UUID, dict]:
    tid = uuid.uuid4()
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        s.add(Tenant(id=tid, name=f"Old {sector}", slug=f"old-{tid.hex[:10]}", status="active", sector=sector,
                     business_type=sector, active_modules=modules))
        await s.flush()
        u = User(id=uuid.uuid4(), tenant_id=tid, username=f"u{tid.hex[:10]}", full_name="مالك", role="admin",
                 is_manager=True, password_hash=hash_password("Old-pass-123"))
        s.add(u)
        await give_roles(s)
        await s.commit()
    current_tenant_id.set(None)
    return tid, {"Authorization": f"Bearer {create_access_token({'sub': str(u.id), 'role': u.role, 'username': u.username, 'tid': str(tid)})}"}


async def _run_v175() -> None:
    from app.db.base import engine

    async with engine.begin() as conn:
        await _execute_script(conn, V175)


async def _one(sql: str, **params):
    async with AsyncSessionLocal() as s:
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        return (await s.execute(text(sql), params)).mappings().first()


async def _open(headers: dict) -> dict:
    """What the app asks for when a workspace opens; each answers 200."""
    out = {}
    async with AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test") as c:
        for path in ("/auth/me", "/platform/me/tenant", "/settings/workspace-profile", "/settings/screens", "/modules",
                     "/products", "/customers", "/sales", "/modules/retention"):
            r = await c.get(path, headers=headers)
            assert r.status_code == 200, f"{path}: {r.status_code} {r.text[:200]}"
            out[path] = r.json()
    current_tenant_id.set(None)
    return out


def _paths(screens: dict) -> set[str]:
    return {i["path"] for g in screens["menu"] for i in g["items"]}


# (sector, modules) before → (sector, modules) after, and a screen its menu must have.
CASES = {
    "travel": ("travel", [*BASE, "travel"], "general", BASE, "/customers"),
    "wholesale": ("wholesale", [*BASE, "wholesale"], "general", BASE, "/purchases"),
    "an old id": ("law_firm", [*BASE, "law"], "general", BASE, "/customers"),
    "a hotel keeps its restaurant": ("hotel", [*BASE, "hospitality", "restaurant"], "general", [*BASE, "restaurant"],
                                     "/restaurant/tables"),
    "field maintenance": ("maintenance", [*BASE, "field_service", "helpdesk"], "electronics",
                          [*BASE, "helpdesk", "website", "repairs"], "/helpdesk"),
    "a shop that added one": ("retail", [*BASE, "ecommerce"], "retail", BASE, "/pos"),
    "restaurant": ("restaurant", [*BASE, "restaurant"], "restaurant", [*BASE, "restaurant"], "/restaurant/tables"),
    "nothing but the prototype": ("travel", ["travel"], "general", [], "/customers"),
}


@needs_db
@pytest.mark.parametrize("case", CASES)
async def test_the_migration_moves_a_workspace_and_it_opens(case):
    sector, modules, sector_after, modules_after, screen = CASES[case]
    tid, headers = await _workspace(sector, modules)
    await _run_v175()

    row = await _one("SELECT sector, business_type, active_modules FROM tenants WHERE id = :t", t=tid)
    assert (row["sector"], row["business_type"], row["active_modules"]) == (sector_after, sector_after, modules_after)
    out = await _open(headers)
    assert out["/platform/me/tenant"]["sector"] == sector_after
    assert not removed_modules() & set(out["/modules"]["active_modules"])
    if sector_after == "general":  # the app names a workspace after its preset when its activity has no badge
        assert out["/modules"]["active_preset"] == "general"
    screens = out["/settings/screens"]
    assert screen in _paths(screens) | {screens["home"]}

    logged = await _one("SELECT details FROM audit_log WHERE tenant_id = :t AND action_type = 'prototypes_removed'", t=tid)
    change = await _one("SELECT from_activity, to_activity, status FROM activity_changes WHERE tenant_id = :t", t=tid)
    if (sector, modules) == (sector_after, modules_after):
        assert logged is None and change is None, "a workspace the removal doesn't touch"
        return
    assert json.loads(logged["details"]) == {"activity_before": sector, "activity_after": sector_after,
                                             "modules_before": modules, "modules_after": modules_after}
    assert (tuple(change.values()) if change else None) == (
        (sector, sector_after, "applied") if sector != sector_after else None)

    await _run_v175()  # nothing left to do: the same workspace, no second record
    again = await _one("SELECT count(*) AS n FROM audit_log WHERE tenant_id = :t AND action_type = 'prototypes_removed'", t=tid)
    assert again["n"] == 1


@needs_db
async def test_a_workspace_the_migration_never_saw_still_opens():
    """A restored backup: the activity and the module are still named, and neither exists."""
    _, headers = await _workspace("travel", ["core", "pos", "travel"])
    out = await _open(headers)
    assert "travel" not in out["/modules"]["active_modules"]
    assert "/pos" in _paths(out["/settings/screens"])


@needs_db
async def test_roles_lose_the_removed_permissions_and_can_be_edited_again():
    tid, headers = await _workspace("manufacturing", [*BASE, "manufacturing"])
    role = uuid.uuid4()
    async with AsyncSessionLocal() as s:
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        await s.execute(text("INSERT INTO sys_roles (id, tenant_id, code, name, name_en, is_system, is_clinical, grants) "
                             "VALUES (:id, :t, :c, 'إنتاج', 'Production', false, false, CAST(:g AS jsonb))"),
                        {"id": role, "t": tid, "c": f"ws-{role.hex[:8]}", "g": json.dumps(["sales", *GONE_PERMISSIONS, "helpdesk:view"])})
        await s.commit()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        r = await c.put(f"/authz/access/roles/{role}", headers=headers, json={"name": "الإنتاج"})
        assert r.status_code == 403, "a role holding an unknown permission is above everyone's own"
        await _run_v175()
        assert (await _one("SELECT grants FROM sys_roles WHERE id = :r", r=role))["grants"] == ["sales", "helpdesk:view"]
        r = await c.put(f"/authz/access/roles/{role}", headers=headers, json={"name": "الإنتاج"})
        assert r.status_code == 200, r.text


@needs_db
async def test_kept_data_of_a_removed_module_is_never_recorded_as_purged():
    from app.framework.composition import purge_due

    tid, _ = await _workspace("travel", BASE)
    async with AsyncSessionLocal() as s:
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        await s.execute(text("INSERT INTO module_retention (id, tenant_id, module_id, mode, purge_after) "
                             "VALUES (gen_random_uuid(), :t, 'travel', 'kept', now() - interval '1 day')"), {"t": tid})
        await s.commit()
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        await s.execute(text("SELECT set_config('app.bypass', 'on', false)"))
        await purge_due(s)
    assert (await _one("SELECT mode FROM module_retention WHERE tenant_id = :t", t=tid))["mode"] == "kept"


@needs_db
@pytest.mark.parametrize("sector, own, sector_after", [("travel", "travel", "general"), ("wholesale", "wholesale", "general"),
                                                       ("maintenance", "field_service", "electronics")])
async def test_an_on_site_update_with_an_older_licence_opens(sector, own, sector_after):
    """Every on-site update runs app.onprem.setup again, which gives the workspace the activity and
    modules of its licence: one issued before the removal still names the prototype."""
    from app.onprem.setup import create_workspace

    tid, headers = await _workspace(sector, [*BASE, own])
    await _run_v175()
    row = await _one("SELECT name, slug FROM tenants WHERE id = :t", t=tid)
    await create_workspace(
        {"workspace": {"id": str(tid), "name": row["name"], "slug": row["slug"], "sector": sector, "scale": "small",
                       "modules": [*BASE, own], "palette": {}},
         "mode": "desktop", "plan": "enterprise", "limits": {}},
        admin_username="unused", admin_password="unused-pass", admin_name="unused", demo=False)
    after = await _one("SELECT sector, active_modules FROM tenants WHERE id = :t", t=tid)
    assert after["sector"] == sector_after and not removed_modules() & set(after["active_modules"])
    assert ("repairs" in after["active_modules"]) == (own == "field_service")
    assert "/customers" in _paths((await _open(headers))["/settings/screens"])
