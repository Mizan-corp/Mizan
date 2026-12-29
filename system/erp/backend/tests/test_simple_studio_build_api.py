"""The Simple Studio's state, build preview and build on a real database (ADR-017 D2, D4, D6).

A fresh workspace with two categories, three products and one Help Desk service: the build
writes every page as a draft, the header, footer and colours, the catalogue selection and the
display policy in lockstep (v4), the Help Desk record and the kit-made marks, and audits it.
Nothing becomes public. A second build is all `unchanged`; a page edited in the advanced Studio
is then `owner_edited` and untouched; a stale state token is a 409 that writes nothing; with the
workspace out of SIMPLE_STUDIO_WORKSPACES every endpoint but the state answers 404.
"""
import asyncio
import json
import os
import uuid
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.core.config import settings
from app.db.base import AsyncSessionLocal
from app.models.registry import load_all_models
from app.platform.auth.models.user import User
from app.platform.auth.security import create_access_token, hash_password
from app.platform.permissions.access import assign_roles
from app.platform.permissions.roles import standard_permissions
from app.platform.tenancy.context import current_tenant_id, install_tenancy_events
from app.platform.tenancy.models import Tenant
from main import app

load_all_models()
install_tenancy_events()

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

CREATED: list[uuid.UUID] = []
V4 = "mizan.inventory-website-cards.experimental.v5"  # the products wording since ADR-020 P2-D2
WORDING = "mizan.simple-studio.products.v2"
HELPDESK_V1 = "mizan.helpdesk-website-services.experimental.v1"


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine

    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


async def _delete_tenants(ids: list[uuid.UUID]) -> None:
    from app.db.base import engine

    await engine.dispose()
    async with engine.begin() as conn:
        await conn.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        await conn.execute(text("DELETE FROM tenants WHERE id = ANY(:ids)"), {"ids": ids})
    await engine.dispose()


@pytest.fixture(scope="module", autouse=True)
def remove_this_module_workspaces():
    yield
    if CREATED:
        asyncio.run(_delete_tenants(list(CREATED)))
        CREATED.clear()


async def _env() -> tuple[dict, str, uuid.UUID]:
    from app.activities.general.modules.helpdesk.models import HelpdeskOffering
    from app.activities.general.modules.inventory.models.product import Category

    t = uuid.uuid4()
    CREATED.append(t)
    slug = f"simple-{t.hex[:8]}"
    current_tenant_id.set(None)
    grants = sorted(set(standard_permissions("manager")) | {"site.design", "helpdesk:manage", "helpdesk:view"})
    async with AsyncSessionLocal() as s:
        s.add(Tenant(id=t, name=f"S {t.hex[:6]}", slug=slug, status="active", sector="retail",
                     active_modules=["inventory", "sales", "pos", "purchases", "contacts", "finance", "helpdesk"]))
        await s.flush()
        manager = User(id=uuid.uuid4(), tenant_id=t, username=f"mgr_{t.hex[:8]}", full_name="manager",
                       role="manager", password_hash=hash_password("Pass123!"), is_manager=True,
                       permissions=grants, is_active=True)
        s.add(manager)
        await s.flush()
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        rid = uuid.uuid4()
        await s.execute(text(
            "INSERT INTO sys_roles (id, tenant_id, code, name, name_en, is_system, is_clinical, grants) "
            "VALUES (:id, :t, :c, :c, :c, false, false, CAST(:g AS jsonb))"),
            {"id": rid, "t": t, "c": f"manager-{rid.hex[:8]}", "g": json.dumps(grants)})
        await assign_roles(s, manager, [rid])
        s.add(Category(id=uuid.uuid4(), tenant_id=t, name="لابتوبات"))
        s.add(Category(id=uuid.uuid4(), tenant_id=t, name="شاشات"))
        s.add(HelpdeskOffering(tenant_id=t, name="صيانة اللابتوب", name_en="Laptop repair", description="فحص",
                               starting_amount=100, currency="EGP"))
        await s.commit()
    current_tenant_id.set(t)
    headers = {"Authorization": "Bearer " + create_access_token(
        {"sub": str(manager.id), "role": manager.role, "username": manager.username, "tid": str(t)})}
    return headers, slug, t


