"""The clinic's module was `healthcare_clinic` and is `clinic`. What a shop saved under the old id still works:
its module list, its settings, its own menus, a removed clinic's kept data, and a developer's signed activity."""
import copy
import json
import os
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.db.base import AsyncSessionLocal
from app.db.migrate import _execute_script
from app.db.migrations import MIGRATIONS
from app.framework import package as mzm
from app.framework.screens import catalogue, check_layout, current
from app.platform.tenancy.context import current_tenant_id
from main import app
from tests.test_activity_packages import build, starter
from tests.test_prototype_removal import _one, _workspace

needs_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")
OLD = "healthcare_clinic"
SETTINGS = dict(MIGRATIONS)["clinic/20261228_01_settings_under_the_new_name.sql"]
MENU = {"home": f"{OLD}.clinic_appointments", "dashboard": [f"{OLD}.today", {"id": f"{OLD}.week", "size": "m"}],
        "menu": [{"id": "mine", "label": "قائمتي", "items": [{"screen": f"{OLD}.clinic_patients", "label": "ملفاتي"}]}]}


@pytest.fixture(autouse=True)
async def fresh_engine():
    from app.db.base import engine

    await engine.dispose()
    yield
    current_tenant_id.set(None)
    await engine.dispose()


async def _run(sql: str, **params) -> None:
    async with AsyncSessionLocal() as s:
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        await s.execute(text(sql), params)
        await s.commit()


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _clinic(*modules: str) -> tuple[uuid.UUID, dict]:
    return await _workspace("healthcare", ["core", "sales", "finance", "pharmacy", *modules])


async def _save(c: AsyncClient, headers: dict, on: bool) -> list[str]:
    """The clinic turned on or off on «شكل الشغل», as its page does it: seen first, then saved. What is on after it."""
    press = {"presses": [{"name": "clinic", "on": on}]}
    seen = await c.post("/modules/shape/look", headers=headers, json=press)
    assert seen.status_code == 200, seen.text
    r = await c.put("/modules/shape", headers=headers, json={**press, "expects": [x["name"] for x in seen.json()["changes"]]})
    assert r.status_code == 200, r.text
    return (await c.get("/modules", headers=headers)).json()["active_modules"]


async def _patient(tid) -> None:
    await _run("INSERT INTO clinic_patients (id, tenant_id, patient_mrn, full_name, national_id, phone, gender, date_of_birth, blood_group, "
               "allergies, chronic_conditions, insurance_provider, insurance_policy_no, copay_percent) "
               "VALUES (gen_random_uuid()::text, :t, :m, 'منى السيد', :m, '', '', '', '', '', '', '', '', 0)", t=tid, m=tid.hex[:14])


async def _patients(tid) -> int:
    return (await _one("SELECT count(*) AS n FROM clinic_patients WHERE tenant_id = :t", t=tid))["n"]


async def _kept(tid, *, days: int) -> None:
    await _run("INSERT INTO module_retention (id, tenant_id, module_id, mode, purge_after) "
               f"VALUES (gen_random_uuid(), :t, '{OLD}', 'kept', now() + make_interval(days => :d))", t=tid, d=days)


def test_a_saved_menu_is_read_under_the_new_id():
    out = current(MENU)
    assert out["home"] == "clinic.clinic_appointments" and out["dashboard"] == ["clinic.today", {"id": "clinic.week", "size": "m"}]
    assert out["menu"][0]["items"] == [{"screen": "clinic.clinic_patients", "label": "ملفاتي"}]
    assert MENU["home"].startswith(OLD) and current(out) == out
    # A path, and a developer's own screen, are what they were.
    assert current({"home": "/clinic", "menu": [{"id": "x", "items": [{"screen": "field_service.jobs/job"}]}]}) == \
        {"home": "/clinic", "menu": [{"id": "x", "items": [{"screen": "field_service.jobs/job"}]}]}
    saved = check_layout({k: v for k, v in MENU.items() if k != "dashboard"})
    assert saved["home"] == "clinic.clinic_appointments"


