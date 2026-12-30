"""Pluggable Module Loader & Auto-Discovery Engine for Mizan ERP.
 
Scans the `modules/` directory, discovers self-contained modules via `manifest.json`,
manages module-level configuration schemas & persistence, and dynamically registers
API routers.
"""
from __future__ import annotations

import importlib
import importlib.util
import json
import logging
import math
import pkgutil
import re
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import APIRouter
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog import GENERAL, activities, families, family_of
from app.platform.settings.models import StoreSetting

logger = logging.getLogger("mizan.modules")

APP_DIR = Path(__file__).resolve().parents[1]
# Where modules live (ADR-010): each activity's own folder, activities/<activity>/modules/<id>/,
# plus the platform's own modules and the connectors to outside systems.
ACTIVITIES_DIR = APP_DIR / "activities"
PLATFORM_DIR = APP_DIR / "platform"
INTEGRATIONS_DIR = APP_DIR / "integrations"


@dataclass
class SettingField:
    key: str
    label: str
    type: str  # "boolean", "number", "string", "select"
    default: Any
    description: str = ""
    options: list[str] | None = None


class SettingsError(ValueError):
    """A module setting that its manifest doesn't declare, or a value of the wrong kind."""


SETTING_TEXT_MAX = 500


def setting_problem(field: SettingField | None, key: str, value: Any) -> str | None:
    """What is wrong with `value` for the declared setting `field` (None: nothing; null always
    passes: it puts the key back to its default)."""
    if field is None:
        return f"إعداد غير معروف: {str(key)[:64]}"
    if value is None:
        return None
    if field.type == "boolean":
        ok = isinstance(value, bool)
    elif field.type == "number":
        ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    elif field.type == "select":
        ok = isinstance(value, str) and value in (field.options or [])
    else:
        ok = isinstance(value, str) and len(value) <= SETTING_TEXT_MAX
    if ok:
        return None
    expected = {"boolean": "نعم/لا", "number": "رقم", "select": "إحدى القيم: " + "، ".join(field.options or [])}
    return f"قيمة غير صالحة لـ «{field.label}»: المطلوب {expected.get(field.type, f'نص حتى {SETTING_TEXT_MAX} حرف')}"


@dataclass
class ModuleManifest:
    id: str
    name: str
    name_en: str
    category: str
    version: str
    icon: str
    description: str
    target_business_types: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    is_core: bool = False
    is_installed: bool = False
    badge: str | None = None
    nav_items: list[dict[str, Any]] = field(default_factory=list)
    settings_schema: list[SettingField] = field(default_factory=list)
    activity: str = GENERAL
    kind: str = "business"
    # A system module is part of the ERP itself, not something the owner installs: always on, not
    # listed in the module centre or the marketplace, cannot be removed. Only platform modules.
    system: bool = False
    description_en: str = ""
    # False: it does nothing alone (scheduling). It comes with the module that needs it, and the modules page never shows it.
    offered: bool = True


# Manifest v2 (ADR-006): the module's home activity (its family comes from it) and its kind.
MODULE_KINDS = ("business", "platform", "integration")
MODULE_ID = re.compile(r"^[a-z][a-z0-9_]*$")


def manifest_problems(data: dict[str, Any]) -> list[str]:
    """What's wrong with a manifest against schema v2 (empty when valid)."""
    problems = []
    for key in ("id", "name", "version", "activity"):
        if not isinstance(data.get(key), str) or not data.get(key):
            problems.append(f"'{key}' is required")
    if isinstance(data.get("id"), str) and not MODULE_ID.match(data["id"]):
        problems.append(f"id '{data['id']}' must be lowercase letters, digits and underscores")
    if data.get("activity") and data["activity"] not in activities():
        problems.append(f"unknown activity '{data['activity']}'")
    if data.get("kind", "business") not in MODULE_KINDS:
        problems.append(f"kind must be one of {MODULE_KINDS}")
    if "system" in data and (not isinstance(data["system"], bool) or (data["system"] and data.get("kind") != "platform")):
        problems.append("'system' must be true or false, and only a platform module can be a system module")
    if data.get("status", "active") not in ("active", "planned"):
        problems.append("status must be 'active' or 'planned'")
    if not isinstance(data.get("offered", True), bool):
        problems.append("'offered' must be true or false")
    if not isinstance(data.get("srs", []), list):
        problems.append("'srs' must be a list of SRS requirement ids")
    if "category" in data:
        problems.append("'category' is replaced by 'activity' (the family comes from it)")
    for key in ("permissions", "screens", "widgets", "variants"):
        if not isinstance(data.get(key, []), list):
            problems.append(f"'{key}' must be a list")
    if not isinstance(data.get("forms", {}), dict):
        problems.append("'forms' must map a record to its form's built-in fields")
    if data.get("kind", "business") == "business" and "standard" not in data.get("variants", ["standard"]):
        problems.append("'variants' must include 'standard'")
    deps = data.get("dependencies", [])
    if not isinstance(deps, list) or not all(isinstance(d, str) for d in deps):
        problems.append("'dependencies' must be a list of module ids")
    return problems


