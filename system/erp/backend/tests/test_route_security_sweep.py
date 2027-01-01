"""The route security sweep (phase D): every route of the system API, checked the same way.

1. Inventory: a route is public by design (PUBLIC, a reason each) or protected by its dependency
   tree: an ERP sign-in (get_current_user), a print token (get_print_user) or an installed module's
   installation token. A new route that is none of these fails here, so no route is public by
   accident. Anything else mounted (static files, the API's docs) is on NOT_API_ROUTES.
   Every route that needs a sign-in, a print token or an installation token checks a permission in
   its dependency tree (require_perm…), or is listed: open to every signed-in user (SIGNED_IN), its
   permission or scope checked in the handler (CHECKED_INSIDE), or one of the activity prototypes'
   routes, counted per module (PROTOTYPES). Nothing is added to PROTOTYPES: a new module, a new
   activity or a new route in a listed module that checks no permission fails, and no activity that
   signup offers runs a prototype module.
2. Anonymous: every signed-in route answers 401 without a session.
3. Permissions: a user whose role holds no permission calls every signed-in route (random ids,
   minimal bodies built from the OpenAPI schema). A route with a permission check in its dependency
   tree answers 401/403; a CHECKED_INSIDE route refuses (4xx); SIGNED_IN routes and the prototypes'
   may answer.
4. No 500: the same user, then the workspace's admin, call every route; nothing answers 500, and
   no answer is the database refusing the input (an unknown id, a text too long) instead of the
   route checking it (activity prototypes excepted: factory.database_refused_input turns those
   into 400/409).
5. Isolation: workspace B is filled (a sale, a customer, a supplier, a product, an expense, an
   employee, a purchase order, ledger entries, and a record through every create route). Workspace
   A's admin calls every GET route with B's ids: a record route answers 403/404, and no answer of A
   carries any id of B's rows or B's marker text.

Adding a route to a list: docs/SECURITY_STANDARDS.md §7.
"""
import asyncio
import os
import re
import uuid

import pytest
from fastapi import APIRouter, Depends, FastAPI, HTTPException
from fastapi.routing import APIRoute
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from main import app
from system_api.router import _activity_gate
from app.catalog import activities
from app.catalog.sectors import OFFERED
from app.db.base import AsyncSessionLocal
from app.dependencies import get_current_user, require_perm
from app.factory import DB_INPUT_ERRORS
from app.framework import features
from app.framework.features import WorkspaceChoice
from app.framework.loader import manifest_index, registry
from app.middleware import CSRF_COOKIE, CSRF_HEADER
from app.platform.auth.models.user import User
from app.platform.auth.security import create_access_token, hash_password
from app.platform.permissions.access import set_access
from app.platform.permissions.roles import standard_permissions
from app.platform.tenancy.context import current_tenant_id
from app.platform.tenancy.models import Tenant
from tests.conftest import give_roles
from tests.route_sweep import Builder, classify, has_perm_check, operations

needs_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")

# ── The lists ───────────────────────────────────────────────────────────────────────────────────

# Routes anyone may call, without a session. Each says why, and how it protects itself if it does.
PUBLIC = {
    ("GET", "/"): "the API's name and links",
    ("GET", "/health"): "health check (no data)",
    ("GET", "/version"): "the live release's commit: which build is running, no workspace data",
    ("POST", "/auth/login"): "signs in (10 a minute per address)",
    ("POST", "/auth/logout"): "ends the session the request carries, if any",
    ("POST", "/account/login"): "the owner's sign-in (rate limited)",
    ("POST", "/account/password/forgot"): "owner password reset: sends a code, same answer whether the account exists",
    ("POST", "/account/password/reset"): "owner password reset with the emailed code (rate limited, 5 tries)",
    ("GET", "/settings/manifest.json"): "the PWA manifest: Mizan's own branding, no workspace",
    ("GET", "/tenants/resolve/{slug_or_domain}"): "sign-in page bootstrap: a workspace's name, modules and colours by slug",
    ("GET", "/updater/{target}/{current_version}"): "desktop updater: the latest public release",
    ("GET", "/updater/download/{filename:path}"): "desktop updater: a public release file",
    ("GET", "/billing/plans"): "the public price list",
    ("POST", "/modules/automation/cron/{job_name}"): "the scheduler: CRON_SECRET in a header, checked inside",
    ("GET", "/themes/assets/files/{theme_id}/{path:path}"): "a theme pack's fonts and images (no data)",
    ("GET", "/themes/assets/{tenant_id}/{theme_id}/{path:path}"): "an uploaded theme's fonts and images (no data)",
    ("GET", "/themes/assets/fonts/{family_id}/{path:path}"): "a registry font family's file: family and path both validated against the font registry (no data)",
    ("GET", "/uploads/{path:path}"): "workspace upload readback: ERP session + owning module's permission checked inside; anonymous only for the current sign-in branding, one generic 404 otherwise",
    ("GET", "/clinic/media/{token}"): "one clinic file by a signed, expiring link (the token is checked inside)",
}

