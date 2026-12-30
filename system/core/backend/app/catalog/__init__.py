"""Families and activities as data (ADR-006).

Families (catalog/families.json) only group activities. Activities live in
app/activities/<activity_id>/activity.json. An activity is a business activity a workspace runs (exactly
one per workspace); every activity inherits ``general``. Modules name their home activity in
their manifest (``"activity"``), and take their family from it.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

CATALOG_DIR = Path(__file__).resolve().parent
GENERAL = "general"


def _read(name: str, key: str) -> list[dict[str, Any]]:
    return json.loads((CATALOG_DIR / name).read_text(encoding="utf-8"))[key]


@lru_cache(maxsize=1)
def families() -> dict[str, dict[str, Any]]:
    return {f["id"]: f for f in sorted(_read("families.json", "families"), key=lambda f: f["order"])}


ACTIVITIES_DIR = CATALOG_DIR.parent / "activities"


LAYOUT_KEYS = ("home", "menu", "dashboard", "roles", "shell")


def layout_of(folder: Path) -> dict[str, Any]:
    """An activity's layout as data (migration step 4): `layout.json` next to `activity.json`,
    `{"schema": 1, "home", "menu", "dashboard", "roles"}` (framework/layout_schema.py). Its keys
    take the place of the same keys in activity.json; an activity without the file is unchanged."""
    f = folder / "layout.json"
    if not f.is_file():
        return {}
    data = json.loads(f.read_text(encoding="utf-8"))
    if data.get("schema") != 1:
        raise ValueError(f"{f}: unsupported layout schema {data.get('schema')!r}")
    return {k: data[k] for k in LAYOUT_KEYS if k in data}


@lru_cache(maxsize=1)
def activities() -> dict[str, dict[str, Any]]:
    """Every activity, from app/activities/<activity_id>/activity.json."""
    found = {}
    for f in sorted(ACTIVITIES_DIR.glob("*/activity.json")):
        data = {**json.loads(f.read_text(encoding="utf-8")), **layout_of(f.parent)}
        found[data["id"]] = data
    return dict(sorted(found.items(), key=lambda kv: kv[1].get("order", 999)))


def family_of(activity_id: str) -> str | None:
    activity = activities().get(activity_id)
    if activity is None:  # a developer's activity (ADR-012)
        from app.framework import package_activities

        d = package_activities.get(activity_id)
        return d.manifest.get("family") if d else None
    return activity["family"]


@lru_cache(maxsize=1)
def legacy_ids() -> dict[str, str]:
    """Old module id → current id. Stored data, licences and on-site installs may use either."""
    return json.loads((CATALOG_DIR / "legacy_ids.json").read_text(encoding="utf-8"))["legacy_ids"]


def canonical_module(module_id: str) -> str:
    return legacy_ids().get(module_id, module_id)


def stored_ids(module_id: str) -> list[str]:
    """Every id a stored row may name this module by: its own, and the ones it had before."""
    return [module_id, *(old for old, new in legacy_ids().items() if new == module_id)]


def canonical_name(name: str) -> str:
    """A name that starts with its module's id ("healthcare_clinic.clinic_beds": a screen, a widget, a setting's
    default) under the module's current id. A developer's own screen ("acme.orders/order") is left as it is."""
    module, dot, rest = name.partition(".")
    return f"{canonical_module(module)}.{rest}" if dot and "/" not in rest else name


@lru_cache(maxsize=1)
def removed_modules() -> frozenset[str]:
    """Modules that no longer exist, under every id they had (ADR-023). A stored list may still
    name one: a licence issued earlier, a restored backup, a developer's activity."""
    return frozenset(json.loads((CATALOG_DIR / "legacy_ids.json").read_text(encoding="utf-8"))["removed_modules"])


def canonical_modules(module_ids: list[str]) -> list[str]:
    """Current ids, in order, without duplicates; modules that no longer exist are left out."""
    return list(dict.fromkeys(canonical_module(m) for m in module_ids if m not in removed_modules()))


@lru_cache(maxsize=1)
def legacy_activities() -> dict[str, str]:
    """Old activity id → current id (stored as tenants.sector)."""
    return json.loads((CATALOG_DIR / "legacy_ids.json").read_text(encoding="utf-8")).get("legacy_activities", {})


def canonical_activity(activity_id: str) -> str:
    return legacy_activities().get(activity_id, activity_id)


# A package's variant carries only these (framework/manifest.py VARIANT_KEYS); Mizan's own
# variants also have screens, permissions, templates, widgets, uses and hooks.py, which are code
# and stay built-in until the WASM sandbox (docs/wasm-sandbox-design.md).
PACKAGE_VARIANT_KEYS = ("module", "description", "fields", "terms", "settings", "stages")


def activity_package_files(activity_id: str, developer: str, version: str = "1.0.0") -> dict[str, bytes]:
    """A built-in activity as the files of an activity package (ADR-010 D2), the declarative
    definition a community developer could ship: manifest.json carries the layout (home, menu,
    dashboard, roles) merged from layout.json exactly as activities() reads it, and each
    variants/<module>/variant.json keeps the package surface (fields, terms, settings, stages).
    Code-level pieces don't export (see PACKAGE_VARIANT_KEYS above), and neither does seed.py
    (code; a package's seed/ holds demo records of its own entities only).
    """
    folder = ACTIVITIES_DIR / activity_id
    activity = json.loads((folder / "activity.json").read_text(encoding="utf-8"))
    merged = {**activity, **layout_of(folder)}
    manifest: dict[str, Any] = {
        "id": f"{developer}.{activity_id}",
        "name": activity["name"],
        "name_en": activity["name_en"],
        "version": version,
        "kind": "activity",
        "family": activity["family"],
        "description": activity.get("description", ""),
        "modules": activity.get("modules", []),
        "optional": activity.get("optional", []),
        "terms": activity.get("terms", {}),
        "settings": activity.get("settings", {}),
    }
    if activity.get("branding"):
        manifest["branding"] = activity["branding"]
    for key in ("home", "menu", "dashboard", "roles"):
        if key in merged:
            manifest[key] = merged[key]
    positions_file = folder / "positions.json"
    if positions_file.is_file():
        manifest["positions"] = json.loads(positions_file.read_text(encoding="utf-8"))

    files: dict[str, bytes] = {
        "manifest.json": (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    }
    for variant_file in sorted(folder.glob("variants/*/variant.json")):
        variant = json.loads(variant_file.read_text(encoding="utf-8"))
        module = variant_file.parent.name
        packaged = {"module": module, **{k: variant[k] for k in PACKAGE_VARIANT_KEYS if k in variant and k != "module"}}
        files[f"variants/{module}/variant.json"] = (
            json.dumps(packaged, ensure_ascii=False, indent=2) + "\n"
        ).encode("utf-8")
    return files