# A setting's type in settings.json, as the module's own store checks it (SettingField.type). The types
# not here hold no value.
STORED_TYPES = {"boolean": "boolean", "number": "number", "choice": "select", "text": "string", "long_text": "string", "image": "string", "many": "string", "hours": "string"}


def declared_settings(folder: Path) -> dict[str, Any]:
    """The folder's settings.json: the settings pages, sections and settings its owner declares
    (framework/settings.py)."""
    f = folder / "settings.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}


def _stored_fields(folder: Path) -> list[SettingField]:
    return [
        SettingField(key=s["key"], label=s["label"], type=STORED_TYPES[s["type"]], default=s.get("default"),
                     description=s.get("help", ""), options=[o["value"] for o in s["options"]] if s.get("options") else None)
        for section in declared_settings(folder).get("sections", [])
        for s in section.get("settings", []) if s["type"] in STORED_TYPES
    ]


def manifest_files() -> list[Path]:
    """Every module's manifest.json: activities/<activity>/modules/<module>/, platform/<module>/ and
    integrations/<module>/."""
    def dirs(root: Path) -> list[Path]:
        if not root.exists():
            return []
        return sorted(d for d in root.iterdir() if d.is_dir() and not d.name.startswith(("_", ".")))

    def manifests_in(root: Path) -> list[Path]:
        return [m / "manifest.json" for m in dirs(root) if (m / "manifest.json").exists()]

    # Mount order: the platform's modules, the general modules (the core ERP), every other
    # activity's modules, then integrations.
    activities = sorted(dirs(ACTIVITIES_DIR), key=lambda a: (a.name != "general", a.name))
    files = manifests_in(PLATFORM_DIR)
    for activity in activities:
        files += manifests_in(activity / "modules")
    return files + manifests_in(INTEGRATIONS_DIR)


def code_in(folder: Path, name: str) -> str | None:
    """The dotted name to import for `name`.py in a folder under app/, or None when it has none.

    Python's import system is asked, never the disk: the on-site server ships compiled modules and no .py
    files (installer/server/mizan-server.spec), so looking for one there finds nothing. A folder outside
    app/ is a developer's package: declarations, no code."""
    dotted, spec = _spec_in(folder, name)
    # A plain folder of that name is found too, as a namespace package: it has nothing to run.
    return dotted if spec and (spec.origin or spec.submodule_search_locations is None) else None


def files_in(folder: Path, name: str) -> list[str]:
    """The dotted names to import for `name`.py in a folder under app/, or for every file of its `name`/."""
    dotted, spec = _spec_in(folder, name)
    if spec is None:
        return []
    return [dotted, *(m.name for m in pkgutil.iter_modules(spec.submodule_search_locations or (), f"{dotted}."))]


def _spec_in(folder: Path, name: str) -> tuple[str, Any]:
    if not folder.is_relative_to(APP_DIR):
        return "", None
    dotted = ".".join(("app", *folder.relative_to(APP_DIR).parts, name))
    try:
        return dotted, importlib.util.find_spec(dotted)
    except ModuleNotFoundError as err:
        if err.name and f"{dotted}.".startswith(f"{err.name}."):
            return dotted, None  # one of the folders above it holds no code
        raise


def module_dirs() -> dict[str, Path]:
    """Module id → its folder."""
    return {mid: Path(data["_dir"]) for mid, data in manifest_index().items()}


@lru_cache(maxsize=1)
def read_manifests() -> tuple[tuple[Path, dict[str, Any] | None, Exception | None], ...]:
    """Every module manifest read and parsed once, in mount order: (folder, data, error).

    Both the catalogue (`manifest_index`) and the registry (`discover_modules`) need all of
    them, and a boot used to read and parse the same files twice, once for each. This is
    the one read. A manifest that will not parse comes back with `data` None and its error,
    so the registry can still report it (registry.errors) and the catalogue can still skip it.
    """
    read: list[tuple[Path, dict[str, Any] | None, Exception | None]] = []
    for f in manifest_files():
        try:
            read.append((f.parent, json.loads(f.read_text(encoding="utf-8")), None))
        except Exception as err:  # noqa: BLE001 - one broken manifest must not stop the boot
            read.append((f.parent, None, err))
    return tuple(read)


