import pytest


def pytest_collection_modifyitems(items):
    """Every test in this suite is a unit test, so `pytest -m unit` selects the suite."""
    for item in items:
        item.add_marker(pytest.mark.unit)
