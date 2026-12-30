"""The system's structure only gets better (ADR-022 D8).

Five rules over the running routes, the manifests and the imports (`structure_rules.py`):
  1. a method and path is registered once;
  2. a module's addresses start with its id;
  3. a route says which fields it answers (a response model);
  4. platform code doesn't import a module;
  5. a module imports only the modules its manifest's `dependencies` name.

What broke them before is in `structure_baseline.json`. A new violation fails, a fixed one still on the
list fails, and the list may not grow.
"""
import json
import os
import subprocess
from pathlib import Path
from typing import Annotated, Any

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from main import app
from tests import structure_rules as rules

HOW = {
    "duplicate_routes": "two routes with the same method and path: only the first answers",
    "foreign_segments": "start the path with the module's id (/inventory/products), or /<engine> for the platform's own",
    "no_response_model": "declare a response_model with named fields (dict and Any don't count), or the response_class of a page or file",
    "platform_imports": "platform code can't import a module: let the module register (router.py, listeners.py, seed.py, storefront/provider.py)",
    "module_imports": "name the module in the manifest's `dependencies` or in a feature's `needs`, or announce an event (framework/events.py)",
}


@pytest.fixture(scope="module")
def found():
    return rules.violations(app)


def test_nothing_new_breaks_the_structure(found):
    new, _fixed = rules.compare(found, rules.load())
    assert not new, "\n" + "\n".join(f"{HOW[rule]}:\n    " + "\n    ".join(names) for rule, names in new.items())


def test_what_is_fixed_leaves_the_list(found):
    _new, fixed = rules.compare(found, rules.load())
    assert not fixed, "fixed, so take them off the list (python -m tests.structure_rules --prune):\n" + json.dumps(fixed, indent=1)