# Signed-in routes without a permission, on purpose: every signed-in user may call them.
SIGNED_IN = {
    ("GET", "/print/stations"): "the places whose permission the user holds, in their branches: an empty list for anyone else",
    ("GET", "/print/papers/late"): "the papers one sent oneself that didn't come out",
    ("POST", "/print/papers/known"): "the papers one sent oneself",
    ("POST", "/print/stations/leave"): "gives up the places one's own open page prints for, by an id only that page has",
    ("GET", "/auth/me"): "one's own profile",
    ("GET", "/billing/access"): "when the workspace becomes read-only: staff read why, and an offline till stops by it (no price or payment)",
    ("POST", "/auth/me/acting-role"): "act as another of one's own assigned roles (403 for any other)",
    ("PUT", "/auth/me/password"): "one's own password (asks for the current one)",
    ("POST", "/auth/session"): "the cookie of the session it already carries in its header; nothing new is allowed",
    ("POST", "/auth/print-token"): "a print token opens documents only, each with its own permission check",
    ("POST", "/auth/reauthenticate"): "a colleague's password for a handover or approval (5 a minute); answers their name only",
    ("GET", "/auth/roles"): "the names of the standard roles",
    ("GET", "/community/menu"): "the installed modules' screens this user may open",
    ("GET", "/customers"): "picker fields only (id, name, phone) unless customers/sales/pos/finance/reports",
    ("GET", "/financial-categories"): "category names for the expense and receipt pickers",
    ("GET", "/modules"): "the workspace's active modules (the menu)",
    ("GET", "/modules/categories"): "the module centre's categories",
    ("GET", "/notifications"): "one's own notifications",
    ("POST", "/notifications/read-all"): "one's own notifications",
    ("POST", "/notifications/register"): "one's own device for push notifications",
    ("POST", "/notifications/unregister"): "one's own device for push notifications",
    ("POST", "/notifications/generate-system-alerts"): "the notification centre's scan (low stock, trial end)",
    ("DELETE", "/notifications/{notification_id}"): "one's own notifications and the workspace's shared ones (404 otherwise)",
    ("POST", "/notifications/{notification_id}/read"): "one's own notifications and the workspace's shared ones (404 otherwise)",
    ("POST", "/pharmacy/prescriptions"): "retired: always 410 (dispensing is a sale at the POS)",
    ("POST", "/pharmacy/prescriptions/dispense"): "retired: always 410 (dispensing is a sale at the POS)",
    ("GET", "/platform/me/tenant"): "the workspace's name, plan and colours",
    ("GET", "/platform/samples"): "how much sample data the workspace has and its ids, for the bar on every screen",
    ("GET", "/safes"): "picker fields only; balances and stopped safes to finance/reports",
    ("GET", "/wallets"): "picker fields only; balances and stopped wallets to finance/reports",
    ("GET", "/settings"): "the store's profile (name, address, currency); modules' settings left out",
    ("GET", "/settings/country"): "the workspace's country: its phone format, currency and governorates (reference data, no records)",
    ("GET", "/settings/forms/{record}"): "a record type's form: its sections and field labels, no records",
    ("GET", "/settings/pages"): "the settings pages one may open: each section by its own permission, none for a cashier",
    ("GET", "/settings/product-options"): "the product form's option lists",
    ("GET", "/settings/screens"): "the acting role's menu and home screen",
    ("GET", "/settings/vat"): "whether prices include VAT (every sale screen needs it)",
    ("GET", "/settings/workspace-profile"): "the activity's terms, variants and custom fields",
    ("GET", "/stock/warehouses"): "the branch picker; stopped branches to settings only",
    ("GET", "/themes/current"): "the workspace's theme",
    ("GET", "/themes/palettes"): "the static design palette registry (ids, swatches, licences; no workspace data) for the studio's recolor pickers",
    ("GET", "/users/branch-setters"): "names of who manages users: a cashier with no branch is told whom to ask",
    ("GET", "/users/managers"): "names for the approver picker",
    ("GET", "/users/staff"): "names for the handover and assignment pickers",
    ("GET", "/users/me/settings"): "one's own preferences",
    ("PUT", "/users/me/settings"): "one's own preferences",
}

