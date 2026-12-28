"""The system's structure as rules (ADR-022 D8), read from the running route table, the manifests and
the source's imports. `test_structure.py` compares what they find with `structure_baseline.json`.

Fixed something on the list? Take it off, from system/erp/backend:

    python -m tests.structure_rules --prune

It only removes entries. There is no command that adds one.
"""
from __future__ import annotations

import ast
import json
import re
import sys
import typing
from collections import Counter
from collections.abc import Iterator
from dataclasses import is_dataclass
from pathlib import Path

from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel

APP = Path(__file__).resolve().parents[4] / "system/core/backend/app"
BASELINE = Path(__file__).with_name("structure_baseline.json")

# Addresses outside the modules' own: the platform's engines (no manifest, so no id to go by), and
# the few a platform module has beside its id. No module may take one of these as its id.
RESERVED = {
    "app": ("", "health", "version", "uploads"),
    "system_api": ("platform", "tenants"),
    "platform/archive": ("archive",),
    "platform/auth": ("auth", "account", "users"),
    "platform/billing": ("billing",),
    "platform/community": ("ext",),
    "platform/marketplace": ("modules",),
    "platform/notifications": ("notifications",),
    "platform/permissions": ("authz",),
    "platform/printing": ("print",),
    "platform/settings": ("settings",),
    "platform/updates": ("updater",),
}

# The one file that may import every module: it loads their models.
MODEL_REGISTRY = "models/registry.py"
_MODULE_PATH = re.compile(r"app\.(?:activities\.\w+\.modules|integrations)\.(\w+)(?:\.\w+)*(?::\w+)?")


# ── Routes ──────────────────────────────────────────────────────────────────────────────────────

def _api_routes(app) -> Iterator[APIRoute]:
    return (r for r in app.routes if isinstance(r, APIRoute))


def _names(route: APIRoute) -> list[str]:
    """"GET /sales/{}" for each method. A parameter's name doesn't make another address."""
    path = re.sub(r"\{[^}]*\}", "{}", route.path)
    return [f"{method} {path}" for method in sorted(route.methods - {"HEAD", "OPTIONS"})]


def _served_by(route: APIRoute) -> tuple[str, str]:
    """(owner, module id) of the code that answers: ("inventory", "inventory"), ("platform/auth", "")."""
    parts = route.endpoint.__module__.split(".")
    if parts[:2] == ["app", "activities"] and len(parts) > 4:
        return parts[4], parts[4]
    if parts[0] == "app" and len(parts) > 2 and parts[1] in ("platform", "integrations"):
        has_manifest = (APP / parts[1] / parts[2] / "manifest.json").is_file()
        return f"{parts[1]}/{parts[2]}", parts[2] if has_manifest else ""
    return parts[0], ""


def duplicate_routes(app) -> list[str]:
    """The same method and path registered twice: only the first ever answers."""
    seen = Counter(name for route in _api_routes(app) for name in _names(route))
    return sorted(name for name, times in seen.items() if times > 1)


def _own_address(route: APIRoute) -> bool:
    owner, module_id = _served_by(route)
    return route.path.strip("/").split("/")[0] in (*RESERVED.get(owner, ()), *([module_id.replace("_", "-")] if module_id else []))


def foreign_segments(app) -> list[str]:
    """Addresses that don't start with their module's id: "products <- inventory". An old address kept for
    clients that still call it is fine (ADR-022 D7): hidden from OpenAPI, and the same function answers at
    its own address too."""
    routes = list(_api_routes(app))
    at_home = {route.endpoint for route in routes if _own_address(route)}
    found = set()
    for route in routes:
        if _own_address(route) or (not route.include_in_schema and route.endpoint in at_home):
            continue
        parts = route.path.strip("/").split("/")
        found.add(f"{'/'.join(parts[:2]) if parts[0] == 'modules' else parts[0]} <- {_served_by(route)[0]}")
    return sorted(found)


def _has_fields(model) -> bool:
    """A model with named fields, alone or in a list, a union or a dict's values. A bare dict or Any is not one."""
    if isinstance(model, type) and (issubclass(model, BaseModel) or is_dataclass(model) or typing.is_typeddict(model)):
        return True
    args = [a for a in typing.get_args(model) if a is not type(None)]
    if typing.get_origin(model) is dict:
        args = args[1:]
    elif typing.get_origin(model) is typing.Annotated:
        args = args[:1]
    return bool(args) and all(_has_fields(a) for a in args)