def _client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def _body(token: str, **over) -> dict:
    value = {"state_token": token, "name": {"ar": "وريا", "en": "Wirya"}, "whatsapp": "01067790350",
             "logo": {"kind": "name", "style": "cairo"},
             "colors": {"primary": "#B3412A", "dark": "#2B1712", "background": "#FBEDE8"},
             "languages": ["ar", "en"], "activity": "retail",
             "sells": {"products": True, "services": True, "track": False, "accounts": False},
             "products": {"selection": "all_active", "show_prices": True, "show_images": True, "currency": "EGP",
                          "consent_version": V4, "wording": WORDING},
             "services": {"selection": "all_active", "show_description": True, "show_starting_price": True,
                          "consent_version": HELPDESK_V1}}
    value.update(over)
    return value


async def _rows(t: uuid.UUID, sql: str, **params):
    async with AsyncSessionLocal() as s:
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        return (await s.execute(text(sql), {"t": t, **params})).all()


async def test_a_fresh_workspace_builds_a_draft_store_and_a_rebuild_changes_nothing():
    h, slug, t = await _env()
    with patch.object(settings, "SIMPLE_STUDIO_WORKSPACES", slug):
        async with _client() as c:
            cats = (await c.get("/categories", headers=h)).json()
            cat_ids = {x["name"]: x["id"] for x in (cats["items"] if isinstance(cats, dict) else cats)}
            for name, cat, price in (("MSI Modern 15", "لابتوبات", "37495"), ("HP 15", "لابتوبات", "43200"),
                                     ("BenQ 24", "شاشات", "5255")):
                r = await c.post("/products", json={"name": name, "retail_price": price,
                                                    "category_id": cat_ids[cat]}, headers=h)
                assert r.status_code == 200, r.text

            r = await c.get("/site/simple/state", headers=h)
            assert r.status_code == 200, r.text
            state = r.json()
            assert state["enabled"] is True and state["built"] is False and state["live"] is False
            assert state["prefill"]["product_count"] == 3
            assert state["prefill"]["category_count"] == 2
            assert state["prefill"]["service_count"] == 1
            assert state["prefill"]["activity"] == "retail"
            assert state["can"] == {"products": True, "services": True}

            r = await c.post("/site/simple/build/preview", json=_body(state["state_token"]), headers=h)
            assert r.status_code == 200, r.text
            preview = r.json()
            assert {e["action"] for e in preview["plan"]} == {"create"}
            assert preview["chrome"] == {"action": "create"}
            assert preview["products"]["on_site"] == 3
            # The preview wrote nothing: the state is exactly as it was.
            assert (await c.get("/site/simple/state", headers=h)).json()["state_token"] == state["state_token"]

            # Two digits too many: nobody could write to it.
            assert state["phone_rule"]["starts"] and state["phone_rule"]["length"] == 10
            r = await c.post("/site/simple/build", json={**_body(state["state_token"]), "whatsapp": "+20 100 000 0009312"}, headers=h)
            assert (r.status_code, r.json()["detail"]) == (422, state["phone_rule"]["wrong"]["ar"])

            r = await c.post("/site/simple/build", json=_body(state["state_token"]), headers=h)
            assert r.status_code == 200, r.text
            built = r.json()
            roles = [e["role"] for e in built["plan"]]
            assert roles == ["home", "shop", "product", "category", "cart", "checkout", "contact", "services",
                             "policies"]
            assert all(e["action"] == "create" and e["page_id"] for e in built["plan"])
            assert built["settings"]["value"]["header"]["brand"] == "وريا"
            assert built["products"]["action"] == "write" and built["services"]["action"] == "write"

            pages = (await c.get("/site/pages", headers=h)).json()["items"]
            assert sorted(p["slug"] for p in pages) == sorted(roles)
            assert {p["status"] for p in pages} == {"draft"}

            state = (await c.get("/site/simple/state", headers=h)).json()
            assert state["built"] is True and state["state_token"] == built["state_token"]
            assert {p["kit_state"] for p in state["pages"]} == {"untouched"}

            records = dict(await _rows(t, "SELECT key, value FROM store_settings WHERE tenant_id = :t"))
            p = json.loads(records["inventory_website_publication_v0"])
            cards = json.loads(records["inventory_website_cards_v0"])
            assert sorted(p["products"]) == sorted(cards["products"]) and len(p["products"]) == 3
            assert sorted(p["categories"]) == sorted(cat_ids.values())
            assert cards["schema"] == V4 and cards["currency"] == "EGP"
            assert cards["show_description"] is True and cards["show_availability"] is True
            assert json.loads(records["helpdesk_website_publication_v0"])["schema"] == HELPDESK_V1
            assert json.loads(records["site_simple_studio_v0"])["kit"] == "mizan.store-from-data"
            audits = sorted(r[0] for r in await _rows(t, "SELECT entity_type FROM audit_log WHERE tenant_id = :t "
                                                         "AND entity_type LIKE 'site_%'"))
            assert audits == ["site_product_display", "site_product_visibility", "site_simple_build"]
            assert not await _rows(t, "SELECT 1 FROM site_activation WHERE tenant_id = :t")

            # Repeated submits are safe: everything is unchanged and nothing is rewritten.
            r = await c.post("/site/simple/build", json=_body(state["state_token"]), headers=h)
            assert r.status_code == 200, r.text
            again = r.json()
            assert {e["action"] for e in again["plan"]} == {"unchanged"}
            assert again["chrome"] == {"action": "unchanged"} and again["settings"] is None
            assert again["products"]["action"] == "unchanged" and again["services"]["action"] == "unchanged"
            assert again["state_token"] == state["state_token"]

            # An edit in the advanced Studio makes the page the owner's; the kit leaves it.
            home = next(p for p in pages if p["slug"] == "home")
            detail = (await c.get(f"/site/pages/{home['id']}", headers=h)).json()
            tree = detail["draft_tree"]
            tree["settings"] = {"desktop": {"max_width": "narrow"}}
            r = await c.put(f"/site/pages/{home['id']}/draft", json={"tree": tree}, headers=h)
            assert r.status_code == 200, r.text
            state = (await c.get("/site/simple/state", headers=h)).json()
            assert next(p for p in state["pages"] if p["slug"] == "home")["kit_state"] == "edited"
            r = await c.post("/site/simple/build", json=_body(state["state_token"], whatsapp="01000000000"),
                             headers=h)
            assert r.status_code == 200, r.text
            plan = {e["role"]: e for e in r.json()["plan"]}
            assert plan["home"]["action"] == "keep" and plan["home"]["reason"] == "owner_edited"
            assert plan["contact"]["action"] == "refresh"
            after = (await c.get(f"/site/pages/{home['id']}", headers=h)).json()
            assert after["draft_tree"]["settings"] == {"desktop": {"max_width": "narrow"}}
            snapshots = (await c.get(f"/site/pages/{plan['contact']['page_id']}/draft-snapshots", headers=h))
            assert snapshots.status_code == 200 and snapshots.json()["items"], snapshots.text

            # A stale token writes nothing.
            r = await c.post("/site/simple/build", json=_body(state["state_token"]), headers=h)
            assert r.status_code == 409, r.text
            assert r.json()["detail"] == "الموقع اتغيّر من مكان تاني. افتح تاني"

    with patch.object(settings, "SIMPLE_STUDIO_WORKSPACES", ""):
        async with _client() as c:
            state = (await c.get("/site/simple/state", headers=h)).json()
            assert state["enabled"] is False
            r = await c.post("/site/simple/build/preview", json=_body(state["state_token"]), headers=h)
            assert r.status_code == 404
