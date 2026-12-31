"""The module registry is the only way modules reach the API (ADR-006, phase 1)."""
import json
import os
import re
import uuid
from pathlib import Path

import pytest

from fastapi.routing import APIRoute

from app.framework.loader import registry
from main import app

SYSTEM_API = Path(__file__).resolve().parents[1] / "system_api"


def _routes(router) -> set[tuple[str, str]]:
    return {(m, r.path) for r in router.routes if isinstance(r, APIRoute) for m in r.methods}


def test_every_module_loads():
    registry.get_all_manifests()
    assert registry.errors == []


def test_no_module_router_is_mounted_by_hand():
    pattern = re.compile(r"from app\.modules\.[\w.]+\.router import")
    for py in SYSTEM_API.rglob("*.py"):
        assert not pattern.search(py.read_text(encoding="utf-8")), py


def test_every_module_router_is_served():
    served = _routes(app.router)
    for module_id, router in registry.get_routers().items():
        missing = _routes(router) - served
        assert not missing, f"{module_id}: {sorted(missing)[:3]}"


def test_industry_routes_are_guarded_by_their_module():
    # Before the single loader, these were also served without the module guard under /restaurant.
    own = {p for _, p in _routes(registry.get_routers()["restaurant"])}
    assert not [p for _, p in _routes(app.router) if p.startswith("/restaurant/") and p not in own]
    # A table's bill opens with a print token, which the guard's sign-in doesn't read: its route asks for the module itself.
    for module_id, itself in (("restaurant", ["/restaurant/orders/{order_id}/bill", "/restaurant/orders/{order_id}/shares/{share_id}/receipt"]), ("kitchen_display", [])):
        assert [r.path for r in registry.get_routers()[module_id].routes if not r.dependencies] == itself, module_id


def test_one_catalogue_and_one_store_of_active_modules():
    # The hard-coded MODULE_CATALOG and the installed_modules setting are gone (migration v50).
    app_dir = Path(__file__).resolve().parents[4] / "system" / "core" / "backend" / "app"
    for py in app_dir.rglob("*.py"):
        if py.name == "migrations.py" or "__pycache__" in py.parts:
            continue
        text = py.read_text(encoding="utf-8")
        assert not re.search(r"\bMODULE_CATALOG\b(?!\.md)", text), py  # the constant, not docs/MODULE_CATALOG.md
        assert '"installed_modules"' not in text, py


def test_manifest_index_covers_every_module():
    from app.framework.loader import manifest_index

    assert set(manifest_index()) == {m.id for m in registry.get_all_manifests()}


def test_every_checked_permission_is_declared_once():
    """One permission system (ADR-006 phase 3): ids live in one module's manifest, and every
    require_perm(...) names a declared id."""
    from app.framework.loader import manifest_index

    owners: dict[str, list[str]] = {}
    for module_id, manifest in manifest_index().items():
        for p in manifest.get("permissions", []):
            owners.setdefault(p["id"] if isinstance(p, dict) else p, []).append(module_id)
    assert not {k: v for k, v in owners.items() if len(v) > 1}

    root = Path(__file__).resolve().parents[4] / "system" / "core" / "backend" / "app"
    checked = set()
    for f in root.rglob("*.py"):
        for call in re.findall(r"require_perm\(([^)]*)\)", f.read_text(errors="ignore")):
            checked.update(re.findall(r"[\"']([^\"']+)[\"']", call))
    assert checked - set(owners) == set()


def test_every_declared_permission_is_named_in_both_languages():
    """Users › Permissions shows each permission by its name, in the screen's language (E1-06b,
    sf7: 24 had only an id, so their boxes were blank in both languages)."""
    from app.platform.permissions.access import declared_permissions

    arabic = re.compile(r"[\u0600-\u06FF]")
    wrong = []
    for p in declared_permissions():
        name, name_en = (p.get("name") or "").strip(), (p.get("name_en") or "").strip()
        if not name or not arabic.search(name):
            wrong.append(f"{p['module']}: {p['id']} has no Arabic name")
        if not name_en or arabic.search(name_en):
            wrong.append(f"{p['module']}: {p['id']} has no English name")
    assert not wrong, "\n".join(wrong)