def test_the_list_only_shrinks():
    """Against the list the change started from: the pull request's base in CI, the merge base on a computer,
    master's own list when neither is known (CI started by hand)."""
    def git(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", *args], cwd=rules.BASELINE.parent, capture_output=True, text=True)

    base = os.environ.get("STRUCTURE_BASE", "")
    if not base.strip("0"):
        base = git("merge-base", "HEAD", "origin/master").stdout.strip() or "master"
    if git("cat-file", "-e", f"{base}^{{commit}}").returncode:
        fetched = git("fetch", "--no-tags", "--depth=1", "origin", base)
        assert fetched.returncode == 0, fetched.stderr
        base = git("rev-parse", "FETCH_HEAD").stdout.strip()
    if not git("ls-tree", "--name-only", base, f"./{rules.BASELINE.name}").stdout:
        return  # the change that brings the list: there is nothing before it
    before = git("show", f"{base}:./{rules.BASELINE.name}")
    assert before.returncode == 0, before.stderr
    grown = rules.grown(rules.load(), rules.load(before.stdout))
    assert not grown, "the list may only shrink; fix these instead of adding them:\n  " + "\n  ".join(grown)


def test_no_module_takes_a_reserved_address():
    ids = {f.parent.name.replace("_", "-") for f in (*rules.APP.glob("activities/*/modules/*/manifest.json"),
                                                     *rules.APP.glob("integrations/*/manifest.json"))}
    assert not ids & {segment for segments in rules.RESERVED.values() for segment in segments}


# ── Each rule, on a planted example ─────────────────────────────────────────────────────────────

class Product(BaseModel):
    name: str


def _api(*routes, module: str = "app.activities.general.modules.inventory.router") -> FastAPI:
    """An API whose routes, (method, path, route options), are served by `module`."""
    api, router = FastAPI(openapi_url=None), APIRouter()
    for method, path, options in routes:
        async def answer():
            return None
        answer.__module__ = module
        router.add_api_route(path, answer, methods=[method], **{"response_model": Product, **options})
    api.include_router(router)
    return api


def test_planted_duplicate_route():
    api = _api(("GET", "/inventory/products/{id}", {}), ("GET", "/inventory/products/{product_id}", {}),
               ("PUT", "/inventory/products/{id}", {}), ("GET", "/inventory/products", {}))
    assert rules.duplicate_routes(api) == ["GET /inventory/products/{}"]


@pytest.mark.parametrize("module, path, expected", [
    ("app.activities.general.modules.inventory.routes.stock", "/inventory/stock", []),
    ("app.activities.general.modules.inventory.routes.stock", "/warehouses", ["warehouses <- inventory"]),
    ("app.activities.general.modules.inventory.routes.stock", "/sales/stock", ["sales <- inventory"]),
    ("app.activities.general.modules.inventory.routes.stock", "/modules/inventory/stock", ["modules/inventory <- inventory"]),
    ("app.activities.maintenance.modules.field_service.router", "/field-service/orders", []),
    ("app.integrations.pos_hardware.router", "/pos-hardware/config", []),
    ("app.platform.site.router", "/site/pages", []),
    ("app.platform.site.orders", "/orders", ["orders <- platform/site"]),
    ("app.platform.auth.router", "/users/{id}", []),
    ("app.platform.audit.router", "/audit", []),
    ("app.platform.mailbox.router", "/mailbox", ["mailbox <- platform/mailbox"]),  # a new engine asks for its place in RESERVED
    ("system_api.routers.platform", "/reports", ["reports <- system_api"]),
])
def test_planted_foreign_segment(module, path, expected):
    assert rules.foreign_segments(_api(("GET", path, {}), module=module)) == expected


def test_an_old_address_may_stay_as_a_hidden_alias():
    """A module that moved answers at its old address for a while (ADR-022 D7)."""
    def moved(home: str | None, hidden: bool) -> list[str]:
        async def tickets():
            return None
        tickets.__module__ = "app.activities.general.modules.repairs.router"
        api = FastAPI(openapi_url=None)
        if home:
            api.add_api_route(home, tickets, response_model=Product)
        api.add_api_route("/site/maintenance", tickets, response_model=Product, include_in_schema=not hidden)
        return rules.foreign_segments(api)

    assert moved("/repairs/tickets", hidden=True) == []
    assert moved("/repairs/tickets", hidden=False) == ["site <- repairs"]  # a second address, not an old one
    assert moved(None, hidden=True) == ["site <- repairs"]                 # hiding it doesn't excuse it


@pytest.mark.parametrize("options, passes", [
    ({"response_model": None}, False),
    ({"response_model": dict}, False),
    ({"response_model": dict[str, Any]}, False),
    ({"response_model": list[dict]}, False),
    ({"response_model": Product | dict}, False),
    ({"response_model": Product}, True),
    ({"response_model": list[Product] | None}, True),
    ({"response_model": dict[str, Annotated[Product, "by code"]]}, True),
    ({"response_model": None, "response_class": HTMLResponse}, True),
    ({"response_model": None, "status_code": 204}, True),
])
def test_planted_route_without_a_response_model(options, passes):
    api = _api(("GET", "/inventory/products", options))
    assert rules.no_response_model(api) == ([] if passes else ["GET /inventory/products"])


def _tree(root: Path, files: dict[str, str]) -> Path:
    modules = "activities/general/modules"
    for path, text in {
        f"{modules}/sales/manifest.json": '{"dependencies": ["core", "inventory"]}',
        f"{modules}/inventory/manifest.json": '{"dependencies": ["core"]}',
        f"{modules}/loyalty/manifest.json": '{"dependencies": ["core"], "status": "planned"}',
        "integrations/whatsapp/manifest.json": '{"dependencies": ["core", "sales"]}',
        **files,
    }.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text, encoding="utf-8")
    return root


GENERAL = "app.activities.general.modules"


@pytest.mark.parametrize("line", [
    f"from {GENERAL}.sales.models import Sale",
    f"from {GENERAL} import sales",
    f"import {GENERAL}.sales.service as s",
    f"def later():\n    from {GENERAL}.sales.models import Sale",
    "from ...activities.general.modules.sales import service",
    f"import importlib\nsales = importlib.import_module('{GENERAL}.sales.service')",
    f"MODEL = '{GENERAL}.sales.models:Sale'",
])
def test_planted_platform_import(tmp_path, line):
    root = _tree(tmp_path, {"platform/billing/gate.py": line, "models/registry.py": f"import {GENERAL}.sales.models"})
    assert rules.platform_imports(root) == ["platform/billing/gate.py -> sales"]


