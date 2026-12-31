"""System (ERP) API routes: every endpoint the tenant-facing app uses.

`api_routers()` is the whole list, in mount order, and `main.py` hands it straight to
`create_app`. It used to build one aggregate APIRouter and hand that over instead, which meant
FastAPI assembled the same ~900 routes twice - once into the aggregate, once into the app.
"""
from fastapi import APIRouter, Depends
from fastapi.routing import APIRoute

from app.dependencies import get_current_user
from app.framework.activation import require_activity
from app.framework.loader import manifest_index, registry
from app.integrations.eta_einvoice.router import router as eta_router
from app.platform.archive.router import router as archive_router
from app.platform.audit.router import router as audit_router
from app.platform.auth.router import router as auth_router
from app.platform.billing.router import router as billing_router
from app.platform.exports.router import router as exports_router
from app.platform.messaging.router import router as messaging_router
from app.platform.notifications.router import router as notifications_router
from app.platform.permissions.router import router as permissions_router
from app.platform.printing.router import router as printing_router
from app.platform.settings.router import router as settings_router
from app.platform.updates.router import router as updates_router
from system_api.routers import first_steps as first_steps_router
from system_api.routers import platform as platform_router
from system_api.routers import tenants as tenants_router

# The platform's engines (always on, not modules): app/platform/<engine>/ (ADR-006). These mount
# first, before any module's routes, and the order is the same order the aggregate kept.
PLATFORM_ROUTERS = (
    auth_router,
    archive_router,
    audit_router,
    settings_router,
    printing_router,
    platform_router.router,
    first_steps_router.router,
    tenants_router.router,
    notifications_router,
    messaging_router,
    updates_router,
    billing_router,
    exports_router,
    permissions_router,
    eta_router,  # planned, so the module engine doesn't mount it: off unless the workspace is in ETA_WORKSPACES
)


def _calls(dependant) -> list:
    """Every callable in a route's dependency tree, walked once, depth first."""
    calls = []
    pending = [dependant]
    while pending:
        for dependency in pending.pop().dependencies:
            calls.append(dependency.call)
            pending.append(dependency)
    return calls


def _activity_gate(module_id: str, module_router: APIRouter) -> list:
    """An activity's module answers only workspaces that use the activity (see require_activity),
    unless every one of its signed-in routes already checks its module (the clinic: its signed media
    links stay public).

    One walk of each route's dependency tree, not two: the calls found once answer both questions
    (is this a signed-in route, and does it already check its module), and the first unguarded
    signed-in route settles the module."""
    if manifest_index().get(module_id, {}).get("activity", "general") == "general":
        return []
    for route in module_router.routes:
        if not isinstance(route, APIRoute):
            continue
        calls = _calls(route.dependant)
        if get_current_user not in calls:
            continue
        if not any(getattr(c, "__qualname__", "").startswith("require_module.") for c in calls):
            return [Depends(require_activity(module_id))]
    return []


def api_routers() -> list:
    """Every router the System API mounts, in order: the platform's, then each module's with the
    dependencies it is mounted with (a (router, dependencies) pair, which create_app understands).

    Every module's routes come from the one loader: the general modules (the core ERP), the module
    centre (platform/marketplace) and every activity's modules. No module is imported by hand.

    With the modules described and none of their code found, it refuses to start: such a server answers its
    health check and signs people in, and then has no products, no sales and no till (on-site 1.0.2)."""
    routers: list = list(PLATFORM_ROUTERS)
    modules = registry.get_routers()
    if not modules:
        raise RuntimeError(f"{len(manifest_index())} modules are described and none of them has any routes: "
                           "this build is missing the modules' code")
    for module_id, module_router in modules.items():
        routers.append((module_router, _activity_gate(module_id, module_router)))
    return routers
