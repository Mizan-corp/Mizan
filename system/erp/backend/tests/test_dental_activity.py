"""The dental clinic activity (ERP-GAPS §3.2): what the package declares; that a dental clinic starts
with the dental department only and books 30-minute appointments while other clinics keep every
department and 15 minutes; a site kit that promises no online booking; and what a new workspace of
it gets at sign-up. The workspace tests run on a real, migrated Postgres (DATABASE_URL)."""
import asyncio
import json
import os
import uuid

import pytest
from sqlalchemy import delete, text

from app.models.registry import load_all_models
from app.platform.tenancy.context import install_tenancy_events

load_all_models()
install_tenancy_events()  # as the app does at start: new rows take the bound workspace

needs_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
MONDAY = "2026-11-16"  # weekday() == 0


class _Db:
    """Answers the one query the clinic's defaults make: the workspace's activity."""

    def __init__(self, activity):
        self.activity = activity

    async def scalar(self, *_args, **_kwargs):
        return self.activity


def test_the_package_declares_its_variants_settings_and_terms():
    from app.catalog.sectors import OFFERED, SECTOR_PRIMARY_ROUTES, SECTORS
    from app.framework import variants
    from app.framework.composition import base_modules
    from app.platform.permissions.positions import declared_positions
    from app.platform.permissions.roles import ROLE_LABELS

    assert "dental" in SECTORS and SECTOR_PRIMARY_ROUTES["dental"] == "/clinic"
    # Not finished by the sign-up rule (PLAN E1-08): no public booking, reminders or dental chart
    # yet (M3-13, M3-10, M7). Admins and tests still create it.
    assert "dental" not in OFFERED
    assert {"healthcare_clinic", "helpdesk", "finance", "hr", "website", "site"} <= set(base_modules("dental"))
    assert variants.variants_for("dental") == {"healthcare_clinic": "dental", "helpdesk": "dental"}
    assert variants.setting_defaults("helpdesk", "dental") == {"service_catalog": True}
    assert variants.setting_defaults("healthcare_clinic", "dental") == {"default_departments": ["DENT"], "slot_minutes": 30, "wards": False}
    terms = variants.terms_for("dental")
    assert (terms["customer"], terms["booking"], terms["service"]) == ("مريض", "موعد", "علاج")
    assert variants.activity("dental")["home"] == "/clinic"
    screens = [i["screen"] for g in variants.activity("dental")["menu"] for i in g["items"]]
    # The healthcare menu without the hospital's beds and the pharmacy.
    assert "healthcare_clinic.clinic_appointments" in screens and "helpdesk.catalog" in screens
    assert not {"healthcare_clinic.clinic_beds", "pharmacy.pharmacy"} & set(screens)
    positions = declared_positions()["dental"]
    assert [p["code"] for p in positions] == ["clinic_manager", "dentist", "dental_specialist", "dental_assistant"]
    assert all(set(p["suggested_roles"]) <= set(ROLE_LABELS) for p in positions)


def test_a_dental_clinic_starts_with_its_department_and_30_minutes_and_others_keep_theirs():
    from app.activities.healthcare.modules.healthcare_clinic import scheduling as S

    async def defaults(activity):
        return [d[0] for d in await S.default_departments(_Db(activity), uuid.uuid4())], await S.default_slot_minutes(
            _Db(activity), uuid.uuid4())

    every = [d[0] for d in S.DEFAULT_DEPARTMENTS]
    assert asyncio.run(defaults("dental")) == (["DENT"], 30)
    assert asyncio.run(defaults("healthcare")) == (every, S.DEFAULT_SLOT_MINUTES)
    assert asyncio.run(defaults(None)) == (every, S.DEFAULT_SLOT_MINUTES)


def test_the_site_kit_lists_treatments_and_promises_no_online_booking():
    from app.platform.site.simple.site_kit import site_kit

    kit = site_kit("dental")
    assert kit["activity"] == "dental"
    assert kit["sells"] == {"products": False, "services": True, "track": False, "accounts": False}
    assert kit["labels"]["services"] == {"ar": "العلاجات", "en": "Treatments"}
    words = json.dumps(kit, ensure_ascii=False)
    # The healthcare kit says «اطلب ميعادك أونلاين»; a dental clinic sets the time by phone or WhatsApp.
    assert "أونلاين" in json.dumps(site_kit("healthcare"), ensure_ascii=False)
    assert not any(w in words for w in ("أونلاين", "احجز", "online", "Book"))