@lru_cache(maxsize=1)
def manifest_index() -> dict[str, dict[str, Any]]:
    """Module id → raw manifest, read from the files only (no module code is imported).
    For callers that need the catalogue without loading every module (admin API, dependency
    resolution); the registry reads the same files (read_manifests), so neither parses twice."""
    index: dict[str, dict[str, Any]] = {}
    for folder, data, _error in read_manifests():
        if data is None:
            continue  # reported by the registry (registry.errors)
        if data.get("status") == "planned":
            continue  # laid out, not built: not part of the catalogue
        index.setdefault(data.get("id", folder.name), {**data, "_dir": str(folder)})
    return index


class ModuleRegistry:
    def __init__(self) -> None:
        self.modules_dir = ACTIVITIES_DIR
        self._manifests: dict[str, ModuleManifest] = {}
        self._routers: dict[str, APIRouter] = {}
        self._discovered = False
        # Problems found while discovering modules. The API still starts without the broken
        # module, but tests/CI fail on any entry (see tests/test_module_registry.py).
        self.errors: list[str] = []

    def _load_module_from_dir(
        self,
        entry: Path,
        data: dict[str, Any] | None = None,
        error: Exception | None = None,
    ) -> None:
        """Mount one module directory: check its manifest, then import its router.

        `data` and `error` are the parsed manifest and its parse error, from the one shared read
        of every manifest (`read_manifests`); called without them (by hand, in a test) the file
        is read here instead."""
        manifest_file = entry / "manifest.json"
        if data is None and error is None:
            if not manifest_file.exists():
                return
            try:
                data = json.loads(manifest_file.read_text(encoding="utf-8"))
            except Exception as err:  # noqa: BLE001 - reported below, as before
                error = err
        if error is not None:
            logger.error("Failed to parse module manifest at %s: %s", manifest_file, error)
            self.errors.append(f"{manifest_file}: invalid manifest: {error!r}")
            return

        try:
            problems = manifest_problems(data)
            if problems:
                self.errors.append(f"{manifest_file}: " + "; ".join(problems))
                return
            if data.get("status") == "planned":
                return  # described and laid out, not built: never mounted or offered
            fields_raw = data.get("settings_schema", [])
            settings_schema = [
                SettingField(
                    key=f["key"],
                    label=f.get("label", f["key"]),
                    type=f.get("type", "string"),
                    default=f.get("default"),
                    description=f.get("description", ""),
                    options=f.get("options"),
                )
                for f in fields_raw
            ] + _stored_fields(entry)

            manifest = ModuleManifest(
                id=data["id"],
                name=data["name"],
                name_en=data.get("name_en", data["name"]),
                category=family_of(data["activity"]) or GENERAL,
                activity=data["activity"],
                kind=data.get("kind", "business"),
                system=bool(data.get("system", False)),
                offered=data.get("offered", True),
                version=data.get("version", "1.0.0"),
                icon=data.get("icon", "Blocks"),
                description=data.get("description", ""),
                description_en=data.get("description_en", ""),
                target_business_types=data.get("target_business_types", []),
                dependencies=data.get("dependencies", []),
                is_core=data.get("is_core", False),
                badge=data.get("badge"),
                nav_items=data.get("nav_items", []),
                settings_schema=settings_schema,
            )
            if manifest.id in self._manifests:
                self.errors.append(f"{entry}: module id '{manifest.id}' is already used by another module")
                return
            self._manifests[manifest.id] = manifest
            logger.info("Discovered module: %s v%s (path: %s)", manifest.id, manifest.version, entry)

            # The module's router.py, if it has one (activities/<activity>/modules/<module>/router.py).
            if dotted := code_in(entry, "router"):
                try:
                    mod = importlib.import_module(dotted)
                    if hasattr(mod, "router") and isinstance(mod.router, APIRouter):
                        self._routers[manifest.id] = mod.router
                        logger.info("Mounted router for module: %s (%s)", manifest.id, dotted)
                except Exception as err:
                    logger.error("Failed to load router for module %s: %s", manifest.id, err)
                    self.errors.append(f"{entry}: router failed to load: {err!r}")

        except Exception as err:
            logger.error("Failed to parse module manifest at %s: %s", manifest_file, err)
            self.errors.append(f"{manifest_file}: invalid manifest: {err!r}")

    def discover_modules(self) -> dict[str, ModuleManifest]:
        """Load every module that has a manifest.json (top-level or in an activity folder).

        The manifests come from `read_manifests`, the same one read the catalogue uses: this
        used to parse them all a second time, on every boot."""
        if self._discovered:
            return self._manifests

        for folder, data, error in read_manifests():
            self._load_module_from_dir(folder, data, error)

        for manifest in self._manifests.values():
            for dep in manifest.dependencies:
                if dep not in self._manifests:
                    self.errors.append(f"module '{manifest.id}' depends on unknown module '{dep}'")
        self._discovered = True
        return self._manifests

    def get_categories(self) -> list[dict[str, Any]]:
        """The families modules are grouped by (a module's family is its activity's)."""
        return list(families().values())

    def get_manifest(self, module_id: str) -> ModuleManifest | None:
        if not self._discovered:
            self.discover_modules()
        return self._manifests.get(module_id)

    def get_all_manifests(self) -> list[ModuleManifest]:
        if not self._discovered:
            self.discover_modules()
        return list(self._manifests.values())

    def get_routers(self) -> dict[str, APIRouter]:
        if not self._discovered:
            self.discover_modules()
        return self._routers

    async def get_settings(self, db: AsyncSession, module_id: str) -> dict[str, Any]:
        """Get the schema and current values for a module's settings."""
        manifest = self.get_manifest(module_id)
        if not manifest:
            raise KeyError(f"Module '{module_id}' not found")

        # Build defaults from schema
        defaults = {field.key: field.default for field in manifest.settings_schema}

        # Query database for saved settings
        key = f"mod_settings_{module_id}"
        stmt = select(StoreSetting).where(StoreSetting.key == key)
        result = await db.execute(stmt)
        row = result.scalar_one_or_none()

        saved_values: dict[str, Any] = {}
        if row and row.value:
            try:
                saved_values = json.loads(row.value)
            except Exception:
                saved_values = {}
        if not isinstance(saved_values, dict):
            saved_values = {}

        # Defaults, then the saved values of the keys the manifest still declares (a key a module
        # dropped stays in the row but is neither shown nor sent back).
        merged_values = {**defaults, **{k: v for k, v in saved_values.items() if k in defaults}}

        return {
            "module_id": module_id,
            "module_name": manifest.name,
            "schema": [asdict(f) for f in manifest.settings_schema],
            "values": merged_values,
        }

    def starting_settings(self, module_id: str, activity_id: str | None) -> dict[str, Any]:
        """The values the activity starts a module's own settings with: its variant's (or
        activity.json's) defaults for keys the module's settings form declares, where they differ
        from the form's own (a dental clinic's treatments catalogue is on)."""
        from app.framework import variants

        manifest = self.get_manifest(module_id)
        fields = {f.key: f for f in manifest.settings_schema} if manifest else {}
        return {k: v for k, v in variants.setting_defaults(module_id, activity_id).items()
                if k in fields and v != fields[k].default and not setting_problem(fields[k], k, v)}

    def start_settings(self, db: AsyncSession, activity_id: str | None, modules: list[str]) -> None:
        """Write them for a new workspace (bound), as the owner's own switches: they show on the
        module's settings and can be changed there. Existing workspaces are never touched. The
        caller commits."""
        for module_id in modules:
            if values := self.starting_settings(module_id, activity_id):
                db.add(StoreSetting(key=f"mod_settings_{module_id}", value=json.dumps(values, ensure_ascii=False)))

    async def save_settings(
        self, db: AsyncSession, module_id: str, new_values: dict[str, Any]
    ) -> dict[str, Any]:
        """`write_settings`, committed: the module's settings as they are now."""
        await self.write_settings(db, module_id, new_values)
        await db.commit()
        return await self.get_settings(db, module_id)

    async def write_settings(self, db: AsyncSession, module_id: str, new_values: dict[str, Any]) -> None:
        """Change the settings sent and keep the others (a partial update: saving one key used to
        drop every other saved value). Each value is checked against what the module declares
        (SettingsError, a 422 at the API); null puts a key back to its default. The saved row is
        locked while it is merged, so two saves at once both count. The caller commits."""
        manifest = self.get_manifest(module_id)
        if not manifest:
            raise KeyError(f"Module '{module_id}' not found")
        if not isinstance(new_values, dict):
            raise SettingsError("الإعدادات يجب أن تكون قائمة مفاتيح وقيم")
        fields = {f.key: f for f in manifest.settings_schema}
        problems = [problem for k, v in new_values.items() if (problem := setting_problem(fields.get(k), k, v))]
        if problems:
            raise SettingsError("؛ ".join(problems))

        from app.platform.tenancy.context import current_tenant_id

        key = f"mod_settings_{module_id}"
        await db.execute(text(
            "INSERT INTO store_settings (id, tenant_id, key, value) "
            "VALUES (gen_random_uuid(), COALESCE(CAST(:t AS uuid), NULLIF(current_setting('app.tenant_id', true), '')::uuid), :k, '{}') "
            "ON CONFLICT (tenant_id, key) DO NOTHING"
        ), {"t": current_tenant_id.get(), "k": key})
        row = (await db.execute(select(StoreSetting).where(StoreSetting.key == key).with_for_update())).scalar_one()
        try:
            saved = json.loads(row.value) if row.value else {}
        except ValueError:
            saved = {}
        if not isinstance(saved, dict):
            saved = {}
        for k, v in new_values.items():
            if v is None:
                saved.pop(k, None)
            else:
                saved[k] = v
        row.value = json.dumps(saved, ensure_ascii=False)


# Global registry singleton
registry = ModuleRegistry()