# Routes whose permission (an installed module's token: its approved scope) is checked in the
# handler, where the dependency tree doesn't show it. Each names the check.
_PRINT = "print token; checked in the handler: {}"
_COMMUNITY = "an installed module's screen: its permission (community service.module_entity → may_use)"
_STATION = "the places whose permission the user holds, in their branches (printing/stations.py _places)"
_STORE = "community.manage or themes.manage (marketplace _may_browse)"
CHECKED_INSIDE = {
    ("POST", "/print/stations/turn"): _STATION,
    ("POST", "/print/stations/try"): _STATION,
    ("POST", "/print/stations/works"): _STATION,
    ("POST", "/print/stations/old"): _STATION,
    ("GET", "/print/papers"): _STATION,
    ("POST", "/print/papers/{paper_id}/again"): _STATION,
    ("GET", "/community/{module_id}/{entity}"): _COMMUNITY,
    ("GET", "/community/{module_id}/{entity}/options/{key}"): _COMMUNITY,
    ("GET", "/community/{module_id}/{entity}/records"): _COMMUNITY,
    ("POST", "/community/{module_id}/{entity}/records"): _COMMUNITY,
    ("DELETE", "/community/{module_id}/{entity}/records/{record_id}"): _COMMUNITY,
    ("GET", "/community/{module_id}/{entity}/records/{record_id}"): _COMMUNITY,
    ("PUT", "/community/{module_id}/{entity}/records/{record_id}"): _COMMUNITY,
    ("GET", "/customer-messages/waiting"): "the message permission of an active module (framework/messages.py), and only those modules' records",
    ("GET", "/customer-messages/waiting/count"): "the same, counted",
    ("POST", "/customer-messages/waiting/{message_id}/drop"): "the same, and the record's own module (404 without it)",
    ("POST", "/customer-messages/opened"): "the permission of the module that owns the record (framework/messages.py)",
    ("GET", "/ext/v1/branches"): "installation token; scope branches:read",
    ("GET", "/ext/v1/customers"): "installation token; scope customers:read",
    ("POST", "/ext/v1/customers"): "installation token; scope customers:write",
    ("GET", "/ext/v1/employees"): "installation token; scope employees:read",
    ("GET", "/ext/v1/me"): "installation token; the installation's own module and scopes",
    ("GET", "/ext/v1/products"): "installation token; scope products:read",
    ("GET", "/ext/v1/records/{entity}"): "installation token; the module's own records (no scope, ADR-007)",
    ("POST", "/ext/v1/records/{entity}"): "installation token; the module's own records (no scope, ADR-007)",
    ("DELETE", "/ext/v1/records/{entity}/{record_id}"): "installation token; the module's own records (no scope, ADR-007)",
    ("GET", "/ext/v1/records/{entity}/{record_id}"): "installation token; the module's own records (no scope, ADR-007)",
    ("PATCH", "/ext/v1/records/{entity}/{record_id}"): "installation token; the module's own records (no scope, ADR-007)",
    ("GET", "/ext/v1/sales"): "installation token; scope sales:read",
    ("GET", "/ext/v1/stock"): "installation token; scope stock:read",
    ("GET", "/ext/v1/suppliers"): "installation token; scope suppliers:read",
    ("GET", "/hr/attendance/report"): _PRINT.format("attendance (hr _attendance_report_auth)"),
    ("GET", "/hr/payroll/report/employee/{emp_id}"): _PRINT.format("payroll (hr _report_auth)"),
    ("GET", "/hr/payroll/report/monthly"): _PRINT.format("payroll (hr _report_auth)"),
    ("GET", "/inventory/stocktakes/print/{stocktake_id}"): _PRINT.format("inventory:approve_count or reports:finance, in a branch they read (printing guard)"),
    ("GET", "/inventory/transfers/print/{transfer_id}"): _PRINT.format("who may send, receive or decide, in one of its branches (printing guard)"),
    ("GET", "/modules/store"): _STORE,
    ("GET", "/modules/store/{item_id}"): _STORE,
    ("GET", "/modules/store/{item_id}/media/{path:path}"): _STORE,
    ("POST", "/modules/store/{item_id}/install"): "community.manage or themes.manage, by the listing's kind",
    ("PUT", "/settings/values"): "each setting by its section's permission; 403 for one that isn't open to them (framework/settings.py)",
    ("POST", "/settings/preview"): "the section's permission: 403 for one that isn't open to them; saves nothing (framework/settings.py)",
    ("PUT", "/settings/none"): "the permission of the page it answers for; 403 for one they can't open (framework/settings.py)",
    ("GET", "/print/archive/{doc_id}"): _PRINT.format("archive, in the document's branch (printing guard)"),
    ("GET", "/print/dispatch/{doc_number}"): _PRINT.format("operations or inventory, in the branches (printing guard)"),
    ("GET", "/print/handover/{doc_number}"): _PRINT.format("a party to it, or supervise; in its branch (printing guard)"),
    ("GET", "/print/inventory/{warehouse_id}"): _PRINT.format("inventory or reports, in a branch the user reaches"),
    ("GET", "/print/pdf/archive/{doc_id}"): _PRINT.format("as /print/archive/{doc_id}"),
    ("GET", "/print/pdf/dispatch/{doc_number}"): _PRINT.format("as /print/dispatch/{doc_number}"),
    ("GET", "/inventory/labels/print"): _PRINT.format("inventory or purchases; the products are read in the workspace"),
    ("GET", "/print/pdf/handover/{doc_number}"): _PRINT.format("as /print/handover/{doc_number}"),
    ("GET", "/print/pdf/inventory/{warehouse_id}"): _PRINT.format("as /print/inventory/{warehouse_id}"),
    ("GET", "/print/pdf/purchase/{po_id}"): _PRINT.format("as /purchases/{po_id}/document, by its old address"),
    ("GET", "/print/pdf/sale/{sale_id}"): _PRINT.format("as /sales/{sale_id}/document, by its old address"),
    ("GET", "/print/pdf/shift/{shift_id}"): _PRINT.format("as /print/shift/{shift_id}"),
    ("GET", "/print/purchase/{po_id}"): _PRINT.format("as /purchases/{po_id}/document, by its old address"),
    ("GET", "/purchases/{po_id}/document"): _PRINT.format("purchases, in the order's branch (printing guard)"),
    ("GET", "/purchases/{po_id}/document/pdf"): _PRINT.format("as /purchases/{po_id}/document"),
    ("GET", "/print/receipt/{sale_id}"): _PRINT.format("as /sales/{sale_id}/receipt, by its old address"),
    ("GET", "/print/sale/{sale_id}"): _PRINT.format("as /sales/{sale_id}/document, by its old address"),
    ("GET", "/sales/{sale_id}/document"): _PRINT.format("sales, pos or accounting:view, in the sale's branch (printing guard)"),
    ("GET", "/sales/{sale_id}/document/pdf"): _PRINT.format("as /sales/{sale_id}/document"),
    ("GET", "/sales/{sale_id}/receipt"): _PRINT.format("as /sales/{sale_id}/document"),
    ("GET", "/print/shift/{shift_id}"): _PRINT.format("one's own shift, or supervise; in its branch (printing guard)"),
    ("GET", "/repairs/tickets/{ticket_id}/receipt"): _PRINT.format("repairs:view or repairs:manage, with the module on (repairs _print_user)"),
    ("GET", "/repairs/tickets/{ticket_id}/invoice/print"): _PRINT.format("repairs:view or repairs:manage, with the module on (repairs _print_user)"),
    ("GET", "/sales/held/{payment_id}/receipt"): _PRINT.format("sales, pos, accounting:view, shifts or shifts:own, in the payment's branch (printing guard)"),
    ("GET", "/restaurant/orders/{order_id}/bill"): _PRINT.format("restaurant:serve, in the order's branch, with the module on (restaurant _printer)"),
    ("GET", "/restaurant/orders/{order_id}/shares/{share_id}/receipt"): _PRINT.format("restaurant:serve, in the order's branch, with the module on (restaurant _printer)"),
    ("GET", "/reports/inventory/print"): _PRINT.format("reports or inventory, in a branch the user reaches"),
}