def test_every_module_a_shop_can_see_says_what_it_does_in_both_languages():
    """«شكل الشغل» shows these words as they are: nothing of how Mizan is built."""
    from app.framework.loader import manifest_index

    for m in manifest_index().values():
        if m.get("status") == "planned" or m["kind"] == "platform":
            continue
        ar, en = m.get("description") or "", m.get("description_en") or ""
        assert re.search("[\u0600-\u06ff]", ar), f"{m['id']}: description in Arabic"
        assert en and not re.search("[\u0600-\u06ff]", en), f"{m['id']}: description_en in English"
        assert not m.get("badge"), f"{m['id']}: the card shows «{m['badge']}» as it is in both languages; say it in the description"
        for text in (ar, en, m["name"], m["name_en"]):
            assert not re.search(r"ADR|SRS|API|platform/|site\.|_|محرك|[Ee]ngine", text), f"{m['id']}: {text}"


def test_a_permission_goes_to_the_standard_roles_its_module_names():
    """A module gives its permission to standard roles from its own manifest ("roles"), with no edit
    in the platform's role list. A code that isn't a role would silently give it to nobody.
    A role a module makes itself ("brings_roles") lists its own permissions there."""
    from app.framework.loader import manifest_index
    from app.platform.permissions.access import declared_permissions
    from app.platform.permissions.roles import ROLE_LABELS, standard_permissions

    given = {p["id"]: p["roles"] for p in declared_permissions() if "roles" in p}
    assert "sales:discount" in given
    made = [r for m in manifest_index().values() for r in m.get("brings_roles", []) if isinstance(r, dict)]
    for permission, roles in given.items():
        assert set(roles) <= set(ROLE_LABELS), permission
        held = {code for code in ROLE_LABELS if permission in standard_permissions(code)}
        assert held == set(roles) | {"admin"} | {r["code"] for r in made if permission in r["permissions"]}, permission


def test_every_built_in_form_field_is_named_in_both_languages():
    """Settings › Fields lists a record's built-in fields, and its form shows them, in the screen's
    language (E1-06b: the 35 built-in fields of products, customers and suppliers were Arabic only)."""
    from app.framework.layouts import forms

    arabic = re.compile(r"[\u0600-\u06FF]")
    english = lambda x: bool((x.get("label_en") or "").strip()) and not arabic.search(x["label_en"])  # noqa: E731
    wrong = [record for record, form in forms().items() if not english(form)]
    wrong += [f"{record}.{f['key']}" for record, form in forms().items() for f in form["fields"] if not english(f)]
    assert not wrong, "built-in fields without an English label: " + ", ".join(wrong)


@pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
async def test_active_modules_live_on_the_workspace():
    from sqlalchemy import delete, text

    from app.framework.activation import get_active_modules, set_active_modules
    from app.db.base import engine

    await engine.dispose()  # this test's event loop gets its own connections
    from app.platform.tenancy.context import bind_tenant
    from app.db.base import AsyncSessionLocal
    from app.platform.tenancy.models import Tenant

    tid = uuid.uuid4()
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        db.add(Tenant(id=tid, name="Modules test", slug=f"mods-{tid.hex[:8]}"))
        await db.commit()
    try:
        async with AsyncSessionLocal() as db:
            await bind_tenant(db, tid)
            await set_active_modules(db, ["pos"])
            active = await get_active_modules(db)
            assert {"core", "pos", "inventory"} <= set(active)  # inventory: a dependency
            stored = await db.scalar(text("SELECT active_modules FROM tenants WHERE id = :t"), {"t": tid})
            assert set(stored) == set(active)
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await db.execute(delete(Tenant).where(Tenant.id == tid))
            await db.commit()
        await engine.dispose()


