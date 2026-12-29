"""Turning a module on says what comes on with it, turning one off says what goes, and what happens to the data is what the
screen says (the features design's rules 2 and 4: off hides, never deletes; on brings what it needs, and says so first)."""
import os
import uuid

import pytest

from app.db.base import AsyncSessionLocal, engine
from app.platform.tenancy.context import current_tenant_id
from app.platform.tenancy.models import Tenant
from tests.test_ready_sales_pos import _client, _env, _sql

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")

CLINIC = "healthcare_clinic"


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


async def _shop(*modules: str) -> dict:
    env = await _env()
    async with AsyncSessionLocal() as s:
        (await s.get(Tenant, env["tid"])).active_modules = ["core", *modules]
        await s.commit()
    return env


async def _call(env, method: str, path: str, **body):
    async with _client() as c:
        r = await c.request(method, f"/modules{path}", headers=env["h"]["manager"], **({"json": body} if body else {}))
    assert r.status_code == 200, r.text
    return r.json()


async def _count(env, table: str) -> int:
    return (await _sql(env, f"SELECT count(*) FROM {table} WHERE tenant_id = :t", t=env["tid"]))[0][0]


async def _module(env, module: str) -> dict:
    return next(m for m in (await _call(env, "GET", ""))["catalog"] if m["id"] == module)


@pytest.mark.parametrize("on, module, comes", [
    ((), "sales", {"inventory", "contacts", "finance", "pos"}),
    (("inventory", "contacts"), "sales", {"finance", "pos"}),
    ((), "contacts", set()),
    # Sales came to need a module after this shop turned it on: whatever is turned on next brings it, so it is said there.
    (("sales", "pos", "finance"), "hr", {"inventory", "contacts"}),
])
async def test_what_comes_with_a_module_is_said_before_it_is_turned_on(on, module, comes):
    env = await _shop(*on)
    before = await _module(env, module)
    assert set(before["comes_with"]) == comes and len(before["comes_with"]) == len(comes)
    active = set((await _call(env, "GET", ""))["active_modules"])
    after = await _call(env, "POST", f"/{module}/toggle", enabled=True)
    assert set(after["active_modules"]) - active == {module} | comes
    assert (await _module(env, module))["comes_with"] == []


async def test_the_page_lists_what_is_finished_and_what_the_shop_has():
    """A clinic isn't open for sign-up yet: a pharmacy, its family, could add it but isn't shown it, while one that
    has it, or turned it off with its data kept, sees it. A clinic sees its own."""
    env = await _shop("core")

    async def on(sector: str) -> set:
        await _sql(env, "UPDATE tenants SET sector = :s WHERE id = :t", s=sector, t=env["tid"])
        catalog = (await _call(env, "GET", ""))["catalog"]
        assert all(m["installable"] or m["is_installed"] for m in catalog if m["listed"])
        return {m["id"] for m in catalog if m["listed"]}

    assert not {CLINIC, "restaurant", "pharmacy"} & await on("retail")
    assert CLINIC in await on("healthcare")
    first = await on("pharmacy")
    assert (await _module(env, CLINIC))["installable"] and CLINIC not in first and {"pharmacy", "repairs"} <= first
    await _call(env, "POST", f"/{CLINIC}/toggle", enabled=True)
    assert CLINIC in await on("pharmacy")
    await _call(env, "POST", f"/{CLINIC}/uninstall", confirm="مسح", data="keep")
    assert not (await _module(env, CLINIC))["is_installed"] and CLINIC in await on("pharmacy")


async def test_the_page_calls_the_shops_activity_by_its_own_name():
    env = await _shop("core")
    for sector, name in (("electronics", "Repair & electronics shop"), ("dental", "Dental clinic"), ("paint", "Paints"), ("general", None)):
        await _sql(env, "UPDATE tenants SET sector = :s WHERE id = :t", s=sector, t=env["tid"])
        said = (await _call(env, "GET", ""))["activity"]
        assert (said and said["name_en"]) == name, sector


async def test_the_page_never_lists_mizans_own_engine():
    env = await _shop("core", "inventory", "automation_worker", "layout_studio", "themes")
    catalog = {m["id"]: m for m in (await _call(env, "GET", ""))["catalog"]}
    assert not [m["id"] for m in catalog.values() if m["kind"] == "platform" and m["listed"]]
    assert catalog["automation_worker"]["is_installed"] and catalog["inventory"]["listed"]
    from app.db.base import AsyncSessionLocal
    from app.platform.marketplace.settings import now
    from app.platform.tenancy.context import bind_tenant
    async with AsyncSessionLocal() as db:
        await bind_tenant(db, env["tid"])
        assert (await now(db))["modules"] == ("1 شغّالة", "1 on")


@pytest.mark.parametrize("asked", ["keep", "delete"])
async def test_turning_off_a_general_module_takes_what_needs_it_and_deletes_nothing(asked):
    env = await _shop("sales", "pos", "inventory", "contacts", "finance")
    products = await _count(env, "products")
    assert products
    preview = await _call(env, "GET", "/inventory/uninstall-preview")
    going = {m["id"] for m in preview["removed"]}
    assert preview["removed"][0]["id"] == "inventory" and going == {"inventory", "sales", "pos"} == set(preview["data_kept_always"])
    assert all(m["name"] and m["name_en"] for m in preview["removed"])

    assert {"name", "name_en"} == set(preview["roles"][0])
    done = await _call(env, "POST", "/inventory/uninstall", data=asked)  # nothing to delete: no word asked for
    assert set(done["removed"]) == going and done["purge_after"] is None and not going & set(done["active_modules"])
    assert await _count(env, "products") == products
    kept = {r["module_id"]: (r["mode"], r["purge_after"], r["has_export"]) for r in await _call(env, "GET", "/retention")}
    assert kept == dict.fromkeys(going, ("kept", None, False))

    back = await _call(env, "POST", "/inventory/toggle", enabled=True)
    assert back["restored"] == ["inventory"] and "sales" not in back["active_modules"]
    assert await _count(env, "products") == products


async def test_deleting_with_a_module_that_goes_along_deletes_only_what_can_be():
    env = await _shop("inventory", "finance", CLINIC)
    async with _client() as c:
        r = await c.post("/clinic/patients", headers=env["h"]["manager"], json={
            "patient_mrn": uuid.uuid4().hex[:12], "full_name": "مريض تجربة", "national_id": "29001010000000", "phone": "0100",
            "gender": "male", "date_of_birth": "1990-01-01"})
    assert r.status_code in (200, 201), r.text
    assert await _count(env, "clinic_patients") == 1
    preview = await _call(env, "GET", "/inventory/uninstall-preview")
    assert [m["id"] for m in preview["removed"]] == ["inventory", CLINIC] and preview["data_kept_always"] == ["inventory"]
    products = await _count(env, "products")
    async with _client() as c:
        r = await c.post("/modules/inventory/uninstall", json={"data": "keep"}, headers=env["h"]["manager"])
    assert r.status_code == 422 and "مسح" in r.json()["detail"]
    await _call(env, "POST", "/inventory/uninstall", confirm="مسح", data="delete")
    assert await _count(env, "products") == products
    assert await _count(env, "clinic_patients") == 0
    listed = {r["module_id"]: (r["mode"], r["has_export"]) for r in await _call(env, "GET", "/retention")}
    assert listed == {"inventory": ("kept", False), CLINIC: ("deleted", True)}