# Activity prototypes (SYSTEM-REVIEW R7): the only modules whose signed-in routes may check no
# permission, each with the number of such routes. They need a sign-in and the activity switched on
# in the workspace (require_activity / require_module), but their manifests declare no permission
# yet. It is empty: every module's routes check one. It only shrinks (docs/SECURITY_STANDARDS.md §7): lower a count when routes gain a
# permission, remove the module at 0, and never add a module or raise a count. A new module, a new
# activity, or a new route in a listed module that checks no permission fails
# test_every_route_checks_a_permission_or_is_listed. The last two, restaurant and kitchen_display, have
# their permissions; the other 31 were removed (ADR-023).
PROTOTYPES: dict[str, int] = {}

# Mounted routes that are not API operations.
NOT_API_ROUTES = {
    "/openapi.json": "the API's description (routes and schemas, no data; the repository is public)",
    "/docs": "the API's description as a page",
    "/docs/oauth2-redirect": "part of /docs",
    "/redoc": "the API's description as a page",
    "/updates": "static desktop release files (public downloads, no workspace data)",
}

# Not called by the sweep at all.
SKIP = {
    ("PUT", "/auth/me/password"): "would end the sweep's sessions (tested in test_auth_hardening)",
}

# Not called with generated bodies by workspace B's create pass (they act outside the workspace's
# records: sessions, owners, platform jobs, payments, package installs).
B_POST_SKIP = ("/auth/", "/account/", "/platform/", "/billing/", "/modules/store", "/community/",
               "/modules/automation/")

# Path parameters ending in _id that name something shared by every workspace, not a record.
NOT_RECORDS = {"module_id", "job_name", "theme_id"}

UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
TIMEOUT = 20


def _module_of(routers: dict[str, APIRouter]) -> dict[tuple[str, str], str]:
    out = {}
    for module_id, router in routers.items():
        for r in router.routes:
            for m in getattr(r, "methods", ()):
                out[(m, r.path)] = module_id
    return out


MODULE_OF = _module_of(registry.get_routers())


def _key(method: str, route) -> tuple[str, str]:
    return (method, route.path)


NET = {message for _, message in DB_INPUT_ERRORS.values()}


def _failed(r, method: str, route) -> str | None:
    """Why an answer counts as a server error: a 500 or no answer, or (outside the prototypes) a
    refusal that came from the database rather than the route (factory.database_refused_input)."""
    if r is None:
        return "timeout"
    if r.status_code == 500:
        return "500"
    if r.status_code in (400, 409) and MODULE_OF.get(_key(method, route)) not in PROTOTYPES:
        try:
            detail = r.json().get("detail")
        except ValueError:
            detail = None
        if detail in NET:
            return f"{r.status_code} from the database, not the route ({detail})"
    return None


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test")


async def _call(c: AsyncClient, method: str, req: dict, headers: dict | None = None):
    kw = {"params": req["params"], "headers": headers or {}}
    if req["json"] is not None and not req["multipart"]:
        kw["json"] = req["json"]
    try:
        return await asyncio.wait_for(c.request(method, req["url"], **kw), TIMEOUT)
    except TimeoutError:
        return None
    finally:
        current_tenant_id.set(None)


# ── 1. inventory (no database) ─────────────────────────────────────────────────────────────────

def test_every_route_is_public_by_design_or_needs_a_sign_in():
    unprotected = []
    for method, route in operations(app):
        if classify(route) == "none" and _key(method, route) not in PUBLIC:
            unprotected.append(f"{method} {route.path}")
    assert not unprotected, (
        "Routes reachable without a sign-in, a print token or an installation token, and not on the "
        "PUBLIC allow-list (docs/SECURITY_STANDARDS.md §7):\n" + "\n".join(unprotected))


