"""create_app mounts a router on its own, or a (router, dependencies) pair with those dependencies.

The system API has ten platform routers and 154 module routers, and each module router is mounted
with a dependency of its own (`require_activity`). Handing `create_app` one aggregate APIRouter that
already holds all of them made FastAPI assemble every route twice - once into the aggregate, once
into the app - so `create_app` now takes the routers as they are.
"""
import unittest

from fastapi import APIRouter, Depends
from fastapi.routing import APIRoute

from app.factory import create_app


def _marker():
    """A dependency with no effect, to see whether it was mounted."""
    return "marker"


def _route(app, path):
    return next(r for r in app.routes if isinstance(r, APIRoute) and r.path == path)


class RouterEntriesTest(unittest.TestCase):
    def test_a_plain_router_mounts_as_before(self):
        router = APIRouter()

        @router.get("/plain")
        def plain():
            return {}

        route = _route(create_app(title="plain", routers=[router]), "/plain")
        self.assertEqual(route.dependencies, [])

    def test_a_pair_mounts_with_its_dependencies(self):
        router = APIRouter()

        @router.get("/gated")
        def gated():
            return {}

        route = _route(create_app(title="gated", routers=[(router, [Depends(_marker)])]), "/gated")
        self.assertEqual([d.dependency for d in route.dependencies], [_marker])

    def test_the_order_of_the_entries_is_the_order_of_the_routes(self):
        first, second = APIRouter(), APIRouter()

        @first.get("/first")
        def first_route():
            return {}

        @second.get("/second")
        def second_route():
            return {}

        app = create_app(title="order", routers=[first, (second, [Depends(_marker)])])
        paths = [r.path for r in app.routes if isinstance(r, APIRoute)]
        self.assertLess(paths.index("/first"), paths.index("/second"))


if __name__ == "__main__":
    unittest.main()