def test_activities_and_families_are_consistent():
    from app.catalog import GENERAL, activities, families
    from app.framework.loader import manifest_index

    index = manifest_index()
    assert GENERAL in activities()
    for activity in activities().values():
        assert activity["family"] in families(), activity["id"]
        unknown = [m for m in activity["modules"] if m not in index]
        assert not unknown, f"{activity['id']}: {unknown}"
        if "legacy_of" in activity:
            assert activity["legacy_of"] in activities()
    for module in registry.get_all_manifests():
        assert module.activity in activities(), module.id
        assert module.category == activities()[module.activity]["family"], module.id


REPO = Path(__file__).resolve().parents[4]
APP = REPO / "system" / "core" / "backend" / "app"
ACTIVITIES = APP / "activities"
FRONTEND = REPO / "system" / "erp" / "frontend" / "src"
# What an activity's folder may hold (ADR-010 D1); first-party activities may also share Python
# code between their modules at the root.
ACTIVITY_ENTRIES = {"activity.json", "layout.json", "site_kit.json", "positions.json", "seed.py", "README.md", "modules", "variants", "themes",
                    "seed", "i18n", "assets", "__pycache__", "__init__.py"}


def test_modules_live_in_their_home_activity():
    # activities/<home_activity>/modules/<module_id>/, platform/<id>/, integrations/<id>/ (ADR-010).
    from app.framework.loader import manifest_files

    for manifest in manifest_files():
        data = json.loads(manifest.read_text(encoding="utf-8"))
        folder = manifest.parent
        where = folder.relative_to(APP).parts
        kind = data.get("kind", "business")
        if kind == "business":
            assert where[:3] == ("activities", data["activity"], "modules"), f"{folder} is not in activities/{data['activity']}/modules/"
        else:
            assert where[0] == {"platform": "platform", "integration": "integrations"}[kind], folder
        assert folder.name == data["id"], f"{folder.relative_to(APP)} holds '{data['id']}'"


def test_activity_ids_are_full_one_word_names():
    from app.catalog import activities

    for aid in activities():
        assert re.fullmatch(r"[a-z]+", aid), f"activity '{aid}' should be one full word"


def test_activity_folders_match_their_ids():
    for f in (APP / "activities").glob("*/activity.json"):
        assert json.loads(f.read_text(encoding="utf-8"))["id"] == f.parent.name, f
    for folder in ACTIVITIES.iterdir():
        # Git leaves a removed activity's folder in a checkout that ran it: only bytecode in it.
        left = any(p.is_file() and "__pycache__" not in p.parts for p in folder.rglob("*"))
        if left and folder.is_dir() and not folder.name.startswith(("_", ".")):
            assert (folder / "activity.json").is_file(), f"activities/{folder.name} has no activity.json"


def test_activities_are_self_contained_folders():
    """ADR-010: an activity's folder holds its definition, modules, variants, themes and data."""
    for folder in (p for p in ACTIVITIES.iterdir() if p.is_dir() and not p.name.startswith(("_", "."))):
        extra = {e.name for e in folder.iterdir()} - ACTIVITY_ENTRIES
        assert all(n.endswith(".py") for n in extra), f"activities/{folder.name}: unexpected {sorted(extra)}"
    for side in (APP, FRONTEND):
        for folder in (side / "activities").iterdir():
            if folder.is_dir():
                unexpected = {e.name for e in folder.iterdir() if e.is_dir()} - ACTIVITY_ENTRIES
                assert not unexpected, f"{folder}: unexpected folders {sorted(unexpected)}"