def test_everything_mounted_is_an_api_route_or_listed():
    """Static files or a sub-application check nothing (a blanket /uploads mount once served every
    workspace's files to anyone): each is listed with a reason."""
    mounted = {r.path for r in app.routes if not isinstance(r, APIRoute)}
    assert mounted == set(NOT_API_ROUTES), (
        f"Mounted outside the API's routes and not on NOT_API_ROUTES: {sorted(mounted - set(NOT_API_ROUTES))}; "
        f"listed but not mounted: {sorted(set(NOT_API_ROUTES) - mounted)}")


def _permission_gaps(ops, module_of: dict[tuple[str, str], str]) -> list[str]:
    """What the permission rule refuses among `ops`: a route behind a sign-in, a print token or an
    installation token that checks no permission in its dependency tree and is on no list, and a
    prototype module whose number of such routes is not the one PROTOTYPES pins."""
    gaps, unchecked = [], {}
    for method, route in ops:
        key = _key(method, route)
        kind = classify(route)
        if kind == "none" or has_perm_check(route) or key in SIGNED_IN or key in CHECKED_INSIDE:
            continue
        module = module_of.get(key)
        if kind == "signed_in" and module in PROTOTYPES:
            unchecked.setdefault(module, []).append(f"{method} {route.path}")
        else:
            gaps.append(f"{method} {route.path} ({module or 'platform'}, {kind}): checks no permission")
    for module, pinned in sorted(PROTOTYPES.items()):
        found = unchecked.get(module, [])
        if len(found) > pinned:
            gaps.append(f"{module}: {len(found)} routes check no permission, PROTOTYPES pins {pinned}; a new "
                        "route needs a permission:\n    " + "\n    ".join(found))
        elif len(found) < pinned:
            gaps.append(f"{module}: {len(found)} routes check no permission, PROTOTYPES pins {pinned}; lower "
                        f"it to {len(found)} (remove the module at 0)")
    return gaps


def test_every_route_checks_a_permission_or_is_listed():
    gaps = _permission_gaps(operations(app), MODULE_OF)
    print(f"\nprototypes: {len(PROTOTYPES)} modules, {sum(PROTOTYPES.values())} routes without a permission")
    assert not gaps, (
        "Routes that check no permission (docs/SECURITY_STANDARDS.md §7): add require_perm, or list the "
        "route with its reason (SIGNED_IN, CHECKED_INSIDE). PROTOTYPES only shrinks.\n" + "\n".join(gaps))


def _new_module() -> APIRouter:
    """A module's router as a new activity might write it: one route checks no permission (it
    refuses unknown ids by itself, so calling it with random input would not tell), one does."""
    router = APIRouter()

    @router.get("/items/{item_id}")
    async def item(item_id: uuid.UUID, _=Depends(get_current_user)):
        raise HTTPException(404, "not found")

    @router.get("/items")
    async def items(_=Depends(require_perm("settings"))):
        return []

    return router


def _gaps_with(module_id: str, prefix: str) -> list[str]:
    """The rule over the System API plus _new_module() mounted under `prefix` as one of
    `module_id`'s routers, with the dependencies system_api.router mounts a module with."""
    module = APIRouter(prefix=prefix)
    module.include_router(_new_module())
    extra = FastAPI()
    extra.include_router(module, dependencies=_activity_gate(module_id, module))
    return _permission_gaps(operations(app) + operations(extra), {**MODULE_OF, **_module_of({module_id: module})})


def test_a_module_off_the_allow_list_fails():
    assert _gaps_with("new_activity_module", "/new-activity") == [
        "GET /new-activity/items/{item_id} (new_activity_module, signed_in): checks no permission"]


def test_a_route_added_to_a_listed_prototype_fails(monkeypatch):
    monkeypatch.setitem(PROTOTYPES, "made_up", 0)
    gaps = _gaps_with("made_up", "/made-up")
    assert len(gaps) == 1 and gaps[0].startswith("made_up: 1 routes check no permission, PROTOTYPES pins 0;"), gaps
    assert "GET /made-up/items/{item_id}" in gaps[0]


def test_a_prototype_count_above_its_routes_fails(monkeypatch):
    """A prototype whose routes gained permissions must lower its count: the list only shrinks."""
    monkeypatch.setitem(PROTOTYPES, "made_up", 1)
    assert _permission_gaps(operations(app), MODULE_OF) == [
        "made_up: 0 routes check no permission, PROTOTYPES pins 1; lower it to 0 (remove the module at 0)"]


def _runs(activity_id: str) -> set[str]:
    """The modules a workspace of the activity runs or may switch on: the activity's own (their
    manifests name it as home), the ones signup turns on, and its optional ones."""
    a = activities()[activity_id]
    own = {m for m, manifest in manifest_index().items() if manifest.get("activity") == activity_id}
    return own | set(a.get("modules", [])) | set(a.get("optional", []))


def test_no_offered_activity_runs_a_prototype_module():
    """What signup offers is productised: no module on PROTOTYPES. Offered is
    app.catalog.sectors.OFFERED: every activity whose activity.json doesn't say "offered": false
    (PLAN E1-08). An activity that runs a prototype stays off sign-up until its routes check
    permissions."""
    assert OFFERED, "signup offers no activity"
    wrong = [f"{a}: {', '.join(sorted(_runs(a) & PROTOTYPES.keys()))}" for a in sorted(OFFERED)
             if _runs(a) & PROTOTYPES.keys()]
    assert not wrong, ("Activities signup offers that run a module on PROTOTYPES (give its routes permissions "
                       "first, or set \"offered\": false in its activity.json):\n" + "\n".join(wrong))