def test_a_signed_activity_that_names_the_old_id_still_loads():
    from app.framework.package_activities import from_package

    body = copy.deepcopy(starter())
    m = body["manifest.json"]
    m["modules"].append(OLD)
    m["menu"][0]["items"].append({"screen": f"{OLD}.clinic_appointments", "label": "المواعيد"})
    m["settings"] = {**(m.get("settings") or {}), f"{OLD}.slot_minutes": 20}
    m["roles"] = {**(m.get("roles") or {}), "doctor": {"home": f"{OLD}.clinic_emr"}}
    body[f"variants/{OLD}/variant.json"] = {"module": OLD, "terms": {"patient": "زبون"}}
    d = from_package(mzm.verify(build(body)))
    assert "clinic" in d.activity["modules"] and OLD not in json.dumps(d.activity)
    assert d.activity["settings"]["clinic.slot_minutes"] == 20 and d.activity["roles"]["doctor"]["home"] == "clinic.clinic_emr"
    assert d.variants["clinic"]["terms"] == {"patient": "زبون"} and d.variants["clinic"]["module"] == "clinic"


@needs_db
async def test_a_clinic_listed_under_the_old_id_opens_with_its_own_menu_and_settings():
    tid, headers = await _clinic(OLD)
    role = (await _one("SELECT id FROM sys_roles WHERE code = 'admin' AND tenant_id IS NULL"))["id"]
    await _run("INSERT INTO workspace_layouts (id, tenant_id, kind, target, layout) VALUES (gen_random_uuid(), :t, 'role', :r, CAST(:l AS jsonb))",
               t=tid, r=str(role), l=json.dumps(MENU))
    await _run("INSERT INTO store_settings (id, tenant_id, key, value) VALUES (gen_random_uuid(), :t, :k, :v)",
               t=tid, k=f"mod_settings_{OLD}", v=json.dumps({"patient_access": "all"}))
    from app.db.base import engine

    for _ in range(2):  # and a second run changes nothing
        async with engine.begin() as conn:
            await _execute_script(conn, SETTINGS)
    async with _client() as c:
        screens = (await c.get("/settings/screens", headers=headers)).json()
        assert next(g for g in screens["menu"] if g["id"] == "mine")["items"][0]["label"] == "ملفاتي"
        assert screens["home"] == catalogue()[0]["clinic.clinic_appointments"]["path"]
        assert (await c.get("/clinic/patients", headers=headers)).status_code == 200
        values = (await c.get("/modules/clinic/settings", headers=headers)).json()["values"]
        assert values["patient_access"] == "all"
    old = await _one("SELECT value FROM store_settings WHERE tenant_id = :t AND key = :k", t=tid, k=f"mod_settings_{OLD}")
    assert json.loads(old["value"]) == {"patient_access": "all"}  # for a release that goes back


@needs_db
async def test_a_clinic_listed_under_the_old_id_can_be_removed_and_brought_back():
    tid, headers = await _clinic(OLD)
    await _patient(tid)
    async with _client() as c:
        assert not {"clinic", OLD} & set(await _save(c, headers, False))
        assert not {"clinic", OLD} & set((await _one("SELECT active_modules FROM tenants WHERE id = :t", t=tid))["active_modules"])
        assert (await c.get("/clinic/patients", headers=headers)).status_code in (403, 404)
        assert "clinic" in await _save(c, headers, True)
        assert (await c.get("/clinic/patients", headers=headers)).status_code == 200
    assert await _patients(tid) == 1


@needs_db
async def test_data_kept_under_the_old_id_comes_back_however_long_it_was():
    from app.framework.composition import stopped

    back, headers = await _clinic()
    await _patient(back)
    await _kept(back, days=-1)  # a date a release from before wrote, that passed
    current_tenant_id.set(back)
    async with AsyncSessionLocal() as s:
        assert await stopped(s) == {"clinic": {"clinic"}}
    async with _client() as c:
        left = (await c.get("/modules/left", headers=headers)).json()
        assert [(x["module"], x["deleted"]) for x in left] == [("clinic", False)]
        assert "clinic" in await _save(c, headers, True)
        assert (await c.get("/modules/left", headers=headers)).json() == []
    assert await _patients(back) == 1


@needs_db
async def test_changing_the_activity_takes_the_clinic_out_under_either_id():
    from app.platform.tenancy.activity_change import plan
    from app.platform.tenancy.models import Tenant

    for listed in (OLD, "clinic"):
        p = plan(Tenant(sector="healthcare", active_modules=["core", "sales", listed]), "restaurant")
        assert [m["id"] for m in p["leaving"]] == ["clinic"] and p["leaving"][0]["name"] != "clinic"