def test_the_demo_treatments_and_products():
    from app.activities.dental import seed

    assert [n for n, _, _ in seed.TREATMENTS][:2] == ["كشف واستشارة", "تنظيف وإزالة الجير"]
    assert all(name_en and price > 0 for _, name_en, price in seed.TREATMENTS)
    assert {c for c, _ in seed.CATALOG} == {"العناية بالفم", "بعد العلاج"}


@pytest.fixture
async def fresh_engine():
    from app.db.base import engine

    await engine.dispose()
    yield
    await engine.dispose()


@needs_db
async def test_a_dental_clinic_books_30_minutes_in_its_one_department(fresh_engine):
    from app.db.base import AsyncSessionLocal
    from tests.test_clinic_patient_access import _client, _env, _patient

    env = await _env()
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        await db.execute(text("UPDATE tenants SET sector = 'dental' WHERE id = CAST(:t AS uuid)"), {"t": env["tenant_id"]})
        await db.commit()
    h = env["h"]
    doc_a, doc_b = str(env["users"]["doc_a"].id), str(env["users"]["doc_b"].id)
    async with _client() as c:
        deps = (await c.get("/clinic/departments", headers=h["reception"])).json()
        assert [(d["code"], d["name"]) for d in deps] == [("DENT", "الأسنان")]
        profile = (await c.get("/settings/workspace-profile", headers=h["reception"])).json()
        assert profile["settings"]["healthcare_clinic"] == {"default_departments": ["DENT"], "slot_minutes": 30, "wards": False}

        # A roster saved without a slot takes the clinic's 30 minutes.
        r = await c.post("/clinic/schedules", headers=h["reception"], json={
            "doctor_user_id": doc_a, "department_id": deps[0]["id"], "weekday": 0, "start_time": "09:00", "end_time": "10:30"})
        assert r.status_code == 200, r.text
        assert r.json()["slot_minutes"] == 30
        slots = (await c.get("/clinic/schedule/slots", params={"doctor_user_id": doc_a, "date": MONDAY}, headers=h["reception"])).json()
        assert [s["time"] for s in slots["slots"]] == ["09:00", "09:30", "10:00"]

        # A doctor without a roster: an appointment lasts 30 minutes, so 10:15 overlaps 10:00.
        pid = await _patient(c, env, "مريض الأسنان")
        book = {"patient_id": pid, "doctor_user_id": doc_b, "department_id": deps[0]["id"], "appointment_date": MONDAY, "consultation_fee": 250}
        assert (await c.post("/clinic/appointments", json={**book, "time_slot": "10:00"}, headers=h["reception"])).status_code == 200
        assert (await c.post("/clinic/appointments", json={**book, "time_slot": "10:15"}, headers=h["reception"])).status_code == 409
        assert (await c.post("/clinic/appointments", json={**book, "time_slot": "10:30"}, headers=h["reception"])).status_code == 200


def test_only_dental_and_electronics_start_a_module_setting_of_their_own():
    from app.catalog import activities
    from app.framework.composition import base_modules
    from app.framework.loader import registry

    started = {(a, m): v for a in activities() for m in base_modules(a) if (v := registry.starting_settings(m, a))}
    assert started == {(a, "helpdesk"): {"service_catalog": True} for a in ("dental", "electronics")}


async def _new_workspace(sector: str, demo_data: bool = True):
    """A workspace signed up as `sector`, with its owner's headers."""
    from app.db.base import AsyncSessionLocal
    from app.platform.auth.security import create_access_token
    from app.platform.tenancy.context import current_tenant_id
    from app.platform.tenancy.service import create_workspace

    current_tenant_id.set(None)
    async with AsyncSessionLocal() as db:
        tag = uuid.uuid4().hex[:8]
        tenant, owner = await create_workspace(
            db, name=f"{sector} {tag}", sector=sector, scale="small", admin_username=f"own_{tag}",
            admin_full_name="Owner", admin_password_hash="x", slug=f"{sector[:6]}-{tag}", demo_data=demo_data)
        await db.commit()
    current_tenant_id.set(None)
    return tenant, {"Authorization": "Bearer " + create_access_token(
        {"sub": str(owner.id), "role": owner.role, "username": owner.username, "tid": str(tenant.id)})}