def test_offered_is_a_boolean():
    """activity.json "offered" is true or false when present; anything else would read as offered."""
    wrong = {a: d["offered"] for a, d in activities().items() if "offered" in d and not isinstance(d["offered"], bool)}
    assert not wrong, wrong


def test_the_lists_name_existing_routes_only():
    ops = {_key(m, r): r for m, r in operations(app)}
    stale = [f"PUBLIC {k}" for k in PUBLIC if k not in ops or classify(ops[k]) != "none"]
    stale += [f"SIGNED_IN {k}" for k in SIGNED_IN if k not in ops or classify(ops[k]) != "signed_in"
              or has_perm_check(ops[k])]
    stale += [f"CHECKED_INSIDE {k}" for k in CHECKED_INSIDE if k not in ops or classify(ops[k]) == "none"
              or has_perm_check(ops[k]) or k in SIGNED_IN]
    stale += [f"SKIP {k}" for k in SKIP if k not in ops]
    stale += [f"PROTOTYPES {m}" for m in PROTOTYPES if m not in registry.get_routers()]
    assert not stale, "Entries to remove or fix:\n" + "\n".join(stale)


def test_every_activity_prototype_checks_the_activity():
    """The activities' modules answer only workspaces that use the activity (they answered every
    signed-in user of every workspace)."""
    ungated = []
    for method, route in operations(app):
        module = MODULE_OF.get(_key(method, route))
        if module in PROTOTYPES and classify(route) == "signed_in":
            names = {getattr(d.call, "__qualname__", "") for d in route.dependant.dependencies}
            if not any(n.startswith(("require_activity.", "require_module.")) for n in names):
                ungated.append(f"{method} {route.path}")
    assert not ungated, "\n".join(ungated)


# ── workspaces ─────────────────────────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


def _token(user: User) -> dict:
    return {"Authorization": "Bearer " + create_access_token(
        {"sub": str(user.id), "role": user.role, "username": user.username, "tid": str(user.tenant_id)})}


async def _user(tid, role: str, permissions: list[str] | None = None) -> dict:
    """A user of the workspace: a standard role, or (with `permissions`) a role of exactly those."""
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        u = User(id=uuid.uuid4(), tenant_id=tid, username=f"{role}_{uuid.uuid4().hex[:10]}", full_name=role, role=role,
                 password_hash=hash_password("Pass12345!"), is_active=True, is_manager=role == "admin",
                 permissions=standard_permissions(role) if permissions is None else permissions)
        s.add(u)
        if permissions is None:
            await give_roles(s)
        else:
            await s.flush()
            await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await set_access(s, u, role, permissions)
        await s.commit()
    current_tenant_id.set(None)
    return _token(u)


async def _all_modules_on(tid, name: str | None = None) -> None:
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        t = await s.get(Tenant, tid)
        t.active_modules = sorted(manifest_index())
        if name:
            t.name = name
        await s.commit()


async def _workspace() -> uuid.UUID:
    tid = uuid.uuid4()
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        s.add(Tenant(id=tid, name=f"Sweep {tid.hex[:6]}", slug=f"sweep-{tid.hex[:10]}", status="active"))
        await s.commit()
    await _all_modules_on(tid)
    return tid


async def _with_every_feature(tid: uuid.UUID) -> uuid.UUID:
    """For the sweeps: a feature that is off answers 404 before anyone's permission is asked."""
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        s.add_all(WorkspaceChoice(tenant_id=tid, name=name, place_id=tid, value="on") for name in features.declared().features)
        await s.commit()
    return tid


async def _in_a_branch(tid: uuid.UUID) -> None:
    """The workspace's people work in a branch. A feature that is per branch is off for who reaches none, whatever they may do."""
    from app.activities.general.modules.inventory.models import Warehouse

    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        s.add(branch := Warehouse(id=uuid.uuid4(), tenant_id=tid, code="B", name="Branch"))
        await s.flush()
        await s.execute(text("INSERT INTO user_warehouses (user_id, warehouse_id) SELECT id, :b FROM users WHERE tenant_id = :t"), {"b": branch.id, "t": tid})
        await s.commit()


def _report(title: str, rows: list[str]) -> str:
    return f"{title} ({len(rows)}):\n" + "\n".join(rows)


# ── 2-4. sign-in, permissions, no 500 ─────────────────────────────────────────────────────────

@needs_db
async def test_signed_in_routes_refuse_anonymous_callers():
    builder = Builder(app.openapi())
    wrong = []
    async with _client() as c:
        c.cookies.set(CSRF_COOKIE, "sweep")  # past the CSRF check, to reach the route's own
        for method, route in operations(app):
            if classify(route) != "signed_in":
                continue
            r = await _call(c, method, builder.build(method, route), {CSRF_HEADER: "sweep"})
            if r is None or r.status_code != 401:
                wrong.append(f"{method} {route.path} → {r.status_code if r else 'timeout'}")
    assert not wrong, _report("Signed-in routes that did not answer 401 without a session", wrong)