def test_activity_variants_adapt_real_modules():
    """activities/<activity>/variants/<module>/: the module exists and lists the variant."""
    from app.framework.loader import manifest_index

    index = manifest_index()
    for f in ACTIVITIES.glob("*/variants/*/variant.json"):
        module_id, activity_id = f.parent.name, f.parent.parent.parent.name
        assert module_id in index, f"{f}: no module {module_id}"
        assert activity_id in index[module_id].get("variants", []), f"{module_id} doesn't list the variant {activity_id}"
        data = json.loads(f.read_text(encoding="utf-8"))
        assert data.get("module", module_id) == module_id and data.get("id", activity_id) == activity_id, f
    for f in ACTIVITIES.glob("*/modules/*/variants/*/variant.json"):
        assert f.parent.name == "standard", f"{f}: an activity's variant belongs in activities/<activity>/variants/"


WINDOWS_RESERVED = re.compile(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?$", re.IGNORECASE)


def test_module_paths_are_valid_on_windows():
    # The installers are built on Windows.
    roots = [APP / "platform", APP / "integrations", APP / "framework", APP / "activities", APP / "catalog",
             FRONTEND / "activities", FRONTEND / "platform",
             REPO / "system" / "erp" / "frontend" / "src" / "integrations"]
    for root in roots:
        for path in root.rglob("*"):
            if "__pycache__" in path.parts:
                continue
            assert not WINDOWS_RESERVED.match(path.name), path
            assert not re.search(r'[<>:"|?*]', path.name), path
        for folder in [root, *[p for p in root.rglob("*") if p.is_dir()]]:
            names = [p.name.lower() for p in folder.iterdir()]
            assert len(names) == len(set(names)), f"names differing only in case in {folder}"


def test_legacy_ids_point_to_current_modules():
    from app.catalog import canonical_modules, legacy_ids

    # Planned modules count: an old id may map to a module that isn't built (mounted) yet.
    import json

    from app.framework.loader import manifest_files

    current = {json.loads(f.read_text(encoding="utf-8")).get("id", f.parent.name) for f in manifest_files()}
    for old, new in legacy_ids().items():
        assert old not in current, old
        assert new in current, f"{old} -> {new}"
    assert canonical_modules(["clinic", "healthcare_clinic", "retail-pos", "pos"]) == ["clinic", "pos"]
    assert canonical_modules(["hlt_pharmacy", "clinic", "emr"]) == ["clinic"]


def test_frontend_mirrors_the_backend_layout():
    # src/activities/<home_activity>/modules/<module_id>/, src/platform/<id>/, src/integrations/<id>/
    from app.framework import scaffold

    frontend = REPO / "system" / "erp" / "frontend" / "src"
    by_activity: dict[str, set[str]] = {}
    for folder, m in scaffold.manifests():
        if m.get("kind", "business") == "business":
            by_activity.setdefault(m["activity"], set()).add(folder.name)
    for activity_dir in (frontend / "activities").iterdir():
        assert (APP / "activities" / activity_dir.name).is_dir(), f"src/activities/{activity_dir.name} is not an activity"
        modules = activity_dir / "modules"
        for module_dir in (p for p in modules.iterdir() if p.is_dir()) if modules.is_dir() else []:
            assert module_dir.name in by_activity.get(activity_dir.name, set()), f"{module_dir.relative_to(frontend)}"
    kinds = {folder.name: m.get("kind") for folder, m in scaffold.manifests()}
    for root, kind in (("platform", "platform"), ("integrations", "integration")):
        for module_dir in (frontend / root).iterdir():
            # A part of the platform with no manifest has a folder there for the settings screens it draws.
            draws_settings = kind == "platform" and (APP / "platform" / module_dir.name / "settings.json").is_file()
            assert kinds.get(module_dir.name) == kind or draws_settings, module_dir

def test_every_module_has_the_adr_layout():
    # python manage.py module scaffold creates what's missing; new modules: module new.
    from app.framework import scaffold

    gaps = {str(d.relative_to(APP)): [p.name for p in scaffold.missing(d, m)] for d, m in scaffold.manifests()}
    assert not {k: v for k, v in gaps.items() if v}


def test_activities_have_the_adr_fields_and_valid_variants():
    from app.catalog import activities
    from app.framework.loader import manifest_index

    index = manifest_index()
    general = set(activities()["general"]["modules"])
    for aid, activity in activities().items():
        for key in ("family", "modules", "variants", "optional", "terms", "positions", "roles", "settings", "home"):
            assert key in activity, f"{aid}: '{key}'"
        assert (APP / "activities" / aid / "seed.py").exists(), aid
        for module_id, variant in activity["variants"].items():
            assert module_id in set(activity["modules"]) | general, f"{aid}: {module_id} isn't one of its modules"
            assert variant in index[module_id].get("variants", ["standard"]), f"{aid}: {module_id} has no '{variant}' variant"


def test_planned_modules_have_the_standard_structure_but_are_not_offered():
    # SRS modules not built yet: the full standard structure, status "planned" (ADR-006).
    from app.framework import scaffold
    from app.framework.loader import manifest_index

    all_ids = [m["id"] for _, m in scaffold.manifests()]
    assert len(all_ids) == len(set(all_ids)), "module ids (built and planned) must be unique"
    planned = [(d, m) for d, m in scaffold.manifests() if m.get("status") == "planned"]
    assert planned
    for folder, m in planned:
        assert m["id"] not in manifest_index(), f"{m['id']} is planned but offered"
        assert m["id"] not in registry.get_routers(), f"{m['id']} is planned but mounted"
        assert "(planned)" in (folder / "README.md").read_text(encoding="utf-8"), folder
        index_ts = scaffold.frontend_dir(folder) / "index.ts"
        assert 'status: "planned"' in index_ts.read_text(encoding="utf-8"), index_ts


def test_the_written_standard_covers_the_template():
    # docs/MODULE_STANDARD.md and app/framework/module_template/ describe the same files.
    from app.framework import scaffold

    doc = (REPO / "docs" / "MODULE_STANDARD.md").read_text(encoding="utf-8")
    for side in ("backend", "frontend"):
        for rel in (scaffold.TEMPLATE / side).rglob("*.tmpl"):
            name = rel.relative_to(scaffold.TEMPLATE / side).with_suffix("").as_posix().replace("{{variant}}", "<variant>")
            assert f"`{name}`" in doc, f"{side}/{name} is not described in docs/MODULE_STANDARD.md"


def test_demo_catalogue_follows_the_activity():
    # Activities without a catalogue used to get the plumbing one (a pharmacy full of taps).
    from app.activities.healthcare.seed import CATALOG as healthcare
    from app.activities.pharmacy.seed import CATALOG as pharmacy
    from app.activities.retail.seed import CATALOG as retail
    from app.framework.demo import catalog_for

    assert catalog_for("pharmacy") == pharmacy != healthcare  # its own drugs, with their details
    assert catalog_for("general") == retail  # none of its own
    assert catalog_for("plumbing") != retail


@pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
async def test_new_workspaces_get_their_activitys_demo_data():
    from sqlalchemy import delete, text

    from app.db.base import AsyncSessionLocal, engine
    from app.platform.tenancy.models import Tenant
    from app.platform.tenancy.service import create_workspace

    await engine.dispose()
    created = []
    try:
        for sector, item in (("healthcare", "باراسيتامول"), ("restaurant", "بيتزا مارجريتا")):
            async with AsyncSessionLocal() as db:
                tenant, _ = await create_workspace(
                    db, name=f"Demo {sector} {uuid.uuid4().hex[:6]}", sector=sector, scale="small",
                    admin_username=f"demo_{uuid.uuid4().hex[:8]}", admin_full_name="Demo", admin_password_hash="x", demo_data=True)
                await db.commit()
                created.append(tenant.id)
                names = (await db.execute(text("SELECT name FROM products WHERE tenant_id = :t"), {"t": tenant.id})).scalars().all()
                assert len(names) == 24 and any(item in n for n in names), (sector, names[:3])
                if sector == "healthcare":
                    patients = await db.scalar(text("SELECT count(*) FROM clinic_patients WHERE tenant_id = :t"), {"t": str(tenant.id)})
                    assert patients and patients > 0
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await db.execute(delete(Tenant).where(Tenant.id.in_(created)))
            await db.commit()
        await engine.dispose()


# Screens another module declared before their own did: the id stays, since a role's saved menu names it.
MOVED = {"inventory.operations": "operations", "inventory.purchases": "purchases", "finance.customers": "contacts"}


def test_menus_point_at_declared_screens_and_permissions():
    """Role screens (ADR-006 phase 5): every menu entry, home and dashboard widget an activity
    arranges is something a module declares, guarded by a declared permission."""
    from app.catalog import activities
    from app.framework.loader import manifest_index
    from app.framework.screens import catalogue

    screens, widgets = catalogue()
    declared = {p["id"] if isinstance(p, dict) else p for m in manifest_index().values() for p in m.get("permissions", [])}

    def perms_ok(perm, where):
        for p in (perm or "").split("|"):
            assert not p or p in declared, f"{where}: permission '{p}' isn't declared"

    # The menu in English (E1-06b): a label is said in both languages where it is declared, so a
    # module brings its own English and renaming the Arabic can't leave a stale translation behind.
    def english_ok(entry, where):
        if entry.get("label"):
            assert (entry.get("label_en") or "").strip(), f"{where}: label «{entry['label']}» has no label_en"

    paths = {}
    for sid, s in screens.items():
        assert sid.startswith(s["module"] + ".") or MOVED.get(sid) == s["module"], sid
        assert s["path"].startswith("/") and s.get("label") and s.get("icon"), sid
        assert paths.setdefault(s["path"], sid) == sid, f"{s['path']} declared twice"
        perms_ok(s.get("permission"), sid)
        english_ok(s, sid)
        if isinstance(s.get("group"), dict):
            english_ok(s["group"], f"{sid} group")
    for wid, w in widgets.items():
        assert wid.startswith(w["module"] + ".") and w.get("label"), wid
        perms_ok(w.get("permission"), wid)

    assert activities()["general"]["menu"], "general's menu is everyone's default"
    for aid, activity in activities().items():
        layouts = [activity, *activity.get("roles", {}).values()]
        for layout in layouts:
            for group in layout.get("menu", []):
                assert group.get("id") and group.get("label") and group.get("items"), f"{aid}: {group}"
                english_ok(group, f"{aid} group {group['id']}")
                for item in group["items"]:
                    assert item["screen"] in screens, f"{aid}: unknown screen {item['screen']}"
                    perms_ok(item.get("permission"), f"{aid}/{item['screen']}")
                    english_ok(item, f"{aid}/{item['screen']}")
            for entry in layout.get("dashboard", []):
                wid = entry if isinstance(entry, str) else entry.get("id")
                assert wid in widgets, f"{aid}: unknown widget {wid}"
                assert isinstance(entry, str) or entry.get("size") in (None, "s", "m", "l"), f"{aid}: {entry}"
            if layout.get("home_screen"):
                assert layout["home_screen"] in screens, f"{aid}: unknown home {layout['home_screen']}"


def test_frontend_definitions_match_the_manifests():
    """A module's index.ts has its manifest's status, and renders every widget it declares."""
    from app.framework import scaffold

    for folder, m in scaffold.manifests():
        index = FRONTEND / "activities" / m.get("activity", "") / "modules" / folder.name / "index.ts"
        if m.get("kind", "business") != "business" or not index.exists():
            continue
        source = index.read_text(encoding="utf-8")
        assert f'status: "{m.get("status", "active")}"' in source, f"{index}: status"
        for w in m.get("widgets") or []:
            assert f'"{w["id"]}"' in source, f"{index}: no component for widget {w['id']}"


def test_the_module_catalogue_is_current():
    from app.framework.scaffold import catalog_markdown

    current = (REPO / "docs" / "MODULE_CATALOG.md").read_text(encoding="utf-8")
    assert current == catalog_markdown(), "docs/MODULE_CATALOG.md is out of date: run `python manage.py module catalog`"