async def _drop(tenants):
    from app.db.base import AsyncSessionLocal
    from app.platform.tenancy.context import current_tenant_id
    from app.platform.tenancy.models import Tenant

    current_tenant_id.set(None)
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        await db.execute(delete(Tenant).where(Tenant.id.in_([t.id for t in tenants])))
        await db.commit()


async def _build(c, h):
    state = (await c.get("/site/simple/state", headers=h)).json()
    r = await c.post("/site/simple/build", headers=h, json={
        "state_token": state["state_token"], "name": {"ar": "عيادة ابتسامة", "en": "Smile Dental"},
        "whatsapp": "01067790350", "logo": {"kind": "name", "style": "cairo"},
        "colors": {"primary": "#0F766E", "dark": "#0B2724", "background": "#F0FDFA"},
        "languages": ["ar", "en"], "activity": "dental",
        "sells": {"products": False, "services": True, "track": False, "accounts": False},
        "services": {"selection": "all_active", "show_description": True, "show_starting_price": False,
                     "consent_version": "mizan.helpdesk-website-services.experimental.v1"}})
    assert r.status_code == 200, r.text


async def _publish(c, h):
    """The answer to «انشر», and the checklist's services line before it."""
    view = (await c.get("/site/simple/publish", headers=h)).json()
    r = await c.post("/site/simple/publish", headers=h, json={
        "audience_version": "mizan.site-audience.connected-data.v1", "state_token": view["state_token"]})
    return r, next(i for i in view["checklist"] if i["id"] == "services")


