import pytest


def pytest_collection_modifyitems(items):
    """Every test in this suite is a unit test, so `pytest -m unit` selects the suite."""
    for item in items:
        item.add_marker(pytest.mark.unit)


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