def no_response_model(app) -> list[str]:
    """Routes that answer JSON without saying which fields. A page or a file declares its `response_class`."""
    found = set()
    for route in _api_routes(app):
        response_class = getattr(route.response_class, "value", route.response_class)
        if route.status_code == 204 or not issubclass(response_class, JSONResponse) or _has_fields(route.response_model):
            continue
        found.update(_names(route))
    return sorted(found)


# ── Imports ─────────────────────────────────────────────────────────────────────────────────────

def _manifests(root: Path) -> dict[str, dict]:
    """Module id -> its manifest, for every module in the tree, planned ones too."""
    files = (*root.glob("activities/*/modules/*/manifest.json"), *root.glob("integrations/*/manifest.json"))
    return {f.parent.name: json.loads(f.read_text(encoding="utf-8")) for f in files}


def _imported_modules(tree: ast.AST, package: list[str]) -> set[str]:
    """The modules a file uses: by any import (at the top, in a function, relative), and by a module path
    written as a string for importlib."""
    dotted = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            dotted.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = package[:len(package) - node.level + 1] if node.level else []
            prefix = ".".join([*base, *([node.module] if node.module else [])])
            dotted.update(f"{prefix}.{alias.name}" for alias in node.names)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            dotted.add(node.value)
    return {m.group(1) for name in dotted if (m := _MODULE_PATH.fullmatch(name))}


def _imports(root: Path) -> Iterator[tuple[tuple[str, ...], str]]:
    """(the file's path in parts, the module it imports)."""
    for file in sorted(root.rglob("*.py")):
        parts = file.relative_to(root).parts
        if "tests" in parts or "module_template" in parts:
            continue
        tree = ast.parse(file.read_text(encoding="utf-8"))
        for target in sorted(_imported_modules(tree, ["app", *parts[:-1]])):
            yield parts, target


def platform_imports(root: Path = APP) -> list[str]:
    """Shared code that imports a module instead of letting it register: "platform/site/orders.py -> storefront"."""
    return sorted(f"{'/'.join(parts)} -> {target}" for parts, target in _imports(root)
                  if parts[0] not in ("activities", "integrations") and "/".join(parts) != MODEL_REGISTRY)


def module_imports(root: Path = APP) -> list[str]:
    """A module that imports one its manifest's `dependencies` don't name. An activity's variant of a
    module may also import what the variant `uses`. (An activity's own seed.py isn't a module's.)"""
    manifests, found = _manifests(root), []
    for parts, target in _imports(root):
        if parts[0] == "integrations" and len(parts) > 2:
            source, uses = parts[1], []
        elif parts[0] == "activities" and len(parts) > 4 and parts[2] in ("modules", "variants"):
            source, uses = parts[3], []
            if parts[2] == "variants":
                variant = root.joinpath(*parts[:4], "variant.json")
                uses = json.loads(variant.read_text(encoding="utf-8")).get("uses", []) if variant.is_file() else []
        else:
            continue
        if target not in (source, *manifests.get(source, {}).get("dependencies", []), *uses):
            found.append(f"{'/'.join(parts)} -> {target}")
    return sorted(found)


# ── Names (D12) ─────────────────────────────────────────────────────────────────────────────────

REPO = APP.parents[3]
CORE = ("system/core/backend/app", "system/erp/backend", "website/backend", "owner/backend", "admin/backend",
        "system/core/frontend/src", "system/erp/frontend/src", "website/frontend/src", "owner/frontend/src", "admin/frontend/src")
# Not the core: the modules themselves, tests, what a build leaves, the frozen migrations, and the website's
# marketing pages and developer docs, which are content.
_NOT_CORE = re.compile(r"/(activities|integrations|module_template|tests?|__tests__|node_modules|dist|\.venv)/|\.test\.|/db/migrations\.py$"
                       r"|^website/frontend/src/(analytics|seo|features/(marketing|developers))/(?!OnboardingWizard)")
_OTHER_APPS = re.compile(r"^(website|owner|admin)/|^system/core/frontend/")
_TEXT = re.compile(r"""(["'`])((?:\\.|(?!\1).)*?)\1""")
# The same word, meaning something else there.
NOT_THE_MODULE = {
    "system/core/backend/app/platform/site/render.py -> hr",  # the HTML tag
    "system/core/backend/app/platform/printing/routes/__init__.py -> contacts",  # the shop's phone numbers on a page
    *(f"{file} -> {activity}" for activity in ("pharmacy", "restaurant")  # activities, by their name
      for file in ("owner/frontend/src/lib/format.ts", "system/erp/frontend/src/platform/site/simple/wizardModel.ts")),
}
_SCREENS_OF = re.compile(r"activities/\w+/modules/(\w+)")