@needs_db
async def test_a_clinic_without_treatments_is_told_to_add_one_and_then_publishes(fresh_engine, monkeypatch):
    from app.core.config import settings
    from app.db.base import AsyncSessionLocal
    from tests.test_clinic_patient_access import _client

    tenant, h = await _new_workspace("dental", demo_data=False)
    monkeypatch.setattr(settings, "SIMPLE_STUDIO_WORKSPACES", tenant.slug)
    monkeypatch.setattr(settings, "PUBLIC_SITE_HOST", "{slug}.example.test")
    show = lambda c, token: c.post("/site/simple/services", json={"state_token": token}, headers=h)  # noqa: E731
    try:
        async with _client() as c:
            await _build(c, h)
            r, line = await _publish(c, h)
            assert (r.status_code, line["existing"], line["fix"]) == (409, 0, {"kind": "erp", "path": "/helpdesk"})
            assert "ضيف خدمة واحدة على الأقل" in r.json()["detail"]
            view = (await c.get("/site/simple/publish", headers=h)).json()
            assert (await show(c, view["state_token"])).status_code == 409  # nothing to show yet

            r = await c.post("/helpdesk/offerings", headers=h, json={"name": "كشف", "starting_amount": "300", "currency": "EGP"})
            assert r.status_code == 201, r.text
            r, line = await _publish(c, h)
            assert (r.status_code, line["existing"], line["fix"]) == (409, 1, {"kind": "action", "action": "services"})
            assert (await show(c, "0" * 64)).status_code == 409  # a stale screen
            view = (await c.get("/site/simple/publish", headers=h)).json()
            shown = await show(c, view["state_token"])
            assert shown.status_code == 200, shown.text
            assert next(i for i in shown.json()["checklist"] if i["id"] == "services")["ok"] is True
            r, _ = await _publish(c, h)
            assert r.status_code == 200 and r.json()["result"] == "published", r.text
            # What the owner chose at the build stays: no starting price.
            value = (await c.get("/site/module-settings/helpdesk", headers=h)).json()["value"]
            assert (len(value["offerings"]), value["show_starting_price"]) == (1, False)

            # A site built without services was never told they may show: the tap says so first.
            async with AsyncSessionLocal() as db:
                await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
                await db.execute(text("DELETE FROM store_settings WHERE tenant_id = :t AND key = :k"),
                                 {"t": tenant.id, "k": "helpdesk_website_publication_v0"})
                await db.commit()
            view = (await c.get("/site/simple/publish", headers=h)).json()
            line = next(i for i in view["checklist"] if i["id"] == "services")
            assert (line["ok"], line["agree"], line["fix"]["action"]) == (False, True, "services")
            assert (await show(c, view["state_token"])).status_code == 409  # no word given
            # He can say that he doesn't want them there, and nothing stands in the way of «انشر».
            off = lambda token: c.post("/site/simple/services/off", json={"state_token": token}, headers=h)  # noqa: E731
            assert (line["may_hide"], "services" in view["blocking"]) == (True, True)
            assert (await off("0" * 64)).status_code == 409  # a stale screen
            assert (await off(view["state_token"])).json() == {"shown": False}
            view = (await c.get("/site/simple/publish", headers=h)).json()
            line = next(i for i in view["checklist"] if i["id"] == "services")
            assert (line["ok"], line["off"], line["in_menu"], view["blocking"]) == (True, True, True, [])
            # Their page leaves the menu and comes back, and stays a page of the site all along.
            hrefs = lambda m: [x["href"] for x in m["header"]["links"]]  # noqa: E731
            move = lambda token, shown: c.post("/site/simple/services/menu", json={"state_token": token, "shown": shown}, headers=h)  # noqa: E731
            before = (await c.get("/site/simple/menu", headers=h)).json()
            assert (await move("0" * 64, False)).status_code == 409
            assert (await move(view["state_token"], True)).status_code == 409  # nothing was taken out
            for shown in (False, True, False):
                assert (await move(view["state_token"], shown)).json() == {"shown": shown}
                view = (await c.get("/site/simple/publish", headers=h)).json()
                line = next(i for i in view["checklist"] if i["id"] == "services")
                assert (line["in_menu"], line["taken_out"]) == (shown, not shown)
                now = (await c.get("/site/simple/menu", headers=h)).json()
                assert hrefs(now) == [x for x in hrefs(before) if shown or x != "/services"]
                assert "services" in [p["slug"] for p in now["pages"]]
            assert next(i for i in view["checklist"] if i["id"] == "menu")["unlinked"] == []
            shown = await c.post("/site/simple/services", headers=h, json={
                "state_token": view["state_token"], "consent_version": "mizan.helpdesk-website-services.experimental.v1"})
            assert shown.status_code == 200, shown.text
            assert "off" not in next(i for i in shown.json()["checklist"] if i["id"] == "services")
            assert hrefs((await c.get("/site/simple/menu", headers=h)).json()) == hrefs(before)  # shown again, their page too
            value = (await c.get("/site/module-settings/helpdesk", headers=h)).json()["value"]
            assert (len(value["offerings"]), value["show_description"], value["show_starting_price"]) == (1, True, True)
    finally:
        await _drop([tenant])


@needs_db
async def test_a_new_clinics_site_publishes_with_its_treatments_and_nothing_to_switch_on(fresh_engine, monkeypatch):
    from app.core.config import settings
    from tests.test_clinic_patient_access import _client

    tenant, h = await _new_workspace("dental")
    monkeypatch.setattr(settings, "SIMPLE_STUDIO_WORKSPACES", tenant.slug)
    monkeypatch.setattr(settings, "PUBLIC_SITE_HOST", "{slug}.example.test")
    try:
        async with _client() as c:
            assert (await c.get("/modules/helpdesk/settings", headers=h)).json()["values"]["service_catalog"] is True
            assert len((await c.get("/helpdesk/offerings", headers=h)).json()["items"]) == 7
            await _build(c, h)
            r, _ = await _publish(c, h)
            assert r.status_code == 200 and r.json()["result"] == "published", r.text
            assert "services" in {p["slug"] for p in r.json()["pages"]}

            # The owner's switch: turned off it stays off.
            assert (await c.post("/modules/helpdesk/settings", json={"settings": {"service_catalog": False}}, headers=h)).status_code == 200
            assert (await c.get("/modules/helpdesk/settings", headers=h)).json()["values"]["service_catalog"] is False
    finally:
        await _drop([tenant])