@needs_db
async def test_permission_sweep_and_no_500():
    """A user whose role holds no permission, in a workspace with every module on: permission-checked
    routes answer 401/403, CHECKED_INSIDE routes refuse (4xx), SIGNED_IN and the prototypes' may
    answer. Then the admin calls everything too: nothing answers 500."""
    tid = await _with_every_feature(await _workspace())
    nobody = await _user(tid, "cashier", [])
    await _in_a_branch(tid)
    admin = await _user(tid, "admin")
    builder = Builder(app.openapi())
    open_by_design, refused, errors = [], [], []
    swept = special = 0
    async with _client() as c:
        for method, route in operations(app):
            key = _key(method, route)
            if classify(route) != "signed_in":
                continue
            if key in SKIP:
                special += 1
                continue
            swept += 1
            r = await _call(c, method, builder.build(method, route), nobody)
            status = r.status_code if r else "timeout"
            if why := _failed(r, method, route):
                errors.append(f"no permission: {method} {route.path} → {why}")
            elif has_perm_check(route):
                if status not in (401, 403):
                    refused.append(f"{method} {route.path} → {status} (expected 401/403)")
            elif key in SIGNED_IN or MODULE_OF.get(key) in PROTOTYPES:
                open_by_design.append(key)
            elif status < 400:
                refused.append(f"{method} {route.path} → {status}: answered a user without permissions, and "
                               "checks no permission in its dependencies (CHECKED_INSIDE says the handler does)")
        for method, route in operations(app):
            if classify(route) != "signed_in" or _key(method, route) in SKIP or route.path == "/auth/logout":
                continue
            r = await _call(c, method, builder.build(method, route), admin)
            if why := _failed(r, method, route):
                errors.append(f"admin: {method} {route.path} → {why}")
    print(f"\npermission sweep: {swept} signed-in operations swept, {special} special-cased, "
          f"{len(open_by_design)} open by design or prototypes")
    assert not refused, _report("Routes that let a user without permissions through", refused)
    assert not errors, _report("Server errors (500) or timeouts", errors)


@needs_db
async def test_every_document_to_print_refuses_who_holds_no_permission():
    """A print route has no require_perm in its signature, so it asks inside, and before it looks the document
    up: someone with no permission at all gets a 403 for one that doesn't even exist."""
    tid = await _with_every_feature(await _workspace())
    await _all_modules_on(tid)
    nobody = await _user(tid, "cashier", [])
    builder = Builder(app.openapi())
    params = {"/inventory/labels/print": {"items": f"{uuid.uuid4()}:1", "size": "50x30"}}
    wrong, asked = [], 0
    async with _client() as c:
        token = (await c.post("/auth/print-token", headers=nobody, json={})).json()["token"]
        for method, route in operations(app):
            if classify(route) != "print":
                continue
            asked += 1
            req = builder.build(method, route)
            # The old addresses aren't in the schema the builder reads: it leaves their ids as they are written.
            req["url"] = re.sub(r"\{\w+_id\}", str(uuid.uuid4()), req["url"])
            req["params"] = {**req["params"], **params.get(route.path, {}), "token": token}
            r = await _call(c, method, req)
            if r is None or r.status_code != 403:
                wrong.append(f"{method} {route.path} → {r.status_code if r else 'timeout'}")
    assert asked > 20
    assert not wrong, _report("Documents that don't ask for a permission first (platform/printing/routes: allow)", wrong)


@needs_db
async def test_an_activitys_module_answers_only_workspaces_that_use_the_activity():
    tid = uuid.uuid4()
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        s.add(Tenant(id=tid, name=f"Retail {tid.hex[:6]}", slug=f"retail-{tid.hex[:10]}", status="active",
                     active_modules=["core", "pos", "inventory", "finance"]))
        await s.commit()
    admin = await _user(tid, "admin")
    async with _client() as c:
        for path in ("/modules/restaurant/summary", "/modules/restaurant/kitchen-orders", "/pharmacy/summary"):
            r = await c.get(path, headers=admin)
            assert r.status_code == 403 and "مقفول" in r.json()["detail"], (path, r.text)
        await _set_modules(tid, ["core", "pos", "finance", "batches"])
        # Any module of the activity opens the one the loader guards (require_activity).
        assert (await c.get("/pharmacy/summary", headers=admin)).status_code == 200
        assert (await c.get("/modules/restaurant/summary", headers=admin)).status_code == 403


async def _set_modules(tid, modules: list[str]) -> None:
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        (await s.get(Tenant, tid)).active_modules = modules
        await s.commit()


# ── 5. workspace isolation ─────────────────────────────────────────────────────────────────────

async def _rows_of(tid) -> set[str]:
    """The ids of every row of the workspace, in every table with a tenant_id and an id."""
    ids: set[str] = set()
    async with AsyncSessionLocal() as s:
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        tables = (await s.execute(text("""
            SELECT c.table_name FROM information_schema.columns c
            JOIN information_schema.columns i ON i.table_schema = c.table_schema AND i.table_name = c.table_name
                 AND i.column_name = 'id'
            JOIN information_schema.tables t ON t.table_schema = c.table_schema AND t.table_name = c.table_name
                 AND t.table_type = 'BASE TABLE'
            WHERE c.table_schema = 'public' AND c.column_name = 'tenant_id'"""))).scalars().all()
        for table in tables:
            ids.update((await s.execute(text(f'SELECT id::text FROM "{table}" WHERE tenant_id = :t'),
                                        {"t": tid})).scalars().all())
    return ids


