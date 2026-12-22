"""The System API's routes are mounted once, and an activity module is gated in one walk per route.

`system_api/router.py` used to gather ten platform routers and 154 module routers into one
aggregate APIRouter, which `create_app` then copied into the app: every route was assembled twice.
It now hands `create_app` the list itself, each module router with the dependencies it is mounted
with. The list has to mount the same routes, in the same order, and the activity gate has to reach
the same verdict it reached when it walked every route's dependency tree twice.
"""
import unittest

import main  # the app as a boot builds it
from fastapi import APIRouter, FastAPI
from fastapi.routing import APIRoute

from app.dependencies import get_current_user
from app.framework.loader import manifest_index, registry
from system_api import router as system_api_router
from system_api.router import PLATFORM_ROUTERS, _activity_gate, api_routers


def _entries():
    for entry in api_routers():
        yield entry if isinstance(entry, tuple) else (entry, [])


def _table(app):
    return [(r.path, tuple(sorted(r.methods or []))) for r in app.routes if isinstance(r, APIRoute)]


def _mounted(entries):
    app = FastAPI()
    for router, dependencies in entries:
        app.include_router(router, dependencies=list(dependencies))
    return app


def _old_verdict(module_id: str, module_router: APIRouter) -> bool:
    """Whether the module counts as gated, the way the two-walk version asked it."""
    if manifest_index().get(module_id, {}).get("activity", "general") == "general":
        return True
    signed_in = [r for r in module_router.routes
                 if isinstance(r, APIRoute) and get_current_user in system_api_router._calls(r.dependant)]
    return all(any(getattr(c, "__qualname__", "").startswith("require_module.")
                   for c in system_api_router._calls(r.dependant))
               for r in signed_in)


class RouterListTest(unittest.TestCase):
    def test_the_platform_routers_mount_first_in_their_order(self):
        self.assertEqual(tuple(api_routers()[: len(PLATFORM_ROUTERS)]), PLATFORM_ROUTERS)

    def test_every_module_router_mounts_with_its_gate(self):
        entries = list(_entries())[len(PLATFORM_ROUTERS):]
        module_routers = registry.get_routers()
        self.assertEqual([router for router, _ in entries], list(module_routers.values()))
        for (router, dependencies), module_id in zip(entries, module_routers, strict=True):
            # Depends objects compare by identity and each require_activity() call is a new
            # closure, so compare what the dependency is, not the wrapper around it.
            self.assertEqual([d.dependency.__qualname__ for d in dependencies],
                             [d.dependency.__qualname__ for d in _activity_gate(module_id, router)],
                             module_id)

    def test_the_list_mounts_the_routes_an_aggregate_did(self):
        """Mechanical means same paths, same methods, same order."""
        direct = _table(_mounted(list(_entries())))
        aggregate = APIRouter()
        for router, dependencies in _entries():
            aggregate.include_router(router, dependencies=list(dependencies))
        gathered = FastAPI()
        gathered.include_router(aggregate)
        self.assertEqual(direct, _table(gathered))
        self.assertGreater(len(direct), 800)

    def test_the_app_mounts_the_list_in_order(self):
        """main.app mounts the list, in the list's order (its own /, /version and /health come after)."""
        expected = [path for path, _ in _table(_mounted(list(_entries())))]
        mounted = iter([path for path, _ in _table(main.app)])
        self.assertTrue(all(path in mounted for path in expected))


class ActivityGateTest(unittest.TestCase):
    def test_the_verdict_is_the_one_the_two_walk_version_gave(self):
        for module_id, module_router in registry.get_routers().items():
            gated = _activity_gate(module_id, module_router) != []
            self.assertEqual(gated, not _old_verdict(module_id, module_router), module_id)

    def test_each_route_is_walked_once(self):
        walks = {"n": 0}
        original = system_api_router._calls

        def counting(dependant):
            walks["n"] += 1
            return original(dependant)

        system_api_router._calls = counting
        try:
            for module_id, module_router in registry.get_routers().items():
                _activity_gate(module_id, module_router)
        finally:
            system_api_router._calls = original
        routes = sum(len(router.routes) for router in registry.get_routers().values())
        self.assertLessEqual(walks["n"], routes)

    def test_a_general_module_is_never_gated(self):
        for module_id, module_router in registry.get_routers().items():
            if manifest_index().get(module_id, {}).get("activity", "general") == "general":
                self.assertEqual(_activity_gate(module_id, module_router), [], module_id)

    def test_an_activity_module_is_gated_when_a_signed_in_route_does_not_check_its_module(self):
        gated = [module_id for module_id, module_router in registry.get_routers().items()
                 if _activity_gate(module_id, module_router) != []]
        for module_id in gated:
            gate = _activity_gate(module_id, registry.get_routers()[module_id])[0]
            self.assertTrue(gate.dependency.__qualname__.startswith("require_activity."), module_id)


if __name__ == "__main__":
    unittest.main()
