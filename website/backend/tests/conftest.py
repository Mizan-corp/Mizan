import pytest


def pytest_collection_modifyitems(items):
    """Every test in this suite is a unit test, so `pytest -m unit` selects the suite."""
    for item in items:
        item.add_marker(pytest.mark.unit)


@pytest.fixture(autouse=True)
def _offline_rate_counter():
    """The public routes count in site_rate_hits through their own session (website_api/ratelimit.py).
    A shared counter would carry one test's hits into the next, so here it is unreachable and every
    route uses its in-memory fallback, which the tests reset. A test that drives the counter patches
    `_open_session` itself (test_site_ratelimit.py)."""
    from unittest.mock import patch

    from website_api import ratelimit

    def offline():
        raise ConnectionRefusedError("unit tests do not share a rate counter")

    degraded = ratelimit._degraded
    ratelimit._degraded = True  # already "logged": no warning per test
    with patch.object(ratelimit, "_open_session", offline):
        yield
    ratelimit._degraded = degraded


@pytest.fixture(autouse=True)
def _no_delivery_zones(request):
    """The checkout reads the workspace's delivery zones (ADR-020 P2-D4). These unit tests script
    their database calls one by one, so the zones read answers "none set up" (the checkout as it
    was) unless a test class says it drives delivery itself (`drives_delivery = True`)."""
    if getattr(request.cls, "drives_delivery", False):
        yield
        return
    from unittest.mock import AsyncMock, patch
    with patch("app.platform.site.delivery.checkout_options", new=AsyncMock(return_value=None)):
        yield


@pytest.fixture(autouse=True)
def _no_arrival_notices(request):
    """An order, message or request tells the shop (platform/site/arrivals.py), which reads and writes
    more. The unit tests that script their database calls leave that out; a class that drives it says so
    (`drives_arrivals = True`, test_site_arrivals_pg.py)."""
    if getattr(request.cls, "drives_arrivals", False):
        yield
        return
    from unittest.mock import AsyncMock, patch
    with patch("app.platform.site.arrivals.tell", new=AsyncMock()):
        yield


@pytest.fixture(autouse=True)
def _no_customer_messages(request):
    """An order also queues what the shop tells the customer (platform/messaging). Left out in the same way:
    `drives_messages = True` for a class that drives it (test_public_orders_rls_pg.py)."""
    if getattr(request.cls, "drives_messages", False):
        yield
        return
    from unittest.mock import AsyncMock, patch
    with patch("app.platform.messaging.queue.offer", new=AsyncMock()):
        yield