def _named_in(text: str, ids: set[str]) -> set[str]:
    """The modules a string names: "sales", "sales:read", "inventory.products", "sales|pos"."""
    words = [] if len(text) > 200 or " " in text.strip() else text.strip().split("|")
    return {m[1] for word in words if (m := re.match(r"([a-z][a-z0-9_]*)(?:$|[:.][a-z*])", word)) and m[1] in ids}


def core_names(repo: Path = REPO) -> list[str]:
    """A core file that names a business module or a connector: "system/erp/frontend/src/App.tsx -> sales".
    Python imports are `platform_imports`' for shared code, and counted here for the other apps."""
    ids = {i for i, m in _manifests(repo / CORE[0]).items() if m.get("status", "active") == "active"}
    found = set()
    for root in CORE:
        for file in (repo / root).rglob("*"):
            rel = file.relative_to(repo).as_posix()
            if file.suffix not in (".py", ".ts", ".tsx") or _NOT_CORE.search(rel):
                continue
            source = file.read_text(encoding="utf-8")
            if file.suffix == ".py":
                tree = ast.parse(source)
                docs = {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef,
                        ast.AsyncFunctionDef)) and n.body and isinstance(n.body[0], ast.Expr)}
                texts = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]
                names = set() if root == CORE[0] else _imported_modules(tree, ["app"])
            else:
                texts = [m[2] for m in _TEXT.finditer(re.sub(r"(?m)^\s*(//|\*|/\*).*$|appUrl\([\"']website[\"']", "", source))]
                names = {m[1] for t in texts if (m := _SCREENS_OF.search(t))}
            for text in texts:
                names |= _named_in(text, ids)
            if _OTHER_APPS.search(rel):
                names.discard("website")  # an app's name there, not the module's
            found |= {f"{rel} -> {name}" for name in names}
    return sorted(found - NOT_THE_MODULE)


# ── The baseline ────────────────────────────────────────────────────────────────────────────────

def violations(app, root: Path = APP) -> dict[str, list[str]]:
    return {
        "duplicate_routes": duplicate_routes(app),
        "foreign_segments": foreign_segments(app),
        "no_response_model": no_response_model(app),
        "platform_imports": platform_imports(root),
        "module_imports": module_imports(root),
        "core_names": core_names(),
    }


def load(text: str | None = None) -> dict[str, list[str]]:
    return json.loads(BASELINE.read_text(encoding="utf-8") if text is None else text)


def compare(found: dict[str, list[str]], baseline: dict[str, list[str]]) -> tuple[dict, dict]:
    """(new: broken now and not on the list, fixed: on the list and no longer broken), by rule."""
    new = {rule: sorted(set(names) - set(baseline.get(rule, []))) for rule, names in found.items()}
    fixed = {rule: sorted(set(names) - set(found[rule])) for rule, names in baseline.items() if rule in found}
    return {r: n for r, n in new.items() if n}, {r: n for r, n in fixed.items() if n}


def _counted_as(rule: str, name: str) -> str:
    """An import counts for its folder, so a file renamed inside its module is not a new violation; so does a name."""
    if not rule.endswith(("_imports", "_names")):
        return name
    file, _, target = name.partition(" -> ")
    if rule == "core_names":
        return f"{file.rpartition('/')[0]} -> {target}"
    parts = file.split("/")
    return f"{'/'.join(parts[:4] if parts[0] == 'activities' else parts[:2])} -> {target}"


def grown(baseline: dict[str, list[str]], before: dict[str, list[str]]) -> list[str]:
    """What a change adds to the list, compared with the list it started from."""
    out = []
    for rule, names in baseline.items():
        if rule not in before:
            continue  # the change that brings a rule brings its list
        added = (Counter(_counted_as(rule, n) for n in names)
                 - Counter(_counted_as(rule, n) for n in before.get(rule, [])))
        out += [f"{rule}: {name}" for name in sorted(added)]
    return out


def prune() -> int:
    """Take the fixed entries off the list. Returns how many."""
    from main import app

    baseline = load()
    _new, fixed = compare(violations(app), baseline)
    kept = {rule: [n for n in names if n not in fixed.get(rule, [])] for rule, names in baseline.items()}
    BASELINE.write_text(json.dumps(kept, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return sum(map(len, fixed.values()))


if __name__ == "__main__":
    if sys.argv[1:] != ["--prune"]:
        sys.exit(__doc__)
    print(f"{prune()} fixed entries taken off {BASELINE.name}")