@needs_db
async def test_a_clinic_or_an_electronics_shop_from_before_keeps_the_catalogue_off(fresh_engine):
    from app.db.base import AsyncSessionLocal
    from tests.test_clinic_patient_access import _client

    electronics, h = await _new_workspace("electronics")
    clinic, hc = await _new_workspace("dental")

    async def switches(c):
        return [(await c.get("/modules/helpdesk/settings", headers=x)).json()["values"]["service_catalog"] for x in (h, hc)]
    try:
        async with _client() as c:
            assert await switches(c) == [True, True]
            # One signed up before its activity started with the list on has no saved switch.
            async with AsyncSessionLocal() as db:
                await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
                await db.execute(text("DELETE FROM store_settings WHERE tenant_id IN (:a, :b) AND key = 'mod_settings_helpdesk'"),
                                 {"a": electronics.id, "b": clinic.id})
                await db.commit()
            assert await switches(c) == [False, False]
    finally:
        await _drop([electronics, clinic])


@needs_db
async def test_a_clinic_without_the_variant_keeps_15_minutes(fresh_engine):
    from tests.test_clinic_patient_access import _client, _env, _patient

    env = await _env()
    h = env["h"]
    async with _client() as c:
        deps = (await c.get("/clinic/departments", headers=h["reception"])).json()
        assert "IM" in {d["code"] for d in deps}
        assert "healthcare_clinic" not in (await c.get("/settings/workspace-profile", headers=h["reception"])).json()["settings"]
        pid = await _patient(c, env, "مريض الباطنة")
        book = {"patient_id": pid, "doctor_user_id": str(env["users"]["doc_b"].id), "department_id": deps[0]["id"],
                "appointment_date": MONDAY, "consultation_fee": 250}
        assert (await c.post("/clinic/appointments", json={**book, "time_slot": "10:00"}, headers=h["reception"])).status_code == 200
        assert (await c.post("/clinic/appointments", json={**book, "time_slot": "10:15"}, headers=h["reception"])).status_code == 200


@needs_db
async def test_a_new_dental_workspace_gets_the_package(fresh_engine):
    from app.db.base import AsyncSessionLocal
    from app.framework.activation import get_active_modules
    from app.platform.tenancy.context import bind_tenant, current_tenant_id
    from app.platform.tenancy.models import Tenant
    from app.platform.tenancy.service import create_workspace

    current_tenant_id.set(None)
    created = []
    try:
        async with AsyncSessionLocal() as db:
            tenant, _ = await create_workspace(
                db, name=f"Dentop-like {uuid.uuid4().hex[:6]}", sector="dental", scale="small",
                admin_username=f"dent_{uuid.uuid4().hex[:8]}", admin_full_name="Owner", admin_password_hash="x", demo_data=True)
            await db.commit()
            created.append(tenant.id)
        async with AsyncSessionLocal() as db:
            await bind_tenant(db, tenant.id)
            t = {"t": tenant.id}
            assert {"healthcare_clinic", "helpdesk", "website", "site"} <= set(await get_active_modules(db))
            assert (await db.execute(text("SELECT code FROM clinic_departments WHERE tenant_id = :t"), t)).scalars().all() == ["DENT"]
            assert await db.scalar(text("SELECT count(*) FROM clinic_patients WHERE tenant_id = :t"), t) == 3
            assert (await db.execute(text("""
                SELECT d.code FROM clinic_appointments a JOIN clinic_departments d ON d.id = a.department_id
                WHERE a.tenant_id = :t"""), t)).scalars().all() == ["DENT"] * 3
            treatments = (await db.execute(text(
                "SELECT name, currency FROM helpdesk_offerings WHERE tenant_id = :t ORDER BY starting_amount"), t)).all()
            assert len(treatments) == 7 and {c for _, c in treatments} == {"EGP"}
            assert treatments[0][0] == "كشف واستشارة"
    finally:
        current_tenant_id.set(None)
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await db.execute(delete(Tenant).where(Tenant.id.in_(created)))
            await db.commit()