async def _first_ids(tid, tables: tuple[str, ...]) -> list[str]:
    out = []
    async with AsyncSessionLocal() as s:
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        for table in tables:
            v = await s.scalar(text(f"SELECT id::text FROM {table} WHERE tenant_id = :t ORDER BY id LIMIT 1"), {"t": tid})
            if v:
                out.append(v)
    return out


async def _filled_workspace(marker: str) -> dict:
    """A workspace with books (tests.test_accounting_reports._books: sales, a return, a customer and
    their receipt, a product, an approved expense, the opening and manual entries), every module on,
    an admin, and through the API a supplier, a purchase order and an employee."""
    from tests.test_accounting_reports import _books

    env = await _books()
    tid = env["tenant_id"]
    await _all_modules_on(tid, name=f"Workspace {marker}")
    await _with_every_feature(tid)
    admin = await _user(tid, "admin")
    async with _client() as c:
        supplier = (await c.post("/suppliers", headers=admin, json={"name": f"{marker} supplier", "phone": "01012345678"}))
        assert supplier.status_code in (200, 201), supplier.text
        supplier = supplier.json()
        po = await c.post("/purchases", headers=admin, json={
            "supplier_id": supplier["id"], "warehouse_id": str(env["warehouse_id"]),
            "items": [{"product_id": str(env["product_id"]), "qty": 2, "unit_cost": "60"}]})
        assert po.status_code in (200, 201), po.text
        emp = await c.post("/hr/employees", headers=admin, json={
            "emp_code": marker[:12].upper(), "name": f"{marker} employee", "position": "x", "monthly_salary": "5000",
            "hire_date": "2024-01-01", "is_active": True})
        assert emp.status_code in (200, 201), emp.text
    pool = [str(env[k]) for k in ("sale1", "customer_id", "product_id", "warehouse_id", "shift_id", "safe_id",
                                  "wallet_id", "cashier_id")]
    pool += [supplier["id"], po.json()["id"], emp.json()["id"]]
    pool += await _first_ids(tid, ("acc_entries", "acc_lines", "acc_accounts", "expenses", "financial_categories",
                                   "categories", "subcategories", "customer_payments", "sale_items",
                                   "purchase_order_items", "stock_movements", "drawer_transactions"))
    return {"tid": tid, "admin": admin, "marker": marker, "pool": pool}


@needs_db
async def test_workspace_isolation_sweep():
    b = await _filled_workspace("isob" + uuid.uuid4().hex[:8])
    a = await _filled_workspace("isoa" + uuid.uuid4().hex[:8])
    spec = app.openapi()
    b_builder, a_builder = Builder(spec, marker=b["marker"]), Builder(spec, marker=a["marker"])
    created: dict[str, list[str]] = {}
    errors, leaks, found = [], [], []
    async with _client() as c:
        # B makes one record through every create route (marker text in every string field).
        for method, route in operations(app):
            if (method != "POST" or classify(route) != "signed_in" or "{" in route.path
                    or route.path.startswith(B_POST_SKIP) or _key(method, route) in SKIP):
                continue
            req = b_builder.build(method, route)
            if req["multipart"]:
                continue
            r = await _call(c, method, req, b["admin"])
            if why := _failed(r, method, route):
                errors.append(f"B: POST {route.path} → {why}")
            elif r.status_code < 300:
                body = r.json() if r.content and r.headers.get("content-type", "").startswith("application/json") else None
                if isinstance(body, dict) and UUID_RE.fullmatch(str(body.get("id", ""))):
                    created.setdefault(route.path.split("/")[1], []).append(str(body["id"]))
        b_ids = await _rows_of(b["tid"]) | {str(b["tid"])} | {i for ids in created.values() for i in ids}

        # A's admin reads everything, with B's ids where a route takes a record id.
        reads = 0
        for method, route in operations(app):
            if method != "GET" or classify(route) != "signed_in" or _key(method, route) in SKIP:
                continue
            params = re.findall(r"{(\w+)(?::\w+)?}", route.path)
            id_params = [p for p in params if (p == "id" or p.endswith("_id")) and p not in NOT_RECORDS]
            candidates = [None] if not id_params else b["pool"] + created.get(route.path.split("/")[1], [])[:10]
            for cand in candidates:
                req = a_builder.build(method, route, {p: cand for p in id_params} if cand else None)
                r = await _call(c, method, req, a["admin"])
                reads += 1
                if why := _failed(r, method, route):
                    errors.append(f"A: GET {req['url']} → {why}")
                    continue
                seen = (set(UUID_RE.findall(r.text)) & b_ids) - {cand}
                if seen or b["marker"] in r.text:
                    leaks.append(f"GET {route.path} with {cand} → {r.status_code} carries B's {sorted(seen)[:3] or b['marker']}")
                elif cand and r.status_code < 300:
                    found.append(f"GET {route.path} with B's {cand} → {r.status_code} (expected 403/404)")
    print(f"\nisolation sweep: {reads} reads by A, {len(b_ids)} ids of B, {sum(map(len, created.values()))} "
          "records made by B through create routes")
    assert not leaks, _report("Answers to workspace A carrying workspace B's data", leaks)
    assert not found, _report("Record routes answering another workspace's id", found)
    assert not errors, _report("Server errors (500) or timeouts", errors)
