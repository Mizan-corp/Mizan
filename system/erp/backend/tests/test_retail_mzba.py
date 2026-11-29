"""Retail as .mzba (proof of the activity package path with a real, full activity).

Mizan's own retail activity exports to a signed activity package (ADR-010 D2) that passes every
check against the platform catalogue and, loaded the way package_activities loads an approved
developer activity, resolves to the same declarative surface as the built-in: home, menu,
dashboard, roles, terms, branding, settings, positions and the POS variant's fields.

What does NOT export, on purpose: the retail variant's code-level pieces (its checkout screen
override, permissions, templates, widgets, uses and hooks.py, e.g. weighing-scale labels) and
seed.py. Packages stay declarative until the WASM sandbox (docs/wasm-sandbox-design.md), so a
workspace on the packaged retail runs the standard POS checkout, not retail's.
"""
import json

import main  # noqa: F401  (settings)
from app.catalog import activity_package_files
from app.framework.variants import ACTIVITIES
from app.framework import package as mzm
from app.framework import package_activities, variants
from app.framework.manifest import activity_package_problems
from tests.test_community_packages import developer


def retail_package():
    files = activity_package_files("retail", "mizan")
    raw, cert = developer("mizan")
    return files, mzm.verify(mzm.build(files, raw, cert))


def test_retail_exports_to_a_valid_signed_activity_package():
    files, pkg = retail_package()
    # The strict check: every screen, widget, record and theme the files name must exist.
    assert activity_package_problems(files, mzm.known_catalogue()) == []
    assert pkg.kind == "activity"
    assert pkg.manifest["id"] == "mizan.retail"
    assert pkg.manifest["version"] == "1.0.0"
    assert pkg.developer == "mizan"


def test_packaged_retail_resolves_like_the_built_in():
    _, pkg = retail_package()
    loaded = package_activities.from_package(pkg)
    builtin = variants.activity("retail")

    assert loaded.id == "mizan.retail"
    # The declarative layout and identity resolve exactly as the built-in's.
    for key in ("home", "menu", "dashboard", "roles", "terms", "branding", "settings"):
        assert loaded.activity[key] == builtin[key], key
    # The built-in keeps positions in positions.json (activity.json's own list is empty);
    # the package's manifest carries the same positions.
    positions = json.loads((ACTIVITIES / "retail" / "positions.json").read_text(encoding="utf-8"))
    assert loaded.activity["positions"] == positions and positions
    assert loaded.activity["modules"] == builtin["modules"]
    assert loaded.activity["name"] == builtin["name"]
    assert loaded.activity["family"] == builtin["family"]
    # The packaged activity adapts the POS like the built-in does.
    assert loaded.activity["variants"] == {"pos": "mizan.retail"}
    assert builtin["variants"] == {"pos": "retail"}


def test_the_packaged_pos_variant_matches_the_built_ins_declarative_surface():
    _, pkg = retail_package()
    loaded = package_activities.from_package(pkg)
    builtin_variant = variants.all_variants()["pos"]["retail"]

    packaged = loaded.variants["pos"]
    assert packaged["id"] == "mizan.retail" and packaged["module"] == "pos"
    for key in ("description", "fields", "terms", "settings"):
        assert packaged[key] == builtin_variant[key], key
    # The scale-code field a supermarket needs on products ships in the package.
    assert packaged["fields"]["product"][0]["key"] == "scale_code"


def test_what_does_not_export_is_explicit():
    """Pin the honest limit: the built-in retail variant's code-level pieces are not in the
    package, so nobody thinks the packaged POS decodes weighing-scale labels."""
    _, pkg = retail_package()
    loaded = package_activities.from_package(pkg)
    builtin_variant = variants.all_variants()["pos"]["retail"]

    assert builtin_variant["screens"] == {"checkout": "retail_checkout"}
    for key in ("screens", "permissions", "templates", "widgets", "uses"):
        assert key in builtin_variant
        assert key not in loaded.variants["pos"]


def test_the_catalogue_allows_core_screens_but_not_other_platform_modules():
    """An activity's menu may point at the always-present core screens (users, settings,
    modules, archive) — retail's own menu does. Other platform modules (marketplace, studio,
    themes) declare no screens; a menu entry for one is still refused."""
    files, _ = retail_package()
    menu_screens = {i["screen"] for g in json.loads(files["manifest.json"])["menu"] for i in g["items"]}
    assert {"core.users", "core.settings", "core.modules", "core.archive"} <= menu_screens
    assert activity_package_problems(files, mzm.known_catalogue()) == []

    import copy

    body = copy.deepcopy({k: json.loads(v) for k, v in files.items()})
    body["manifest.json"]["menu"][0]["items"].append({"screen": "marketplace.store", "label": "x"})
    bad = {k: json.dumps(v, ensure_ascii=False).encode() for k, v in body.items()}
    problems = activity_package_problems(bad, mzm.known_catalogue())
    assert any("unknown screen" in p for p in problems)


def test_the_manifest_file_is_what_a_developer_would_ship():
    files, _ = retail_package()
    manifest = json.loads(files["manifest.json"])
    assert set(files) == {"manifest.json", "variants/pos/variant.json"}
    # The layout moved into the manifest (a package has no layout.json).
    assert manifest["home"] == "/pos"
    assert manifest["dashboard"][0] == "reporting.sales_today"
    assert set(manifest["roles"]) == {"cashier", "storekeeper", "accountant"}
    assert manifest["positions"][0]["code"] == "store_manager"