@pytest.mark.parametrize("file, line, expected", [
    ("activities/general/modules/sales/service.py", f"from {GENERAL}.inventory.service import move", False),   # declared
    ("activities/general/modules/sales/service.py", f"from {GENERAL}.sales.models import Sale", False),        # its own
    ("activities/general/modules/sales/service.py", f"from {GENERAL}.loyalty.service import points", True),
    ("activities/general/modules/inventory/service.py", f"from {GENERAL}.sales.models import Sale", True),
    ("activities/general/modules/inventory/service.py", "from ..sales.models import Sale", True),
    ("activities/general/modules/inventory/tests/test_x.py", f"from {GENERAL}.sales.models import Sale", False),
    ("integrations/whatsapp/service.py", f"from {GENERAL}.sales.models import Sale", False),                   # declared
    ("integrations/whatsapp/service.py", f"from {GENERAL}.loyalty.models import Card", True),
    ("activities/gym/variants/inventory/hooks.py", f"from {GENERAL}.loyalty.models import Card", False),       # the variant uses it
    ("activities/gym/variants/inventory/hooks.py", f"from {GENERAL}.sales.models import Sale", True),
])
def test_planted_module_import(tmp_path, file, line, expected):
    root = _tree(tmp_path, {file: line, "activities/gym/variants/inventory/variant.json": '{"uses": ["loyalty"]}'})
    target = "loyalty" if ".loyalty" in line else "sales"
    assert rules.module_imports(root) == ([f"{file} -> {target}"] if expected else [])


def test_a_module_may_import_what_one_of_its_features_needs(tmp_path):
    clinic = "activities/general/modules/clinic"
    root = _tree(tmp_path, {
        f"{clinic}/manifest.json": '{"id": "clinic", "dependencies": ["core"], "features": [{"id": "bill", "needs": ["sales", "loyalty.cards"]}, {"id": "queue"}]}',
        f"{clinic}/bill.py": f"from {GENERAL}.sales.models import Sale\nfrom {GENERAL}.loyalty.models import Card\nfrom {GENERAL}.inventory.service import move"})
    assert rules.module_imports(root) == [f"{clinic}/bill.py -> inventory"]


def test_the_list_catches_what_is_new_and_what_is_fixed():
    baseline = {"foreign_segments": ["products <- inventory", "stock <- inventory"], "duplicate_routes": []}
    found = {"foreign_segments": ["products <- inventory", "tills <- pos"], "duplicate_routes": []}
    assert rules.compare(found, baseline) == ({"foreign_segments": ["tills <- pos"]}, {"foreign_segments": ["stock <- inventory"]})


def test_adding_to_the_list_is_seen():
    orders, customers = "platform/site/orders.py -> storefront", "platform/site/customers.py -> storefront"
    before = {"foreign_segments": ["products <- inventory"], "platform_imports": [orders]}
    assert rules.grown({"foreign_segments": [], "platform_imports": [orders]}, before) == []
    assert rules.grown({"foreign_segments": ["products <- inventory", "tills <- pos"]}, before) == ["foreign_segments: tills <- pos"]
    # A file renamed inside its folder is the same violation; a second file is one more.
    assert rules.grown({"platform_imports": ["platform/site/web_orders.py -> storefront"]}, before) == []
    assert rules.grown({"platform_imports": [orders, customers]}, before) == ["platform_imports: platform/site -> storefront"]
    # A renamed module's are the same violations; one it didn't have is new.
    was = {"module_imports": ["activities/healthcare/modules/healthcare_clinic/router.py -> pos"]}
    now = "activities/healthcare/modules/clinic/router.py -> "
    assert rules.grown({"module_imports": [now + "pos"]}, was) == []
    assert rules.grown({"module_imports": [now + "pos", now + "hr"]}, was) == ["module_imports: activities/healthcare/modules/clinic -> hr"]
