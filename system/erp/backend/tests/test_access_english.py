"""Users › Permissions and Roles in English (E1-06b, sf7).

- /authz/access/permissions says which permissions belong to the workspace's installed modules, so
  the dialog can leave the others out (a retail shop saw food, manufacturing and pharma ones);
  every one has a name in both languages.
- Roles carry their English name wherever they are sent: /authz/access/roles, /auth/me (the
  acting role and the assigned ones), switching role, and the users list. A user's own role
  (permissions that differ from their standard role) is named in both languages too.
- The users list sends the job title's English name.
"""
import os
import re
import uuid

import pytest
from httpx import ASGITransport, AsyncClient

from main import app
from app.db.base import AsyncSessionLocal
from app.platform.auth.models.user import User
from app.platform.auth.security import hash_password
from app.platform.permissions.roles import standard_permissions
from app.platform.tenancy.context import current_tenant_id
from app.platform.tenancy.models import Tenant
from tests.conftest import give_roles
from tests.test_route_security_sweep import _token

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _shop(modules: list[str]) -> uuid.UUID:
    """A retail workspace with these modules on."""
    tid = uuid.uuid4()
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        s.add(Tenant(id=tid, name=f"Access {tid.hex[:6]}", slug=f"access-{tid.hex[:10]}", status="active",
                     sector="retail", active_modules=modules))
        await s.commit()
    return tid


async def _member(tid: uuid.UUID, role: str, full_name: str) -> tuple[str, dict]:
    """A user of the workspace with their standard role: (their id, their headers)."""
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        u = User(id=uuid.uuid4(), tenant_id=tid, username=f"{role}_{uuid.uuid4().hex[:10]}", full_name=full_name,
                 role=role, password_hash=hash_password("Pass12345!"), is_active=True, is_manager=role == "admin",
                 permissions=standard_permissions(role))
        s.add(u)
        await give_roles(s)
        await s.commit()
    current_tenant_id.set(None)
    return str(u.id), _token(u)


async def test_permissions_say_which_belong_to_installed_modules_and_are_named_in_both_languages():
    tid = await _shop(["pos", "inventory", "finance"])
    _, admin = await _member(tid, "admin", "صاحب المحل")
    async with _client() as c:
        r = await c.get("/authz/access/permissions", headers=admin)
    assert r.status_code == 200, r.text
    perms = {p["id"]: p for p in r.json()}
    assert all(isinstance(p.get("installed"), bool) for p in perms.values())
    # The shop's own modules, the core and the reports every workspace has.
    for pid in ("pos", "inventory", "finance", "users", "settings", "reports"):
        assert perms[pid]["installed"] is True, pid
    # Other activities' modules.
    for pid in ("clinic", "helpdesk:view"):
        assert perms[pid]["installed"] is False, pid
    assert perms["helpdesk:manage"]["name_en"] == "Manage service offerings"
    assert all(p["name"] and p["name_en"] for p in perms.values())


def test_what_the_staff_page_says_about_roles_and_permissions_is_whole():
    from app.framework.loader import manifest_index
    from app.platform.permissions.access import AREAS, declared_permissions
    from app.platform.permissions.roles import ROLE_ABOUT, ROLE_LABELS

    arabic = re.compile(r"[\u0600-\u06ff]")
    wrong = [p["id"] for p in declared_permissions() if not arabic.search(p["name"]) or arabic.search(p["name_en"])]
    wrong += [f"{p['id']}: no area {p['area']}" for p in declared_permissions() if p.get("area", "selling") not in AREAS]
    wrong += [f"{mid} brings no role {r}" for mid, m in manifest_index().items() for r in m.get("brings_roles", []) if r not in ROLE_LABELS]
    wrong += [code for code in ROLE_LABELS if not arabic.search(ROLE_ABOUT.get(code, ("", ""))[0]) or not re.fullmatch(r"[^\u0600-\u06ff]+", ROLE_ABOUT[code][1])]
    assert wrong == []


async def test_roles_carry_their_english_name_everywhere_they_are_sent():
    tid = await _shop(["pos", "inventory", "finance"])
    admin_id, admin = await _member(tid, "admin", "صاحب المحل")
    async with _client() as c:
        roles = (await c.get("/authz/access/roles", headers=admin)).json()
        by_code = {r["code"]: r for r in roles}
        assert by_code["admin"]["name"] == "مدير عام"
        assert by_code["admin"]["name_en"] == "General manager"
        assert by_code["cashier"]["name_en"] == "Cashier"

        # A role the owner makes has the one name they wrote: no English of its own.
        made = await c.post("/authz/access/roles", headers=admin, json={"name": "مندوب توصيل", "grants": ["pos"]})
        assert made.status_code == 201, made.text
        assert made.json()["name_en"] is None

        me = (await c.get("/auth/me", headers=admin)).json()
        assert me["acting_role"]["name"] == "مدير عام"
        assert me["acting_role"]["name_en"] == "General manager"
        assert [r["name_en"] for r in me["roles"]] == ["General manager"]

        # Switching role answers with the role's English name too.
        cashier_role = by_code["cashier"]["id"]
        r = await c.put(f"/authz/access/users/{admin_id}/roles", headers=admin,
                        json={"role_ids": [by_code["admin"]["id"], cashier_role]})
        assert r.status_code == 200, r.text
        assert {x["name_en"] for x in r.json()["roles"]} == {"General manager", "Cashier"}
        switched = await c.post("/auth/me/acting-role", headers=admin, json={"role_id": cashier_role})
        assert switched.status_code == 200, switched.text
        assert switched.json()["acting_role"]["name_en"] == "Cashier"


async def test_the_users_list_names_roles_and_job_titles_in_english():
    tid = await _shop(["pos", "inventory", "finance"])
    _, admin = await _member(tid, "admin", "صاحب المحل")
    mona_id, _ = await _member(tid, "cashier", "منى")
    async with _client() as c:
        # Mona's access no longer matches the standard cashier: she gets a role of her own.
        r = await c.put(f"/permissions/{mona_id}", headers=admin, json={"permissions": ["pos"], "is_manager": False})
        assert r.status_code == 200, r.text
        positions = (await c.get("/authz/access/positions", headers=admin)).json()
        title = next(p for p in positions if p["standard"])
        r = await c.put(f"/authz/access/users/{mona_id}/position", headers=admin, json={"position_id": title["id"]})
        assert r.status_code == 200, r.text

        users = {u["id"]: u for u in (await c.get("/users", headers=admin)).json()}
    mona = users[mona_id]
    assert mona["acting_role_name"] == "كاشير — منى"
    assert mona["acting_role_name_en"] == "Cashier — منى"
    assert [(x["name"], x["name_en"]) for x in mona["roles"]] == [("كاشير — منى", "Cashier — منى")]
    assert mona["position_name"] == title["name"]
    assert mona["position_name_en"] == title["name_en"] and title["name_en"]
    owner = next(u for u in users.values() if u["id"] != mona_id)
    assert owner["acting_role_name_en"] == "General manager"
    assert [x["name_en"] for x in owner["roles"]] == ["General manager"]


async def test_a_job_title_of_another_activity_stays_with_whoever_has_it():
    """A pharmacy that became a shop (#538): its pharmacist keeps the title, marked, until he is given another."""
    tid = await _shop(["pos"])
    _, admin = await _member(tid, "admin", "صاحب المحل")
    mona_id, _ = await _member(tid, "cashier", "منى")

    async def titles(c):
        return {p["code"]: p for p in (await c.get("/authz/access/positions", headers=admin)).json()}

    async def becomes(sector):
        current_tenant_id.set(None)
        async with AsyncSessionLocal() as s:
            (await s.get(Tenant, tid)).sector = sector
            await s.commit()

    async with _client() as c:
        shop = await titles(c)
        assert all(p["here"] and p["activity"] in ("general", "retail") for p in shop.values())
        await becomes("pharmacy")
        own = {code for code, p in (await titles(c)).items() if p["activity"] == "pharmacy"}
        held = sorted(own)[0]
        give = f"/authz/access/users/{mona_id}/position"
        assert (await c.put(give, headers=admin, json={"position_id": (await titles(c))[held]["id"]})).status_code == 200
        await becomes("retail")
        now = await titles(c)
        assert own & set(now) == {held} and not now[held]["here"]
        assert {code for code, p in now.items() if p["here"]} == set(shop)
        assert (await c.put(give, headers=admin, json={"position_id": None})).status_code == 200
        assert set(await titles(c)) == set(shop)
